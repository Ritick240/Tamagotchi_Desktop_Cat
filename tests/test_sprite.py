import json

import pytest
from PySide6.QtGui import QImage

from byte_pet.sprite import SpriteSheet, frame_index, sprite_dir

EXPECTED_ANIMS = {"bored", "celebrate", "coffee", "curious", "dance", "drag", "eat", "fall",
                  "friend_walk", "friend_wave", "ghost", "greet", "idle", "look", "music",
                  "reading", "sad", "scratch", "sleep", "startled", "tired", "typing",
                  "waiting", "walk", "watching",
                  "stalk", "run", "pounce", "bat", "play_yarn"}   # play / toy animations
EXPECTED_TOYS = {"laser_dot", "yarn_ball", "heart_pop"}


@pytest.mark.parametrize("fps", [30, 60])
def test_sheet_loads_all_animations(qapp, fps):
    sheet = SpriteSheet(sprite_dir(fps))
    meta = json.loads((sprite_dir(fps) / "sheet.json").read_text())
    assert meta["character"] == "miso"
    assert sheet.fps == fps
    assert set(sheet.animations) == EXPECTED_ANIMS
    for name, anim in sheet.animations.items():
        assert anim.n_frames == meta["animations"][name]["frames"]
        assert len(anim.images) == anim.n_frames
        assert anim.frames[0].width() == 64 and anim.frames[0].height() == 74
    assert sheet.ground_y == 66
    assert not sheet["eat"].loop and sheet["walk"].loop
    assert not sheet["pounce"].loop and sheet["stalk"].loop     # one-shot leap vs looping crouch


@pytest.mark.parametrize("fps", [30, 60])
def test_sheet_loads_toys_with_their_own_frame_size(qapp, fps):
    sheet = SpriteSheet(sprite_dir(fps))
    meta = json.loads((sprite_dir(fps) / "sheet.json").read_text())
    assert set(sheet.toys) == EXPECTED_TOYS
    for name, toy in sheet.toys.items():
        spec = meta["toys"][name]
        assert toy.n_frames == spec["frames"]
        assert toy.frames[0].width() == spec["frame_width"]
        assert toy.frames[0].height() == spec["frame_height"]
    assert not sheet["pounce"].loop                             # (toys are separate from anims)
    assert sheet.toys["laser_dot"].loop and not sheet.toys["heart_pop"].loop


@pytest.mark.parametrize("scale,dpr,expected_px,expected_logical", [
    (1.0, 1.0, (64, 74), (64, 74)),
    (2.0, 1.0, (128, 148), (128, 148)),
    (1.5, 1.0, (96, 111), (96, 111)),
    (1.0, 1.5, (96, 111), (64, 74)),
])
def test_scaling_respects_scale_and_dpr(qapp, scale, dpr, expected_px, expected_logical):
    sheet = SpriteSheet(sprite_dir(30), scale=scale, dpr=dpr)
    pm = sheet["idle"].frames[0]
    assert (pm.width(), pm.height()) == expected_px
    assert pm.devicePixelRatio() == pytest.approx(dpr)
    assert sheet.logical_size == expected_logical


def test_mirrored_walk_is_horizontal_flip(qapp):
    sheet = SpriteSheet(sprite_dir(30))
    walk = sheet["walk"]
    src = walk.images[0]
    flipped = walk.pixmap(0, mirrored=True).toImage()
    w = src.width()
    for y in range(0, src.height(), 3):
        for x in range(0, w, 3):
            assert flipped.pixel(x, y) == src.pixel(w - 1 - x, y)
    # cached: same object on second request
    assert walk.pixmap(0, True) is walk.pixmap(0, True)


def test_alpha_hit_test(qapp):
    sheet = SpriteSheet(sprite_dir(30))
    idle = sheet["idle"]
    assert idle.alpha_at(0, 0, 0) == 0          # top-left corner is empty
    assert idle.alpha_at(0, 32, 45) == 255      # body centre is solid
    assert idle.alpha_at(0, -1, 5) == 0         # out of bounds


def test_frame_index_loop_and_oneshot():
    assert frame_index(30, 1000, True, 0) == (0, False)
    assert frame_index(30, 1000, True, 999) == (29, False)
    assert frame_index(30, 1000, True, 1000) == (0, False)
    assert frame_index(30, 1000, True, 2500) == (15, False)
    assert frame_index(60, 2000, False, 1999) == (59, False)
    assert frame_index(60, 2000, False, 5000) == (59, True)
    assert frame_index(10, 1000, True, -5) == (0, False)
    with pytest.raises(ValueError):
        frame_index(0, 1000, True, 0)


@pytest.mark.parametrize("fps", [30, 60])
def test_look_is_directional(qapp, fps):
    sheet = SpriteSheet(sprite_dir(fps))
    look = sheet["look"]
    assert look.directional and look.n_frames == 9
    assert look.order == ("center", "e", "ne", "n", "nw", "w", "sw", "s", "se")
    assert not sheet["idle"].directional
    assert not sheet["startled"].loop and not sheet["eat"].loop


@pytest.mark.parametrize("fps", [30, 60])
def test_scratch_and_its_marks_overlay(qapp, fps):
    sheet = SpriteSheet(sprite_dir(fps), scale=2.0)
    scratch = sheet["scratch"]
    assert not scratch.loop and scratch.duration_ms == 2600
    marks = sheet.overlays["scratch_marks"]
    assert (marks.width(), marks.height()) == (128, 148)
    # seamless hand-off: wherever the marks overlay has a pixel, the last scratch frame is
    # already drawn there at least as solidly (the marks themselves, or the pet over them)
    last = scratch.images[-1]
    src = QImage(str(sprite_dir(fps) / "scratch_marks.png"))
    marked = [(x, y) for y in range(src.height()) for x in range(src.width())
              if src.pixelColor(x, y).alpha() > 0]
    assert len(marked) > 100
    covered = sum(last.pixelColor(x, y).alpha() >= src.pixelColor(x, y).alpha() for x, y in marked)
    assert covered == len(marked)


def test_mirroring_faces_the_way_the_pet_is_heading():
    from byte_pet.brain import LEFT, RIGHT
    from byte_pet.pet_window import mirrored_for
    # right-facing side-view sprites: flip only when heading left (toward a toy on the left)
    for a in ("walk", "run", "stalk", "pounce", "play_yarn"):
        assert mirrored_for(a, LEFT) and not mirrored_for(a, RIGHT), a
    # `bat` is drawn swatting left, so it flips the other way
    assert mirrored_for("bat", RIGHT) and not mirrored_for("bat", LEFT)
    # front-facing sprites are never mirrored
    for a in ("idle", "celebrate", "sleep", "eat", "dance"):
        assert not mirrored_for(a, LEFT) and not mirrored_for(a, RIGHT), a
