"""Generate assets/icons/byte.ico from the first idle frame (nearest-neighbour, crisp pixels).

Usage: python tools/make_icon.py   (needs Pillow)
"""
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "assets" / "sprites" / "30fps" / "idle.png"
DST = ROOT / "assets" / "icons" / "byte.ico"
SIZES = [16, 24, 32, 48, 64, 128, 256]


def main() -> None:
    strip = Image.open(SRC).convert("RGBA")
    frame = strip.crop((0, 0, 64, 74))
    # Crop to the character (drop the soft shadow: rows >= ground_y) and pad to a square.
    body = frame.crop((0, 0, 64, 66))
    bbox = body.getbbox()
    assert bbox, "empty idle frame"
    body = body.crop(bbox)
    side = max(body.size) + 2
    square = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    square.paste(body, ((side - body.width) // 2, (side - body.height) // 2))
    images = [square.resize((s, s), Image.NEAREST) for s in SIZES]
    DST.parent.mkdir(parents=True, exist_ok=True)
    images[-1].save(DST, format="ICO", sizes=[(s, s) for s in SIZES], append_images=images[:-1])
    print(f"wrote {DST}")


if __name__ == "__main__":
    main()
