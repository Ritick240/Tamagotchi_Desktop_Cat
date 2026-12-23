"""Sprite sheets: sheet.json + horizontal PNG strips -> pre-scaled QPixmap frames.

Frames are scaled nearest-neighbour to `scale * devicePixelRatio` physical pixels and tagged with
that DPR, so they paint at `64*scale x 74*scale` logical px and stay crisp under Windows scaling.
Identical consecutive/duplicate frames share one QPixmap, so the window can skip repaints
by identity comparison. Mirrored frames are built lazily per animation and cached.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap

from .paths import resource_path  # noqa: F401  (re-exported)




CHARACTER = "miso"     # sprite folder under assets/sprites


def sprite_dir(fps_set: int) -> Path:
    return resource_path("assets", "sprites", CHARACTER, f"{fps_set}fps")


def frame_index(n_frames: int, duration_ms: float, loop: bool, elapsed_ms: float) -> tuple[int, bool]:
    """Frame to show after `elapsed_ms`. Returns (index, finished); `finished` only for one-shots."""
    if n_frames <= 0:
        raise ValueError("animation has no frames")
    i = int(max(0.0, elapsed_ms) * n_frames // duration_ms)
    if loop:
        return i % n_frames, False
    if i >= n_frames:
        return n_frames - 1, True
    return i, False


def _mirror(img: QImage) -> QImage:
    if hasattr(img, "flipped"):  # Qt >= 6.9
        return img.flipped(Qt.Orientation.Horizontal)
    return img.mirrored(True, False)


@dataclass
class Animation:
    name: str
    duration_ms: float
    loop: bool
    images: list[QImage]                   # unscaled source frames (ARGB32), for alpha hit-tests
    frames: list[QPixmap]                  # pre-scaled, deduplicated (same object for equal frames)
    _scale_px: tuple[int, int] = (0, 0)    # physical size of each scaled frame
    _dpr: float = 1.0
    _mirrored: list[QPixmap] | None = field(default=None, repr=False)
    order: tuple[str, ...] = ()            # pose names, by frame, of a directional animation

    @property
    def directional(self) -> bool:
        """Frames are poses picked by direction (e.g. `look`), not by time."""
        return bool(self.order)

    @property
    def n_frames(self) -> int:
        return len(self.frames)

    def index_at(self, elapsed_ms: float) -> tuple[int, bool]:
        return frame_index(self.n_frames, self.duration_ms, self.loop, elapsed_ms)

    def pixmap(self, index: int, mirrored: bool = False) -> QPixmap:
        if not mirrored:
            return self.frames[index]
        if self._mirrored is None:
            self._mirrored = _build_pixmaps([_mirror(i) for i in self.images], self._scale_px, self._dpr)
        return self._mirrored[index]

    def alpha_at(self, index: int, sx: int, sy: int, mirrored: bool = False) -> int:
        """Alpha (0-255) of the unscaled source frame at sprite pixel (sx, sy)."""
        img = self.images[index]
        if not (0 <= sx < img.width() and 0 <= sy < img.height()):
            return 0
        if mirrored:
            sx = img.width() - 1 - sx
        return (img.pixel(sx, sy) >> 24) & 0xFF


def _build_pixmaps(images: list[QImage], size_px: tuple[int, int], dpr: float) -> list[QPixmap]:
    cache: dict[bytes, QPixmap] = {}
    out: list[QPixmap] = []
    for img in images:
        key = bytes(img.constBits())
        pm = cache.get(key)
        if pm is None:
            scaled = img.scaled(size_px[0], size_px[1], Qt.AspectRatioMode.IgnoreAspectRatio,
                                Qt.TransformationMode.FastTransformation)
            pm = QPixmap.fromImage(scaled)
            pm.setDevicePixelRatio(dpr)
            cache[key] = pm
        out.append(pm)
    return out


class SpriteSheet:
    """All animations of one fps set, pre-loaded."""

    def __init__(self, directory: Path, scale: float = 1.0, dpr: float = 1.0) -> None:
        meta = json.loads((directory / "sheet.json").read_text(encoding="utf-8"))
        self.directory = directory
        self.fps: int = int(meta["fps"])
        self.frame_width: int = int(meta["frame_width"])
        self.frame_height: int = int(meta["frame_height"])
        self.ground_y: int = int(meta["ground_y"])
        self.scale = scale
        self.dpr = dpr
        self.animations: dict[str, Animation] = {}
        # toys (laser dot, yarn ball, catch-reward heart): their own small frame size, their
        # own window, animated like the pet but not part of the pet's animation set
        self.toys: dict[str, Animation] = {}
        # still images that live in their own window (e.g. scratch marks), scaled like frames
        self.overlays: dict[str, QPixmap] = {}
        for name, o in meta.get("overlays", {}).items():
            img = QImage(str(directory / o["image"]))
            if img.isNull():
                raise FileNotFoundError(f"cannot load overlay {directory / o['image']}")
            img = img.convertToFormat(QImage.Format.Format_ARGB32)
            ow, oh = int(o.get("width", img.width())), int(o.get("height", img.height()))
            self.overlays[name] = _build_pixmaps(
                [img], (round(ow * scale * dpr), round(oh * scale * dpr)), dpr)[0]
        for name, a in meta["animations"].items():
            self.animations[name] = self._load_strip(name, a, self.frame_width, self.frame_height)
        for name, t in meta.get("toys", {}).items():
            self.toys[name] = self._load_strip(
                name, t, int(t["frame_width"]), int(t["frame_height"]))

    def _load_strip(self, name: str, a: dict, fw: int, fh: int) -> Animation:
        """One horizontal PNG strip (pet animation or toy) -> a scaled `Animation`."""
        strip = QImage(str(self.directory / a["image"]))
        if strip.isNull():
            raise FileNotFoundError(f"cannot load sprite strip {self.directory / a['image']}")
        strip = strip.convertToFormat(QImage.Format.Format_ARGB32)
        n = int(a["frames"])
        if strip.width() != n * fw or strip.height() != fh:
            raise ValueError(f"{a['image']}: expected {n}x{fw}x{fh}, "
                             f"got {strip.width()}x{strip.height()}")
        images = [strip.copy(i * fw, 0, fw, fh) for i in range(n)]
        size_px = (round(fw * self.scale * self.dpr), round(fh * self.scale * self.dpr))
        # directional sheets (e.g. `look`) have no duration; give them a nominal one
        duration = float(a.get("duration_ms", n * 1000 / self.fps))
        return Animation(
            name=name, duration_ms=duration, loop=bool(a.get("loop", True)),
            images=images, frames=_build_pixmaps(images, size_px, self.dpr),
            _scale_px=size_px, _dpr=self.dpr, order=tuple(a.get("order", ())))

    def __getitem__(self, name: str) -> Animation:
        return self.animations[name]

    @property
    def logical_size(self) -> tuple[int, int]:
        return round(self.frame_width * self.scale), round(self.frame_height * self.scale)

    @property
    def frame_interval_ms(self) -> int:
        return max(1, round(1000 / self.fps))
