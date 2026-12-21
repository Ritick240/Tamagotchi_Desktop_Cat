"""Generate smooth, high-frame-rate pixel-art animations for the desktop pet "Byte".

Every animation is a function of time t in [0, 1), so it can be sampled at any FPS.
Art is designed on a 32x32 grid but rendered at 64x74 (K=2, plus headroom), which gives half-pixel
motion steps: smooth movement at 30/60 fps while keeping the crisp pixel-art look.

Usage:  python make_sprites.py            -> builds 30 and 60 fps sets (Byte the robot)
        python make_sprites.py --cat      -> same set for Miso the cat (into ./out_cat)
        python make_sprites.py 24 48      -> any FPS values you like

Outputs (./out/<fps>fps/):
  <anim>.png     horizontal strip of frames, 64x74 each
  sheet.json     frame size, frame counts, fps, loop flags per animation
Previews (./out/): byte_preview_60fps.mp4, byte_preview_30fps.gif
"""
import json
import math
import subprocess
import shutil
import sys
from pathlib import Path
from PIL import Image, ImageDraw

K = 2               # render scale (grid units -> pixels)
G = 32              # design grid
S = G * K           # frame width in pixels (64)
TOP = 5             # extra headroom (grid units) so jumps/antenna never clip
SH = (G + TOP) * K  # frame height in pixels (74)
OUT = Path(__file__).parent / "out"
CHAR = "byte"       # "byte" (robot) or "cat" (tabby cat "Miso") - set from the command line

# ---------------------------------------------------------------- palette
OUTLINE = (34, 32, 52, 255)
BODY = (94, 205, 186, 255)
BODY_DARK = (58, 156, 150, 255)
BELLY = (196, 240, 222, 255)
HILITE = (235, 255, 248, 255)
CHEEK = (255, 140, 160, 255)
EYE = (34, 32, 52, 255)
WHITE = (255, 255, 255, 255)
ANT = (255, 196, 70, 255)
FX = (255, 214, 90)
FX2 = (255, 120, 150)
ZZZ = (150, 170, 255)
SWEAT = (140, 200, 255)
COOKIE = (210, 150, 80, 255)
CHIP = (120, 70, 40, 255)

TAU = math.tau

# cat character "Miso" (orange tabby)
CAT = {"BODY": (252, 182, 110, 255), "BODY_DARK": (236, 150, 86, 255),
       "BELLY": (255, 243, 226, 255), "HILITE": (255, 250, 236, 255),
       "ANT": (255, 182, 196, 255)}          # ANT = inner-ear pink for the cat
STRIPE = (232, 138, 72, 255)
NOSE = (255, 128, 150, 255)
CAT_EYE = (52, 38, 64, 255)
CAT_IRIS = (110, 78, 130, 255)
WHISK = (196, 120, 70, 255)


def q(v):
    """Snap a grid coordinate to the render pixel grid."""
    return int(round(v * K))


def ease(x):
    return 0.5 - 0.5 * math.cos(math.pi * max(0.0, min(1.0, x)))


def wave(t, phase=0.0):
    return math.sin(TAU * (t + phase))


class Pen:
    """Draw with grid-unit float coordinates; everything snaps to the 64px grid."""

    def __init__(self, img):
        self.img = img
        self.d = ImageDraw.Draw(img)

    @staticmethod
    def y(v):
        return q(v + TOP)

    def ell(self, x0, y0, x1, y1, fill=None, outline=None):
        a, b = q(x0), self.y(y0)
        self.d.ellipse((a, b, max(a, q(x1) - 1), max(b, self.y(y1) - 1)), fill=fill,
                       outline=outline, width=K if outline else 0)

    def rect(self, x0, y0, x1, y1, fill):
        a, b = q(x0), self.y(y0)
        self.d.rectangle((a, b, max(a, q(x1) - 1), max(b, self.y(y1) - 1)), fill=fill)

    def dot(self, x, y, c, size=1):
        self.rect(x, y, x + size, y + size, c)

    def line(self, x0, y0, x1, y1, c, w=1):
        self.d.line((q(x0), self.y(y0), q(x1), self.y(y1)), fill=c, width=max(1, int(w * K)))

    def chord(self, x0, y0, x1, y1, a0, a1, fill):
        a, b = q(x0), self.y(y0)
        self.d.chord((a, b, max(a, q(x1) - 1), max(b, self.y(y1) - 1)), a0, a1, fill=fill)


def fx_layer():
    return Image.new("RGBA", (S, SH), (0, 0, 0, 0))


def with_alpha(rgb, a):
    return (*rgb, max(0, min(255, int(a * 255))))


# ---------------------------------------------------------------- the pet
def draw_robot(img, *, dx=0.0, dy=0.0, squash=0.0, eyes="open", eye_open=1.0,
             look=(0.0, 0.0), feet=(0.0, 0.0), arm_r=None, arm_l=None,
             antenna=0.0, blush=0.0, mouth="smile", mouth_open=0.0, shadow=1.0,
             brows=None, pal=None, antenna_style="ball", inflate=0.0):
    """squash >0 wider/shorter, <0 taller/thinner (grid units).
    arm_r / arm_l: None (resting) or angle in degrees (0 = pointing out sideways, 90 = up).
    feet: lift of (left, right) in grid units. eye_open: 0..1 (blinks, sleepy)."""
    p = Pen(img)
    g_ = globals()
    if pal is None:
        pal = CAT if CHAR == "cat" else {}
        if CHAR == "cat" and antenna_style == "ball":
            antenna_style = "ears"
    is_cat = antenna_style == "ears"
    BODY, BODY_DARK, BELLY, HILITE, ANT = (pal.get(k, g_[k]) for k in
                                          ("BODY", "BODY_DARK", "BELLY", "HILITE", "ANT"))

    # shadow shrinks as the pet rises
    lift = max(0.0, -dy)
    sw = 7.5 - lift * 0.6
    sh_layer = fx_layer()
    Pen(sh_layer).ell(15.5 - sw, 28, 15.5 + sw + 1, 30.5,
                      fill=(0, 0, 0, int(70 * shadow * max(0.3, 1 - lift / 8))))
    img.alpha_composite(sh_layer)

    bx0, bx1 = 7 - squash + dx, 25 + squash + dx
    by0, by1 = 9 + squash * 1.6 + dy, 27.5 + dy
    bx0 -= inflate; bx1 += inflate; by0 -= inflate * 1.3
    cx = (bx0 + bx1) / 2

    if is_cat:   # tail behind the body; sways with `antenna`
        pts = []
        b0 = (bx1 - 2.5, by1 - 3.5)
        c1 = (bx1 + 4.5, by1 - 4 + antenna * 0.2)
        tip = (bx1 + 3 + antenna * 0.9, by1 - 11 + abs(antenna) * 0.4)
        for i in range(9):
            u = i / 8
            x = (1 - u) ** 2 * b0[0] + 2 * (1 - u) * u * c1[0] + u * u * tip[0]
            y = (1 - u) ** 2 * b0[1] + 2 * (1 - u) * u * c1[1] + u * u * tip[1]
            pts.append((q(x), Pen.y(y)))
        p.d.line(pts, fill=OUTLINE, width=int(3.5 * K), joint="curve")
        p.d.line(pts, fill=BODY, width=int(2 * K), joint="curve")
        p.d.line(pts[-3:], fill=STRIPE, width=int(2 * K), joint="curve")
        p.ell(tip[0] - 1.75, tip[1] - 1.75, tip[0] + 1.75, tip[1] + 1.75, fill=OUTLINE)
        p.ell(tip[0] - 1, tip[1] - 1, tip[0] + 1, tip[1] + 1, fill=STRIPE)

    # feet
    for fxp, lf in ((10.5, feet[0]), (18.5, feet[1])):
        x = fxp + dx
        y = 25.5 - lf + dy
        p.ell(x, y, x + 3.5, y + 3, fill=BODY_DARK, outline=OUTLINE)

    if antenna_style == "ball":   # antenna (curved via two segments)
        base = (cx, by0 + 0.5)
        mid = (cx + antenna * 0.4, by0 - 2.5)
        tip = (cx + antenna, by0 - 4.5 + abs(antenna) * 0.15)
        p.line(*base, *mid, OUTLINE)
        p.line(*mid, *tip, OUTLINE)
        p.ell(tip[0] - 1.75, tip[1] - 2.5, tip[0] + 1.75, tip[1] + 0.5, fill=ANT, outline=OUTLINE)
    elif antenna_style == "ears":  # cat ears, tips twitch with `antenna`
        for side in (-1, 1):
            bx = cx + side * 5
            tipx = bx + side * 1.5 + antenna * 0.3
            tipy = by0 - 3.5 + abs(antenna) * 0.2
            pts = [(q(bx - 3), Pen.y(by0 + 3)), (q(tipx), Pen.y(tipy)), (q(bx + 3), Pen.y(by0 + 3))]
            p.d.polygon(pts, fill=BODY, outline=OUTLINE)
            ipts = [(q(bx - 1.5), Pen.y(by0 + 2)), (q(tipx), Pen.y(tipy + 1.5)), (q(bx + 1.5), Pen.y(by0 + 2))]
            p.d.polygon(ipts, fill=ANT)

    # arms
    cy = (by0 + by1) / 2 + 2

    def arm(side, ang):
        sx = bx1 - 1 if side > 0 else bx0 + 1
        if ang == "hide":
            return
        if ang is None:
            hx = bx1 - 0.5 if side > 0 else bx0 - 2.5
            p.ell(hx, cy, hx + 3, cy + 3, fill=BODY_DARK, outline=OUTLINE)
            return
        r = math.radians(ang)
        ex = sx + side * math.cos(r) * 4.5
        ey = cy - 1 - math.sin(r) * 4.5
        p.line(sx, cy - 1, ex, ey, OUTLINE, w=1.5)
        p.ell(ex - 1.5, ey - 1.5, ex + 1.5, ey + 1.5, fill=BODY, outline=OUTLINE)

    arm(1, arm_r)
    arm(-1, arm_l)

    # body
    p.ell(bx0, by0, bx1, by1, fill=BODY, outline=OUTLINE)
    p.chord(bx0 + 1, by0 + 1, bx1 - 1, by1 - 1, 25, 155, fill=BODY_DARK)
    p.ell(bx0 + 5, by0 + 9, bx1 - 5, by1 - 1.5, fill=BELLY)
    p.rect(bx0 + 3, by0 + 3, bx0 + 5, by0 + 5, HILITE)
    p.dot(bx0 + 5.5, by0 + 2, HILITE)
    if is_cat:   # tabby forehead stripes
        for sx, top in ((cx - 2.5, 2), (cx - 0.5, 1.2), (cx + 1.5, 2)):
            p.rect(sx, by0 + top, sx + 1, by0 + 4, STRIPE)

    # face
    ex_l, ex_r = cx - 4, cx + 1   # eyes keep their spacing when the body stretches
    ey = by0 + 6
    lx, ly = look
    if eyes == "open":
        h = max(0.5, 4 * eye_open)
        for ex in (ex_l, ex_r):
            top = ey + (4 - h) / 2 + ly
            if h <= 1:
                p.line(ex + lx, ey + 2 + ly, ex + 3 + lx, ey + 2 + ly, EYE)
            else:
                p.rect(ex + lx, top, ex + 3 + lx, top + h, EYE)
                if h >= 2.5:
                    p.dot(ex + 1 + lx, top, WHITE)
    elif eyes == "wide":   # startled: whites with tiny pupils
        for ex in (ex_l, ex_r):
            p.rect(ex - 0.5, ey - 0.5, ex + 3.5, ey + 4.5, EYE)
            p.rect(ex, ey, ex + 3, ey + 4, WHITE)
            p.dot(ex + 1 + lx * 0.5, ey + 1.5 + ly * 0.5, EYE)
    elif eyes == "x":
        for ex in (ex_l, ex_r):
            p.line(ex, ey + 0.5, ex + 3, ey + 3.5, EYE, 0.5)
            p.line(ex + 3, ey + 0.5, ex, ey + 3.5, EYE, 0.5)
    elif eyes == "happy":
        for ex in (ex_l, ex_r):
            p.dot(ex, ey + 2, EYE); p.dot(ex + 1, ey + 1, EYE); p.dot(ex + 2, ey + 2, EYE)
            p.dot(ex + 0.5, ey + 1.5, EYE, 0.5); p.dot(ex + 2, ey + 1.5, EYE, 0.5)

    if blush > 0:
        bl = fx_layer(); bp = Pen(bl)
        c = with_alpha(CHEEK[:3], blush)
        bp.rect(ex_l - 2.5, ey + 4.5, ex_l - 0.5, ey + 5.5, c)
        bp.rect(ex_r + 3.5, ey + 4.5, ex_r + 5.5, ey + 5.5, c)
        img.alpha_composite(bl)

    mx, my = cx - 0.5 + lx * 0.5, ey + 5.5 + ly * 0.5
    if mouth == "smile":
        p.dot(mx - 1, my, EYE); p.dot(mx, my + 1, EYE); p.dot(mx + 1, my, EYE)
    elif mouth == "open":
        h = 1 + 2 * mouth_open
        p.rect(mx - 1, my, mx + 2, my + h, EYE)
        if h > 2:
            p.rect(mx - 0.5, my + h - 1, mx + 1.5, my + h, CHEEK)
    elif mouth == "flat":
        p.line(mx - 1, my + 0.5, mx + 2, my + 0.5, EYE)
    elif mouth == "frown":
        p.dot(mx - 1, my + 1, EYE); p.dot(mx, my, EYE); p.dot(mx + 1, my + 1, EYE)
    elif mouth == "o":
        r = 0.5 + mouth_open
        p.ell(mx + 0.5 - r, my, mx + 0.5 + r, my + 2 * r, fill=EYE)
    if brows == "sad":   # inner ends raised
        p.line(ex_l - 0.5, ey - 1, ex_l + 3, ey - 2.5, EYE)
        p.line(ex_r, ey - 2.5, ex_r + 3.5, ey - 1, EYE)
    elif brows == "focus":  # slightly lowered, flat
        p.line(ex_l, ey - 1.5, ex_l + 3, ey - 1, EYE)
        p.line(ex_r, ey - 1, ex_r + 3, ey - 1.5, EYE)
    if is_cat:   # pink nose + whiskers
        p.rect(mx - 0.5, my - 1.5, mx + 1.5, my - 0.5, NOSE)
        for dyw in (0, 1.5):
            p.line(ex_l - 0.5, ey + 4.5 + dyw, bx0 - 2, ey + 4 + dyw * 1.4, OUTLINE, 0.5)
            p.line(ex_r + 3.5, ey + 4.5 + dyw, bx1 + 2, ey + 4 + dyw * 1.4, OUTLINE, 0.5)
    p.geo = dict(cx=cx, ey=ey, ex_l=ex_l, ex_r=ex_r, bx0=bx0, bx1=bx1, by0=by0, by1=by1, cy=cy)
    return p


def blank():
    return Image.new("RGBA", (S, SH), (0, 0, 0, 0))


def blink_amount(t, at=0.86, length=0.07):
    """1 = open, 0 = closed; smooth close-open around time `at`."""
    x = (t - at) / length
    if 0 <= x <= 1:
        return abs(math.cos(math.pi * x))
    return 1.0


def sparkle(p, x, y, size, c):
    if size <= 0.2:
        return
    p.line(x - size, y, x + size, y, c)
    p.line(x, y - size, x, y + size, c)
    p.dot(x - 0.5, y - 0.5, c)


# ---------------------------------------------------------------- animations
# each: (duration_seconds, loop, fn(t) -> Image)

def a_idle(t):
    f = blank()
    breath = (wave(t) + 1) / 2
    draw_pet(f, squash=breath * 0.8, antenna=wave(t, 0.15) * 1.2,
             eye_open=blink_amount(t), look=(wave(t * 2, 0.3) * 0.5 if 0.3 < t < 0.7 else 0, 0))
    return f


def a_walk(t):
    if CHAR == "cat":
        return cat_walk(t)
    f = blank()
    s = wave(t)
    lf = max(0.0, s) * 2.2
    rf = max(0.0, -s) * 2.2
    bob = -abs(math.sin(TAU * t)) * 1.0
    draw_pet(f, dy=bob, feet=(lf, rf), squash=-bob * 0.3,
             antenna=-1.5 + wave(t, -0.12) * 1.5, look=(0.5, 0))
    return f


def a_waiting(t):
    f = blank()
    arm = 60 + 30 * wave(t * 2)
    hop = -abs(math.sin(math.pi * 2 * t)) * 1.2
    p = draw_pet(f, arm_r=arm, mouth="open", mouth_open=0.5 + 0.5 * wave(t * 2),
                 dy=hop, antenna=wave(t * 2, 0.2) * 1.5, eye_open=blink_amount(t, 0.5, 0.06))
    # bouncing "!" bubble with a pop-in scale pulse
    by = 1.5 + wave(t * 2, 0.25) * 0.75
    p.rect(1.5, by, 8.5, by + 9, OUTLINE)
    p.rect(2.5, by + 1, 7.5, by + 8, WHITE)
    p.rect(4.5, by + 2, 5.5, by + 5.5, FX2 + (255,))
    p.rect(4.5, by + 6.5, 5.5, by + 7.5, FX2 + (255,))
    return f


def a_thinking(t):
    sway = wave(t) * 0.75
    out = blank()
    # glow behind the antenna, drawn first so the pet sits on top
    glow = fx_layer(); gp = Pen(glow)
    g = (wave(t * 2) + 1) / 2
    cx = 16 + sway * 0.5 + wave(t, 0.1) * 1.5
    gp.ell(cx - 3.5, 0.5, cx + 3.5, 7.5, fill=with_alpha(FX, 0.35 * g))
    out.alpha_composite(glow)
    draw_pet(out, dx=sway * 0.5, look=(sway * 0.5, -1), mouth="o", mouth_open=0.2,
             antenna=wave(t, 0.1) * 1.5, squash=(wave(t * 2) + 1) * 0.2)
    # three thought dots that light up in sequence
    lay = fx_layer(); lp = Pen(lay)
    for k in range(3):
        phase = (t * 1.5 - k * 0.22) % 1.0
        gl = max(0.0, math.sin(math.pi * phase))
        c = tuple(int(200 + (FX[i] - 200) * gl) for i in range(3))
        lp.ell(21 + k * 3.5, 2.5 - gl, 23 + k * 3.5, 4.5 - gl, fill=c + (255,))
    out.alpha_composite(lay)
    return out


def a_celebrate(t):
    f = blank()
    # hop: anticipation squash -> jump -> land squash
    if t < 0.15:
        dy, sq = 0, ease(t / 0.15) * 1.5
    elif t < 0.8:
        u = (t - 0.15) / 0.65
        dy, sq = -3.5 * math.sin(math.pi * u), -0.8 * math.sin(math.pi * u)
    else:
        u = (t - 0.8) / 0.2
        dy, sq = 0, 1.5 * (1 - ease(u))
    arms = 70 + 20 * wave(t * 2)
    p = draw_pet(f, dy=dy, squash=sq, eyes="happy", mouth="open", mouth_open=1,
                 arm_r=arms, arm_l=arms, blush=0.9, antenna=wave(t * 2, 0.1) * 2)
    lay = fx_layer(); lp = Pen(lay)
    pts = [(3.5, 7, FX2, 0.0), (28, 5, FX, 0.25), (4.5, 19, FX, 0.5), (27.5, 17, FX2, 0.75),
           (15.5, 1.5, FX, 0.6)]
    for x, y, c, ph in pts:
        s = math.sin(math.pi * ((t * 2 + ph) % 1.0))
        sparkle(lp, x, y, 1.6 * s, with_alpha(c, s))
    f.alpha_composite(lay)
    return f


def a_tired(t):
    f = blank()
    breath = (wave(t) + 1) / 2
    draw_pet(f, squash=1.6 + breath * 0.6, dy=1, eye_open=0.35 + 0.15 * breath,
             mouth="flat", antenna=-3.5 + wave(t, 0.2) * 0.4)
    # sweat drop slides down and fades, then respawns
    lay = fx_layer(); lp = Pen(lay)
    u = (t * 1.5) % 1.0
    a = math.sin(math.pi * u)
    y = 10 + u * 5
    lp.ell(25.5, y, 28, y + 3.5, fill=with_alpha(SWEAT, a), outline=with_alpha(OUTLINE[:3], a))
    f.alpha_composite(lay)
    return f


def a_sleep(t):
    if CHAR == "cat":
        return cat_sleep(t)
    f = blank()
    breath = (wave(t) + 1) / 2
    draw_pet(f, squash=2.2 + breath * 1.0, dy=1, eye_open=0, mouth="o", mouth_open=0.2 + 0.4 * breath,
             antenna=-4.5 + breath * 0.5)
    lay = fx_layer(); lp = Pen(lay)
    for k in range(3):
        u = (t + k / 3) % 1.0
        a = math.sin(math.pi * u)
        x = 21 + u * 7 + math.sin(u * TAU) * 0.8
        y = 11 - u * 10
        sz = 1.5 + u * 1.5
        c = with_alpha(ZZZ, a)
        lp.line(x, y, x + sz, y, c)
        lp.line(x + sz, y, x, y + sz, c)
        lp.line(x, y + sz, x + sz, y + sz, c)
    f.alpha_composite(lay)
    return f


def a_eat(t):
    f = blank()
    chomp = (wave(t * 4) + 1) / 2
    happy = t > 0.75
    p = draw_pet(f, eyes="happy" if happy else "open", mouth="open", mouth_open=chomp,
                 squash=chomp * 0.6, blush=ease((t - 0.6) / 0.3) if t > 0.6 else 0,
                 look=(-0.75, 0.5) if not happy else (0, 0), arm_l=20 + 10 * chomp if t < 0.75 else None)
    remain = 1 - ease(t / 0.75)
    if remain > 0.05:
        r = 2.5 * remain + 0.5
        cx, cy = 3.5, 21.5
        p.ell(cx - r, cy - r, cx + r, cy + r, fill=COOKIE, outline=OUTLINE)
        if r > 1.5:
            p.dot(cx - 1, cy - 0.5, CHIP); p.dot(cx + 0.5, cy + 0.5, CHIP)
    # crumbs
    lay = fx_layer(); lp = Pen(lay)
    for k in range(3):
        u = (t * 4 + k * 0.33) % 1.0
        if t < 0.8:
            lp.dot(9 - u * 3 + k, 21 + u * 6, with_alpha((210, 150, 80), 1 - u), 0.5)
    f.alpha_composite(lay)
    return f


def a_fall(t):
    f = blank()
    flail = 70 + 25 * wave(t * 2)
    draw_pet(f, squash=-1.8, mouth="open", mouth_open=0.8, arm_r=flail, arm_l=140 - flail,
             feet=(1.5 + wave(t * 2) * 0.5, 1.5 - wave(t * 2) * 0.5), dy=-1,
             antenna=wave(t * 2, 0.25) * 2.5, shadow=0.4)
    return f


def a_drag(t):
    f = blank()
    sw = wave(t)
    draw_pet(f, squash=-1, dy=-2, dx=sw * 0.75, mouth="o", mouth_open=0.4,
             feet=(1.5 + sw * 0.75, 1.5 - sw * 0.75), antenna=-sw * 2.5, look=(-sw * 0.5, 0),
             shadow=0.5)
    return f



KEYB = (64, 66, 88, 255)
KEYB_TOP = (96, 100, 128, 255)
KEY = (170, 176, 200, 255)
GLASS_TINT = (190, 225, 255)
CLOUD = (70, 74, 92)
CLOUD_HI = (104, 108, 128)
RAIN = (120, 160, 220)
TEAR = (150, 205, 255)


def a_typing(t):
    """Wears glasses and types along with the user."""
    f = blank()
    taps = 6                                      # taps per loop (integer -> seamless)
    s = wave(t * taps)
    lh = max(0.0, s)                              # left hand lift
    rh = max(0.0, -s)                             # right hand lift
    nod = abs(s) * 0.25
    p = draw_pet(f, dy=0.5 + nod, squash=0.3, look=(0.25 * math.copysign(1, s), 1.0),
                 eye_open=blink_amount(t, 0.62, 0.06), mouth="flat",
                 arm_r="hide", arm_l="hide", antenna=wave(t * taps / 2) * 0.8)
    g = p.geo
    # glasses: tinted lenses + frames + bridge + moving glint
    lay = fx_layer(); lp = Pen(lay)
    for ex in (g["ex_l"], g["ex_r"]):
        lp.rect(ex - 1, g["ey"] - 0.5, ex + g.get("ew", 3) + 1, g["ey"] + 4.5 + (g.get("ew", 3) - 3), with_alpha(GLASS_TINT, 0.22))
    f.alpha_composite(lay)
    for ex in (g["ex_l"], g["ex_r"]):
        x0, y0, x1, y1 = ex - 1, g["ey"] - 0.5, ex + g.get("ew", 3) + 0.5, g["ey"] + 4 + (g.get("ew", 3) - 3)
        th = 0.5   # thin 1px frames
        p.line(x0, y0, x1, y0, OUTLINE, th); p.line(x0, y1, x1, y1, OUTLINE, th)
        p.line(x0, y0, x0, y1, OUTLINE, th); p.line(x1, y0, x1, y1, OUTLINE, th)
    p.line(g["ex_l"] + g.get("ew", 3) + 0.5, g["ey"] + 1, g["ex_r"] - 1, g["ey"] + 1, OUTLINE, 0.5)  # bridge
    gl = (t * 1.0) % 1.0
    if gl < 0.25:                                 # glint sweeps across the lenses
        gx = g["ex_l"] - 0.5 + (gl / 0.25) * 10
        p.dot(gx, g["ey"], WHITE); p.dot(gx + 0.5, g["ey"] + 0.5, WHITE)
    # keyboard in front of the belly
    kx0, kx1 = g["cx"] - 8, g["cx"] + 8
    ky0 = g["by1"] - 3.5
    p.rect(kx0, ky0 + 1, kx1, ky0 + 4.5, OUTLINE)
    p.rect(kx0 + 0.5, ky0 + 1.5, kx1 - 0.5, ky0 + 4, KEYB)
    p.rect(kx0 + 0.5, ky0 + 1.5, kx1 - 0.5, ky0 + 2, KEYB_TOP)
    pressed = int((t * taps * 2) * 7.3) % 10
    for i in range(10):
        kx = kx0 + 1.5 + i * 1.4
        c = FX + (255,) if i == pressed and (lh > 0.6 or rh > 0.6) else KEY
        p.rect(kx, ky0 + 2.5, kx + 1, ky0 + 3, c)
    p.rect(g["cx"] - 3, ky0 + 3.5, g["cx"] + 3, ky0 + 4, KEY)   # space bar
    # hands tapping
    for hx, lift in ((g["cx"] - 5, lh), (g["cx"] + 3, rh)):
        hy = ky0 + 0.5 - lift * 1.5
        p.ell(hx, hy, hx + 2.5, hy + 2.5, fill=BODY, outline=OUTLINE)
    # little tap marks
    lay = fx_layer(); lp = Pen(lay)
    for hx, lift in ((g["cx"] - 5, lh), (g["cx"] + 3, rh)):
        a = max(0.0, 1 - lift * 3)
        if a > 0.05:
            lp.dot(hx - 1, ky0, with_alpha(FX, a * 0.8), 0.5)
            lp.dot(hx + 3, ky0, with_alpha(FX, a * 0.8), 0.5)
    f.alpha_composite(lay)
    return f


def _body_top(g, x):
    """y of the top edge of the body ellipse at x (for raindrop impacts)."""
    a = (g["bx1"] - g["bx0"]) / 2
    b = (g["by1"] - g["by0"]) / 2
    cxe = (g["bx0"] + g["bx1"]) / 2
    cye = (g["by0"] + g["by1"]) / 2
    u = (x - cxe) / a
    if abs(u) >= 1:
        return None
    return cye - b * math.sqrt(1 - u * u)


def a_sad(t):
    """Droopy, teary, with a little rain cloud over its head."""
    breath = (wave(t) + 1) / 2
    pet = blank()
    p = draw_pet(pet, squash=0.9 + breath * 0.3, dy=1, look=(0, 1), eye_open=0.85,
                 mouth="frown", brows="sad", antenna=-3.5 + wave(t, 0.3) * 0.4,
                 arm_r=None, arm_l=None)
    g = p.geo
    # tear slides down one cheek, loops twice per cycle
    u = (t * 2) % 1.0
    ta = math.sin(math.pi * u)
    tl = fx_layer(); tp = Pen(tl)
    tx = g["ex_l"] + 0.5
    ty = g["ey"] + 4 + u * 5
    tp.ell(tx, ty, tx + 1.5, ty + 2, fill=with_alpha(TEAR, ta))
    pet.alpha_composite(tl)
    # gloomy blue-grey tint on the pet
    rgb = pet.convert("RGB")
    tint = Image.blend(rgb, Image.new("RGB", pet.size, (80, 96, 135)), 0.18)
    tint.putalpha(pet.getchannel("A"))
    f = tint

    # rain: drops fall from cloud to Byte's head (integer speeds -> seamless loop)
    cloud_bob = wave(t) * 0.5
    cx = 16 + wave(t, 0.2) * 0.75
    cbase = 2.5 + cloud_bob
    rain = fx_layer(); rp = Pen(rain)
    drops = [(-4.5, 0.00, 3), (-1.5, 0.37, 3), (1.5, 0.71, 3), (4.0, 0.18, 3), (-3.0, 0.55, 2),
             (2.8, 0.90, 2)]
    for ox, ph, spd in drops:
        x = cx + ox
        top = _body_top(g, x) or g["by1"]
        u = (t * spd + ph) % 1.0
        y = cbase + u * (top - cbase)
        if u < 0.92:
            rp.line(x, y, x - 0.3, y + 1.5, with_alpha(RAIN, 0.85))
        else:                                       # splash
            k = (u - 0.92) / 0.08
            a = 1 - k
            rp.dot(x - 1 - k, top - 0.5 - k * 0.5, with_alpha(RAIN, a), 0.5)
            rp.dot(x + 1 + k, top - 0.5 - k * 0.5, with_alpha(RAIN, a), 0.5)
    f.alpha_composite(rain)

    # cloud on top of everything
    cl = fx_layer(); cp = Pen(cl)
    puffs = [(-6.5, 0.5, 4.5), (-2.5, -1.5, 5.5), (2.5, -1.0, 5.0), (6.0, 0.8, 4.0), (0, 0.8, 5.5)]
    for ox, oy, r in puffs:                     # outline pass
        cp.ell(cx + ox - r / 2 - 0.5, cbase - 3 + oy - r / 2 - 0.5,
               cx + ox + r / 2 + 0.5, cbase - 3 + oy + r / 2 + 0.5, fill=OUTLINE)
    for ox, oy, r in puffs:                     # fill pass
        cp.ell(cx + ox - r / 2, cbase - 3 + oy - r / 2, cx + ox + r / 2, cbase - 3 + oy + r / 2,
               fill=CLOUD + (255,))
    cp.ell(cx - 4.5, cbase - 6, cx - 0.5, cbase - 4, fill=CLOUD_HI + (255,))
    cp.ell(cx + 1, cbase - 5.5, cx + 4, cbase - 4, fill=CLOUD_HI + (255,))
    f.alpha_composite(cl)
    return f



# ================================================================ extra activities
BOOK = (126, 84, 160, 255)
PAGE = (250, 244, 226, 255)
PAGE_SH = (220, 210, 186, 255)
MUG = (236, 92, 84, 255)
MUG_HI = (255, 150, 140, 255)
COFFEE = (110, 66, 40, 255)
STEAM = (235, 235, 245)
PHONES = (60, 62, 80, 255)
PHONES_HI = (240, 110, 130, 255)
NOTE_C = (130, 110, 230)
BUCKET_R = (230, 70, 70, 255)
BUCKET_W = (250, 245, 240, 255)
POP = (255, 244, 200, 255)
SCREEN = (120, 170, 255)
GAUGE_BG = (60, 60, 80, 255)
GAUGE_HI = (240, 80, 80)
PEBBLE = (150, 146, 140, 255)
HEART = (255, 90, 120)
GHOST = (225, 235, 255)
GHOST_SH = (180, 195, 235)
FRIEND = {"BODY": (246, 160, 200, 255), "BODY_DARK": (214, 118, 168, 255),
          "BELLY": (255, 226, 238, 255), "HILITE": (255, 244, 250, 255),
          "ANT": (255, 196, 210, 255)}


def note(p, x, y, c):
    """Tiny music note glyph (head at bottom-left)."""
    p.ell(x, y + 2, x + 2, y + 3.5, fill=c)
    p.line(x + 1.5, y + 2.5, x + 1.5, y, c, 0.5)
    p.line(x + 1.5, y, x + 2.5, y + 0.8, c, 0.5)


def hand(p, x, y, pal=None):
    body = PAW if CHAR == "cat" else (pal or {}).get("BODY", BODY)
    p.ell(x, y, x + 2.5, y + 2.5, fill=body, outline=OUTLINE)


# ---------------------------------------------------------------- Claude-related
def a_context_full(t):
    """Context window almost full: puffed up, straining, with a red gauge."""
    f = blank()
    wob = wave(t * 2) * 0.35
    hic = 0.6 < t < 0.7
    hdy = -1.2 * math.sin(math.pi * (t - 0.6) / 0.1) if hic else 0
    p = draw_pet(f, inflate=1.6 + wob, squash=0.4, dy=0.5 + hdy, eye_open=0.55,
                 mouth="o", mouth_open=0.6 if hic else 0.15, blush=0.7,
                 antenna=wave(t, 0.2) * 0.8, look=(0, -0.5))
    g = p.geo
    # cheeks puffed (light circles)
    lay = fx_layer(); lp = Pen(lay)
    for x in (g["ex_l"] - 3, g["ex_r"] + 3):
        lp.ell(x, g["ey"] + 3.5, x + 3, g["ey"] + 6.5, fill=with_alpha(HILITE[:3], 0.35))
    # gauge above, nearly full, pulsing red
    gx0, gy = 7.5, -3.5
    lp.rect(gx0 - 0.5, gy - 0.5, gx0 + 17.5, gy + 2.5, OUTLINE)
    lp.rect(gx0, gy, gx0 + 17, gy + 2, GAUGE_BG)
    fill = 15.5 + 1.0 * (wave(t * 2) + 1) / 2
    pulse = 0.65 + 0.35 * (wave(t * 2) + 1) / 2
    lp.rect(gx0, gy, gx0 + fill, gy + 2, with_alpha(GAUGE_HI, pulse))
    lp.rect(gx0, gy, gx0 + fill, gy + 0.5, with_alpha((255, 170, 170), pulse))
    # sweat
    u = (t * 2) % 1.0
    lp.ell(g["bx1"] - 2, g["by0"] + 3 + u * 4, g["bx1"] + 0.5, g["by0"] + 6.5 + u * 4,
           fill=with_alpha(SWEAT, math.sin(math.pi * u)))
    f.alpha_composite(lay)
    return f


def a_reading(t):
    """Sits and reads a book; eyes scan lines, page flips."""
    f = blank()
    scan = (t * 3) % 1.0                      # three lines per loop
    flip = 0.78 < t < 0.95
    p = draw_pet(f, dy=0.5, look=(-0.75 + 1.5 * scan if not flip else 0, 1.0),
                 eye_open=blink_amount(t, 0.4, 0.05), mouth="smile",
                 arm_r="hide", arm_l="hide", antenna=wave(t, 0.1) * 0.6)
    g = p.geo
    cx = g["cx"]
    by = g["by1"] - 6.5
    # book: cover then two pages
    p.rect(cx - 8, by - 0.5, cx + 8, by + 6.5, OUTLINE)
    p.rect(cx - 7.5, by, cx + 7.5, by + 6, BOOK)
    p.rect(cx - 7, by - 0.5, cx - 0.5, by + 5.5, PAGE)
    p.rect(cx + 0.5, by - 0.5, cx + 7, by + 5.5, PAGE)
    p.line(cx, by - 0.5, cx, by + 5.5, PAGE_SH, 0.5)
    for i in range(3):                       # text lines
        ly = by + 1 + i * 1.5
        p.line(cx - 6, ly, cx - 1.5, ly, PAGE_SH, 0.5)
        p.line(cx + 1.5, ly, cx + 6, ly, PAGE_SH, 0.5)
    if flip:                                 # page sweeping right -> left
        u = ease((t - 0.78) / 0.17)
        w = math.cos(math.pi * u) * 6.5     # signed width of the turning page
        x0, x1 = (cx, cx + w) if w > 0 else (cx + w, cx)
        p.rect(x0, by - 1 - math.sin(math.pi * u) * 1.5, x1 + 0.01, by + 5, PAGE)
        p.line(cx + w, by - 1 - math.sin(math.pi * u) * 1.5, cx + w, by + 5, PAGE_SH, 0.5)
    hand(p, cx - 9.5, by + 2.5)
    hand(p, cx + 7, by + 2.5)
    return f


# ---------------------------------------------------------------- your activity
def a_coffee(t):
    """Coffee break: holds a mug, sips, steam rises."""
    f = blank()
    sip = ease((t - 0.25) / 0.12) if t < 0.37 else (1 - ease((t - 0.6) / 0.12) if t > 0.6 else 1)
    sip = sip if 0.25 <= t <= 0.72 else 0
    p = draw_pet(f, dy=0.5, eyes="happy" if sip > 0.5 else "open",
                 eye_open=blink_amount(t, 0.9, 0.05), mouth="smile" if sip < 0.5 else "flat",
                 arm_r="hide", arm_l="hide", blush=0.5 * sip, antenna=wave(t, 0.2) * 0.6)
    g = p.geo
    mx = g["cx"] - 2 + sip * 0.5
    my = g["by1"] - 5.5 - sip * 6.5
    tilt = sip * 1.0
    p.rect(mx - 0.5, my - 0.5, mx + 5.5, my + 5.5, OUTLINE)
    p.rect(mx, my, mx + 5, my + 5, MUG)
    p.rect(mx, my, mx + 1, my + 5, MUG_HI)
    p.rect(mx + 0.5, my, mx + 4.5, my + 0.5 + tilt * 0.5, COFFEE)
    p.ell(mx + 4.5, my + 1, mx + 7.5, my + 4, outline=OUTLINE)      # handle
    hand(p, mx - 2, my + 2)
    hand(p, mx + 5.5, my + 2.5)
    lay = fx_layer(); lp = Pen(lay)
    for k in range(2):                       # steam wisps
        u = (t * 2 + k * 0.5) % 1.0
        a = math.sin(math.pi * u) * (1 - sip * 0.7)
        sx = mx + 1.5 + k * 2 + math.sin(u * TAU + k) * 0.8
        sy = my - 1 - u * 5
        lp.line(sx, sy, sx + 0.5, sy - 1.5, with_alpha(STEAM, a), 0.5)
    f.alpha_composite(lay)
    return f


def a_music(t):
    """Headphones on, bobbing to the beat, notes float up."""
    f = blank()
    beat = abs(math.sin(math.pi * t * 4))   # 4 beats per loop
    sway = wave(t * 2) * 0.75
    p = draw_pet(f, dx=sway, dy=-beat * 1.0, squash=(1 - beat) * 0.6, eyes="happy", mouth="smile",
                 blush=0.5, antenna=-sway * 2, arm_r=None, arm_l=None, feet=(beat * 0.8, 0))
    g = p.geo
    # headband arc + ear cups
    p.d.arc((q(g["bx0"] - 0.5), Pen.y(g["by0"] - 1.5), q(g["bx1"] + 0.5) - 1, Pen.y(g["by0"] + 18)),
            192, 348, fill=PHONES, width=K * 1)
    for x in (g["bx0"] - 1.5, g["bx1"] - 1.5):
        p.rect(x - 0.5, g["ey"] - 0.5, x + 3.5, g["ey"] + 5.5, OUTLINE)
        p.rect(x, g["ey"], x + 3, g["ey"] + 5, PHONES)
        p.rect(x + 0.5, g["ey"] + 1, x + 2.5, g["ey"] + 2, PHONES_HI)
    lay = fx_layer(); lp = Pen(lay)
    for k, (ox, ph) in enumerate(((-3, 0.0), (26, 0.5), (24, 0.25))):
        u = (t * 2 + ph) % 1.0
        a = math.sin(math.pi * u)
        note(lp, ox + 2 + math.sin(u * TAU) * 1.0 if ox < 0 else ox + math.sin(u * TAU) * 1.0,
             14 - u * 12, with_alpha(NOTE_C if k != 1 else FX2, a))
    f.alpha_composite(lay)
    return f


def a_watching(t):
    """Sitting and watching a video with popcorn; screen glow flickers on the face."""
    chew = 0.35 < t < 0.65
    pet = blank()
    p = draw_pet(pet, dy=0.5, look=(0, -0.5), eye_open=blink_amount(t, 0.85, 0.05),
                 mouth="o" if chew and (t * 12) % 1 < 0.5 else "smile", mouth_open=0.3,
                 arm_r="hide", arm_l="hide", antenna=wave(t, 0.3) * 0.5)
    g = p.geo
    # screen glow
    glow = 0.10 + 0.06 * (wave(t * 3) + 1) / 2 + (0.05 if 0.48 < t < 0.52 else 0)
    rgb = pet.convert("RGB")
    lit = Image.blend(rgb, Image.new("RGB", pet.size, SCREEN), glow)
    lit.putalpha(pet.getchannel("A"))
    f = lit
    p = Pen(f)
    # popcorn bucket on the left side
    bx, byb = g["bx0"] - 3.5, g["by1"] - 8.5
    p.rect(bx - 0.5, byb - 0.5, bx + 7.5, byb + 8.5, OUTLINE)
    for i in range(7):
        p.rect(bx + i, byb, bx + i + 1, byb + 8, BUCKET_R if i % 2 == 0 else BUCKET_W)
    for k, (ox, oy) in enumerate(((0.5, -1.5), (2.5, -2.5), (4.5, -1.5), (6, -2), (1.5, -3), (3.5, -3.5))):
        p.ell(bx + ox - 0.5, byb + oy, bx + ox + 1.5, byb + oy + 2, fill=POP, outline=OUTLINE)
    # hand dips into bucket then to mouth
    if chew:
        u = (t - 0.35) / 0.3
        hx = bx + 6 + (g["cx"] - 2 - bx - 6) * math.sin(math.pi * min(1, u * 1.4))
        hy = byb + 1 - (byb + 1 - g["ey"] - 5) * math.sin(math.pi * min(1, u * 1.4))
    else:
        hx, hy = bx + 6, byb + 1
    hand(p, hx, hy)
    hand(p, g["bx1"] - 2, g["by1"] - 7)
    return f


def a_curious(t):
    """Leans in and tilts, a '?' pops above its head."""
    f = blank()
    lean = ease((t / 0.3)) if t < 0.3 else (1 if t < 0.75 else 1 - ease((t - 0.75) / 0.25))
    tilt = wave(t * 2) * 0.5 * lean
    p = draw_pet(f, dx=1.2 * lean, squash=-0.5 * lean, look=(1.0 * lean, -0.5 * lean),
                 eye_open=blink_amount(t, 0.55, 0.05), mouth="o", mouth_open=0.3 * lean,
                 antenna=2.5 * lean + tilt * 2, arm_r=None, arm_l=None)
    lay = fx_layer(); lp = Pen(lay)
    a = min(1, lean * 1.5)
    if a > 0.05:
        qx, qy = 24, -2 + (1 - lean) * 2 + wave(t * 2) * 0.4
        c = with_alpha(OUTLINE[:3], a)
        lp.line(qx, qy + 0.5, qx + 1, qy, c, 0.5); lp.line(qx + 1, qy, qx + 2.5, qy, c, 0.5)
        lp.line(qx + 3, qy + 0.5, qx + 3, qy + 2, c, 0.5); lp.line(qx + 3, qy + 2, qx + 1.5, qy + 3, c, 0.5)
        lp.line(qx + 1.5, qy + 3, qx + 1.5, qy + 4, c, 0.5); lp.dot(qx + 1.5, qy + 5, c, 0.5)
    f.alpha_composite(lay)
    return f


LOOK_DIRS = ["center", "e", "ne", "n", "nw", "w", "sw", "s", "se"]


def look_frame(direction):
    f = blank()
    vec = {"center": (0, 0), "e": (1, 0), "ne": (0.8, -0.8), "n": (0, -1), "nw": (-0.8, -0.8),
           "w": (-1, 0), "sw": (-0.8, 0.8), "s": (0, 1), "se": (0.8, 0.8)}[direction]
    draw_pet(f, dx=vec[0] * 0.5, look=(vec[0] * 1.0, vec[1] * 1.0), antenna=vec[0] * 1.5,
             mouth="smile")
    return f


def a_startled(t):
    """Jumps in surprise, eyes wide, shock lines."""
    f = blank()
    if t < 0.1:
        dy, sq = 0, ease(t / 0.1) * 1.2
    elif t < 0.55:
        u = (t - 0.1) / 0.45
        dy, sq = -4.5 * math.sin(math.pi * u), -1.5 * math.sin(math.pi * u)
    else:
        u = (t - 0.55) / 0.45
        dy, sq = 0, 1.2 * (1 - ease(u)) * math.cos(u * 6)
    shock = 0.1 < t < 0.7
    p = draw_pet(f, dy=dy, squash=sq, eyes="wide" if t < 0.85 else "open", mouth="open",
                 mouth_open=0.8 if shock else 0.2, arm_r=110 if shock else None,
                 arm_l=110 if shock else None, antenna=wave(t * 3) * 2.5 * (1 - t),
                 feet=(1.5, 1.5) if shock else (0, 0))
    if shock:
        g = p.geo
        lay = fx_layer(); lp = Pen(lay)
        a = math.sin(math.pi * (t - 0.1) / 0.6)
        c = with_alpha(FX2, a)
        top = g["by0"] - 2
        for (x0, y0, x1, y1) in ((g["bx0"] - 3, top + 2, g["bx0"] - 5, top), (g["cx"] - 5, top - 2, g["cx"] - 6, top - 4),
                                 (g["bx1"] + 3, top + 2, g["bx1"] + 5, top), (g["cx"] + 5, top - 2, g["cx"] + 6, top - 4)):
            lp.line(x0, y0, x1, y1, c, 0.5)
        f.alpha_composite(lay)
    return f


def a_bored(t):
    """Big yawn, then kicks a pebble that rolls away."""
    f = blank()
    yawn = math.sin(math.pi * t / 0.4) if t < 0.4 else 0
    kick = math.sin(math.pi * (t - 0.5) / 0.15) if 0.5 < t < 0.65 else 0
    p = draw_pet(f, squash=0.8 - yawn * 1.3, dy=0.5 - yawn * 0.5,
                 eye_open=0.6 * (1 - yawn) if yawn > 0.2 else 0.6, eyes="open",
                 mouth="open" if yawn > 0.2 else "flat", mouth_open=yawn,
                 arm_r=40 + 60 * yawn if yawn > 0.3 else None, arm_l=40 + 60 * yawn if yawn > 0.3 else None,
                 feet=(0, kick * 2.2), antenna=-2.5 + yawn * 2.5, look=(0.75 if t > 0.45 else 0, 0.5))
    # pebble: sits at right foot, rolls away after kick, fades back in
    if t < 0.62:
        px_, a = 22.5, min(1, t / 0.08) if t < 0.08 else 1
    else:
        u = (t - 0.62) / 0.38
        px_, a = 22.5 + ease(u) * 8, 1 - u
    lay = fx_layer(); lp = Pen(lay)
    lp.ell(px_, 27, px_ + 2, 28.5, fill=with_alpha(PEBBLE[:3], a), outline=with_alpha(OUTLINE[:3], a))
    f.alpha_composite(lay)
    if yawn > 0.5:   # little yawn tear
        g = p.geo
        p.dot(g["ex_r"] + 3, g["ey"] + 3, with_alpha(TEAR, yawn), 0.5)
    return f


# ---------------------------------------------------------------- rare surprises
def a_dance(t):
    """Side-to-side groove with hops, arms alternating, sparkles."""
    f = blank()
    beat = (t * 4) % 1.0
    hop = math.sin(math.pi * beat)
    side = wave(t * 2)
    p = draw_pet(f, dx=side * 1.5, dy=-hop * 1.5, squash=(1 - hop) * 0.8 - 0.3,
                 eyes="happy", mouth="open", mouth_open=0.6, blush=0.8,
                 arm_r=90 + 40 * side, arm_l=90 - 40 * side, feet=(hop * 1.2 if side > 0 else 0, hop * 1.2 if side < 0 else 0),
                 antenna=-side * 3)
    lay = fx_layer(); lp = Pen(lay)
    for k, (x, y) in enumerate(((3, 4), (28, 6), (2, 18), (28.5, 20))):
        s = math.sin(math.pi * ((t * 2 + k * 0.25) % 1.0))
        if k % 2:
            note(lp, x - 1, y - 2, with_alpha(NOTE_C, s))
        else:
            sparkle(lp, x, y, 1.5 * s, with_alpha(FX, s))
    f.alpha_composite(lay)
    return f


def a_ghost(t):
    """Byte's ghost: floats, translucent, wavy tail, x-eyes."""
    lay = blank()
    p = Pen(lay)
    fy = wave(t) * 1.5 - 2
    fx_ = wave(t, 0.25) * 0.6
    x0, x1 = 8 + fx_, 24 + fx_
    y0, y1 = 6 + fy, 26 + fy
    if CHAR == "cat":   # ghost cat ears
        for side in (-1, 1):
            ex = (x0 + x1) / 2 + side * 4.5
            p.d.polygon([(q(ex - 3), Pen.y(y0 + 4)), (q(ex + side * 1.5), Pen.y(y0 - 3)),
                         (q(ex + 3), Pen.y(y0 + 4))], fill=GHOST + (255,), outline=OUTLINE)
    # body: round top + straight sides
    p.ell(x0, y0, x1, y0 + 16, fill=OUTLINE)
    p.rect(x0, y0 + 8, x1, y1, OUTLINE)
    p.ell(x0 + 1, y0 + 1, x1 - 1, y0 + 15, fill=GHOST + (255,))
    p.rect(x0 + 1, y0 + 8, x1 - 1, y1, GHOST + (255,))
    p.rect(x0 + 1, y0 + 12, x1 - 1, y1, GHOST_SH + (255,))
    p.rect(x0 + 3, y0 + 3, x0 + 5, y0 + 5, WHITE)
    # wavy hem: scallops moving sideways (cut out with transparent circles)
    ph = (t * 2) % 1.0
    for i in range(-1, 6):
        cxs = x0 + (i + ph) * 4
        p.d.ellipse((q(cxs - 2), Pen.y(y1 - 2.2), q(cxs + 2), Pen.y(y1 + 1.8)), fill=(0, 0, 0, 0))
    # little antenna ghost-wisp (robot only)
    if CHAR != "cat":
        p.line((x0 + x1) / 2, y0, (x0 + x1) / 2 + wave(t) * 1.5, y0 - 3, OUTLINE, 0.5)
        p.ell((x0 + x1) / 2 - 1.5 + wave(t) * 1.5, y0 - 5, (x0 + x1) / 2 + 1.5 + wave(t) * 1.5, y0 - 2.5,
              fill=(255, 230, 150, 255), outline=OUTLINE)
    # face
    cx = (x0 + x1) / 2
    for ex in (cx - 4, cx + 1):
        p.line(ex, y0 + 6, ex + 3, y0 + 9, EYE, 0.5)
        p.line(ex + 3, y0 + 6, ex, y0 + 9, EYE, 0.5)
    p.ell(cx - 1, y0 + 11, cx + 1.5, y0 + 13.5, fill=EYE)
    # translucency
    a = lay.getchannel("A").point(lambda v: int(v * 0.78))
    lay.putalpha(a)
    f = blank()
    sh = fx_layer()
    Pen(sh).ell(10, 28.5, 22, 30.5, fill=(0, 0, 0, int(35 + 15 * (wave(t) + 1) / 2)))
    f.alpha_composite(sh)
    f.alpha_composite(lay)
    return f


def a_greet(t):
    """Greets a friend: waves with a heart bubble."""
    f = blank()
    arm = 70 + 35 * wave(t * 3)
    hop = abs(math.sin(math.pi * t * 2)) * 1.0
    p = draw_pet(f, dy=-hop, eyes="happy", mouth="open", mouth_open=0.5, blush=0.9, arm_r=arm,
                 antenna=wave(t * 2) * 1.5)
    lay = fx_layer(); lp = Pen(lay)
    by = -1.5 + wave(t * 2, 0.25) * 0.6
    s = 1 + 0.12 * wave(t * 2)
    hx = 4
    # heart from two circles + triangle
    r = 1.6 * s
    lp.ell(hx - r, by - r, hx + r, by + r, fill=with_alpha(HEART, 1))
    lp.ell(hx + 2.4 * s - r, by - r, hx + 2.4 * s + r, by + r, fill=with_alpha(HEART, 1))
    lp.d.polygon([(q(hx - r), Pen.y(by + 0.3)), (q(hx + 2.4 * s + r), Pen.y(by + 0.3)),
                  (q(hx + 1.2 * s), Pen.y(by + 3.2 * s))], fill=with_alpha(HEART, 1))
    lp.dot(hx - 0.5, by - 0.8, with_alpha((255, 220, 230), 1), 0.5)
    f.alpha_composite(lay)
    return f


def draw_pet(img, cat=None, **kw):
    """Draw the active character. Robot by default; real cat when CHAR == 'cat'
    (an explicit pal={} forces the robot, cat=True forces a cat)."""
    if cat or (cat is None and kw.get("pal") is None and CHAR == "cat"):
        return draw_cat(img, **kw)
    return draw_robot(img, **kw)


FRIEND_CAT = {**FRIEND, "ANT": (255, 206, 222, 255), "STRIPE": (222, 120, 170, 255),
              "NOSE": (230, 90, 130, 255)}


def friend_style():
    """Byte's visitor is Pixie (pink cat); Miso the cat's visitor is Byte the robot."""
    if CHAR == "cat":
        return {"pal": {}, "antenna_style": "ball", "cat": False}   # Byte visits Miso
    return {"pal": FRIEND_CAT, "cat": True}                      # Pixie (pink cat) visits Byte


def a_friend_walk(t):
    if CHAR != "cat":
        return cat_walk(t, FRIEND_CAT)
    f = blank()
    s = wave(t)
    bob = -abs(math.sin(TAU * t)) * 1.0
    draw_pet(f, dy=bob + 1.5, squash=0.6 - bob * 0.3, inflate=-1.2, feet=(max(0, s) * 2, max(0, -s) * 2),
             antenna=wave(t, -0.12) * 1.5, look=(0.5, 0), **friend_style(),
             mouth="smile", blush=0.6)
    return f


def a_friend_wave(t):
    f = blank()
    arm = 70 + 35 * wave(t * 3)
    hop = abs(math.sin(math.pi * t * 2)) * 0.8
    draw_pet(f, dy=1.5 - hop, squash=0.6, inflate=-1.2, eyes="happy", mouth="open", mouth_open=0.5,
             blush=0.9, arm_l=arm, **friend_style(), antenna=wave(t * 2) * 1.5)
    return f



# ================================================================ real cat body ("Miso" / "Pixie")
PAW = (255, 242, 228, 255)
MUZZLE = (255, 238, 216, 255)


def _cat_pal(pal):
    base = dict(CAT)
    if pal:
        base.update(pal)
    return base


def _ear(p, base_l, base_r, tip, fill, inner):
    p.d.polygon([(q(base_l[0]), Pen.y(base_l[1])), (q(tip[0]), Pen.y(tip[1])),
                 (q(base_r[0]), Pen.y(base_r[1]))], fill=fill, outline=OUTLINE)
    # inner ear: shrink toward centroid
    cxm = (base_l[0] + base_r[0] + tip[0]) / 3
    cym = (base_l[1] + base_r[1] + tip[1]) / 3
    pts = [(cxm + (x - cxm) * 0.55, cym + (y - cym) * 0.55) for x, y in (base_l, tip, base_r)]
    p.d.polygon([(q(x), Pen.y(y)) for x, y in pts], fill=inner)


def _bezier(a, b, c, n=10):
    out = []
    for i in range(n + 1):
        u = i / n
        out.append(((1 - u) ** 2 * a[0] + 2 * (1 - u) * u * b[0] + u * u * c[0],
                    (1 - u) ** 2 * a[1] + 2 * (1 - u) * u * b[1] + u * u * c[1]))
    return out


def _tail(p, pts, body, stripe, w=2.2):
    px_ = [(q(x), Pen.y(y)) for x, y in pts]
    p.d.line(px_, fill=OUTLINE, width=int((w + 1.4) * K), joint="curve")
    for x, y in (pts[0], pts[-1]):
        r = (w + 1.4) / 2
        p.ell(x - r, y - r, x + r, y + r, fill=OUTLINE)
    p.d.line(px_, fill=body, width=int(w * K), joint="curve")
    r = w / 2
    x, y = pts[-1]
    p.ell(x - r, y - r, x + r, y + r, fill=body)
    # stripes along the tail
    for i in range(2, len(pts) - 1, 3):
        x, y = pts[i]
        p.ell(x - r, y - r * 0.6, x + r, y + r * 0.6, fill=stripe)


def _cat_eyes(p, ex_l, ex_r, ey, eyes, eye_open, look, ew=3.5, eh=4.5):
    """Big round sparkly eyes."""
    lx, ly = look
    if eyes == "open":
        h = max(0.5, eh * eye_open)
        for ex in (ex_l, ex_r):
            top = ey + (eh - h) / 2 + ly
            if h <= 1.2:
                p.line(ex + lx, ey + eh / 2 + ly, ex + ew + lx, ey + eh / 2 + ly, CAT_EYE, 0.75)
            else:
                p.ell(ex + lx, top, ex + ew + lx, top + h, fill=CAT_EYE)
                if h >= 3:
                    p.chord(ex + lx, top, ex + ew + lx, top + h, 20, 160, fill=CAT_IRIS)
                    p.rect(ex + 0.5 + lx, top + 0.5, ex + 2 + lx, top + 2, WHITE)       # big sparkle
                    p.dot(ex + ew - 1.2 + lx, top + h - 1.5, WHITE, 0.5)               # small sparkle
    elif eyes == "wide":
        for ex in (ex_l, ex_r):
            p.ell(ex - 0.5, ey - 0.5, ex + ew + 0.5, ey + eh + 0.5, fill=CAT_EYE)
            p.ell(ex, ey, ex + ew, ey + eh, fill=WHITE)
            p.dot(ex + ew / 2 - 0.5 + lx * 0.5, ey + eh / 2 - 0.5 + ly * 0.5, CAT_EYE)
    elif eyes == "x":
        for ex in (ex_l, ex_r):
            p.line(ex, ey + 0.5, ex + ew, ey + eh - 0.5, CAT_EYE, 0.6)
            p.line(ex + ew, ey + 0.5, ex, ey + eh - 0.5, CAT_EYE, 0.6)
    elif eyes == "happy":
        for ex in (ex_l, ex_r):
            m = ex + ew / 2
            p.line(ex, ey + 3, m, ey + 1.3, CAT_EYE, 0.9)
            p.line(m, ey + 1.3, ex + ew, ey + 3, CAT_EYE, 0.9)


def draw_cat(img, *, dx=0.0, dy=0.0, squash=0.0, eyes="open", eye_open=1.0,
             look=(0.0, 0.0), feet=(0.0, 0.0), arm_r=None, arm_l=None,
             antenna=0.0, blush=0.0, mouth="smile", mouth_open=0.0, shadow=1.0,
             brows=None, pal=None, antenna_style=None, inflate=0.0):
    """Front-facing sitting cat: separate head + body, ears, front legs with paws,
    haunches, tail. Same parameters as the robot so every animation works.
    `antenna` drives ear twitch / droop and tail sway."""
    C = _cat_pal(pal)
    BODY, BODY_DARK, BELLY, HILITE, INNER = C["BODY"], C["BODY_DARK"], C["BELLY"], C["HILITE"], C["ANT"]
    STR = C.get("STRIPE", STRIPE)
    NS = C.get("NOSE", NOSE)
    p = Pen(img)

    lift = max(0.0, -dy)
    sh = fx_layer()
    sw = 9 - lift * 0.6
    Pen(sh).ell(16 - sw, 27.8, 16 + sw, 30.3, fill=(0, 0, 0, int(70 * shadow * max(0.3, 1 - lift / 8))))
    img.alpha_composite(sh)

    cx = 16 + dx
    bb = 28 + dy                                   # body bottom (sits on ground)
    bw = 5.6 + squash * 0.8 + inflate              # body half-width (small body)
    bt = 17.0 + squash * 1.1 - inflate * 0.6 + dy  # body top
    hw = 9.4 + squash * 0.5 + inflate * 0.4        # head half-width (big head)
    hh = 12.8 - squash * 0.5
    ht = 4.2 + squash * 1.8 + dy - inflate * 0.4   # head top
    hb = ht + hh
    cy = bt + 4

    # tail (behind), curls up on the right
    sway = antenna
    t0 = (cx + bw - 1.5, bb - 2)
    t1 = (cx + bw + 6.5, bb - 0.5 + sway * 0.2)
    t2 = (cx + bw + 4.5 + sway * 0.9, bb - 11 + abs(sway) * 0.5)
    _tail(p, _bezier(t0, t1, t2), BODY, STR, 2.8)

    # body + haunches
    p.ell(cx - bw, bt, cx + bw, bb + 0.5, fill=BODY, outline=OUTLINE)
    for side in (-1, 1):
        hx = cx + side * (bw - 1.5)
        p.ell(hx - 3.5, bb - 7, hx + 3.5, bb + 0.5, fill=BODY, outline=OUTLINE)
    p.ell(cx - bw + 1, bt + 1, cx + bw - 1, bb - 0.5, fill=BODY)      # hide inner outlines
    for side in (-1, 1):                                                # haunch shading + stripes
        hx = cx + side * (bw - 1.5)
        p.chord(hx - 3, bb - 6.5, hx + 3, bb, 20, 160, fill=BODY_DARK)
        p.line(hx - 1.5 * side, bb - 5.5, hx + 1 * side, bb - 5, STR, 0.75)
        p.line(hx - 1.5 * side, bb - 3.8, hx + 1.2 * side, bb - 3.3, STR, 0.75)
    p.ell(cx - 3.5, bt + 1, cx + 3.5, bb - 1, fill=BELLY)              # chest

    # front legs (or raised paws)
    def leg(side, ang, lift_):
        if ang == "hide":
            return
        sx = cx + side * 2.6
        if ang is None:
            x0 = sx - 1.4
            y1 = bb - 0.3 - lift_
            p.rect(x0 - 0.5, cy + 1, x0 + 3.3, y1, OUTLINE)
            p.rect(x0, cy + 1, x0 + 2.8, y1 - 0.5, BODY)
            p.rect(x0 + (0.0 if side < 0 else 0.8), cy + 1, x0 + (2.0 if side < 0 else 2.8), y1 - 0.5, BELLY)
            p.ell(x0 - 0.7, y1 - 2.2, x0 + 3.5, y1 + 0.4, fill=PAW, outline=OUTLINE)
            p.dot(x0 + 0.6, y1 - 0.9, (255, 190, 200, 255), 0.5)
            p.dot(x0 + 2.2, y1 - 0.9, (255, 190, 200, 255), 0.5)
            return
        r = math.radians(ang)
        sx = cx + side * (bw - 1.0)
        ex = sx + side * (math.cos(r) * 5.5 + 1.5)
        ey_ = cy + 1 - math.sin(r) * 6
        p.line(sx, cy + 2, ex, ey_, OUTLINE, 3.2)
        p.line(sx, cy + 2, ex, ey_, BODY, 2.0)
        p.ell(ex - 1.8, ey_ - 1.8, ex + 1.8, ey_ + 1.8, fill=PAW, outline=OUTLINE)

    # standing legs now; raised paws are drawn after the head so they stay visible
    for side, ang, lf in ((-1, arm_l, feet[0]), (1, arm_r, feet[1])):
        if ang is None:
            leg(side, ang, lf)

    # ears (twitch with antenna; droop when antenna is strongly negative)
    droop = max(0.0, min(1.0, (-antenna - 2) / 2.5))
    tw = antenna * 0.35 if droop == 0 else 0
    for side in (-1, 1):
        outer = (cx + side * (hw - 0.6), ht + 5.5)
        inner = (cx + side * 2.6, ht + 1.0)
        tip = (cx + side * (hw - 2.0 + 2.5 * droop) + tw, ht - 3.0 + 4.5 * droop)
        if side < 0:
            _ear(p, outer, inner, tip, BODY, INNER)
        else:
            _ear(p, inner, outer, tip, BODY, INNER)

    # head with cheek fluff
    p.ell(cx - hw, ht, cx + hw, hb, fill=BODY, outline=OUTLINE)
    for side in (-1, 1):
        fx_ = cx + side * (hw - 0.5)
        p.ell(fx_ - 1.8, hb - 5, fx_ + 1.8, hb - 1.2, fill=BODY, outline=OUTLINE)
    p.ell(cx - hw + 1, ht + 1, cx + hw - 1, hb - 1, fill=BODY)
    p.rect(cx - hw + 1.5, ht + 2, cx - hw + 3, ht + 3.5, HILITE)
    for sx_, top, bot in ((cx - 2.2, 1.0, 2.6), (cx - 0.5, 0.7, 3.0), (cx + 1.2, 1.0, 2.6)):
        p.rect(sx_, ht + top, sx_ + 1, ht + bot, STR)                      # forehead stripes
    for side in (-1, 1):                                                   # side stripes
        p.line(cx + side * (hw - 0.8), ht + 4.5, cx + side * (hw - 2.5), ht + 5, STR, 0.75)

    # face
    ey = ht + 4.8
    ex_l, ex_r = cx - 6.2, cx + 2.7
    p.ell(cx - 2.6, ey + 4.0, cx + 2.6, ey + 7.2, fill=MUZZLE)
    _cat_eyes(p, ex_l, ex_r, ey, eyes, eye_open, look)
    blush = max(blush, 0.45)
    if brows == "sad":
        p.line(ex_l - 0.5, ey - 0.8, ex_l + 3, ey - 2.2, EYE, 0.75)
        p.line(ex_r, ey - 2.2, ex_r + 3.5, ey - 0.8, EYE, 0.75)
    if blush > 0:
        bl = fx_layer(); bp = Pen(bl)
        c = with_alpha(CHEEK[:3], blush)
        bp.ell(ex_l - 1.0, ey + 5.0, ex_l + 2.5, ey + 6.6, fill=c)
        bp.ell(ex_r + 1.0, ey + 5.0, ex_r + 4.5, ey + 6.6, fill=c)
        img.alpha_composite(bl)
    nx = cx + look[0] * 0.3
    p.d.polygon([(q(nx - 0.9), Pen.y(ey + 4.4)), (q(nx + 0.9), Pen.y(ey + 4.4)), (q(nx), Pen.y(ey + 5.4))], fill=NS)
    my = ey + 5.6
    if mouth == "smile":          # cat "w" mouth
        p.line(nx, my - 0.2, nx - 1.0, my + 0.6, EYE, 0.5)
        p.line(nx, my - 0.2, nx + 1.0, my + 0.6, EYE, 0.5)
    elif mouth == "open":
        h = 0.8 + 1.8 * mouth_open
        p.ell(nx - 1.3, my, nx + 1.3, my + h + 0.5, fill=EYE)
        if h > 1.6:
            p.ell(nx - 0.8, my + h - 0.8, nx + 0.8, my + h + 0.3, fill=CHEEK)
    elif mouth == "flat":
        p.line(nx - 1.2, my + 0.5, nx + 1.2, my + 0.5, EYE, 0.5)
    elif mouth == "frown":
        p.line(nx - 1.3, my + 1, nx, my + 0.3, EYE, 0.5)
        p.line(nx, my + 0.3, nx + 1.3, my + 1, EYE, 0.5)
    elif mouth == "o":
        r = 0.5 + mouth_open
        p.ell(nx - r, my, nx + r, my + 2 * r, fill=EYE)
    for dyw, spread in ((0, -0.5), (1.2, 0.4)):                          # short soft whiskers
        p.line(cx - hw + 0.5, ey + 5.2 + dyw, cx - hw - 1.8, ey + 4.9 + dyw + spread, WHISK, 0.5)
        p.line(cx + hw - 0.5, ey + 5.2 + dyw, cx + hw + 1.8, ey + 4.9 + dyw + spread, WHISK, 0.5)

    for side, ang, lf in ((-1, arm_l, feet[0]), (1, arm_r, feet[1])):
        if ang is not None and ang != "hide":
            leg(side, ang, lf)

    p.geo = dict(cx=cx, ey=ey, ex_l=ex_l, ex_r=ex_r, bx0=cx - hw, bx1=cx + hw,
                 by0=ht, by1=bb, cy=cy, ew=3.5)
    return p


def cat_walk(t, pal=None, look_back=False):
    """Side-view walking cat facing right: four legs, tail up, head 3/4 to viewer."""
    C = _cat_pal(pal)
    BODY, BODY_DARK, BELLY, INNER = C["BODY"], C["BODY_DARK"], C["BELLY"], C["ANT"]
    STR = C.get("STRIPE", STRIPE)
    NS = C.get("NOSE", NOSE)
    f = blank(); p = Pen(f)
    ph = TAU * t
    bob = -abs(math.sin(ph)) * 0.6
    sh = fx_layer(); Pen(sh).ell(4, 27.8, 28, 30.3, fill=(0, 0, 0, 70)); f.alpha_composite(sh)

    def legs(far):
        # (hip_x, phase offset)
        for hip_x, off in ((9.5, 0.0), (19.5, 0.5)):
            s = math.sin(ph + TAU * (off + (0.5 if far else 0)))
            c = math.cos(ph + TAU * (off + (0.5 if far else 0)))
            fx_ = hip_x + s * 2.2 + (0.6 if far else 0)
            fy = 27.6 - max(0.0, c) * 1.6
            hy = 20.5 + bob
            col = BODY_DARK if far else BODY
            p.line(hip_x + (0.6 if far else 0), hy, fx_, fy - 0.8, OUTLINE, 3.6)
            p.line(hip_x + (0.6 if far else 0), hy, fx_, fy - 0.8, col, 2.4)
            p.ell(fx_ - 1.5, fy - 1.6, fx_ + 1.8, fy + 0.3, fill=PAW if not far else BELLY, outline=OUTLINE)

    legs(True)
    # tail: up and swaying from the back
    sway = wave(t, -0.15) * 1.6
    _tail(p, _bezier((8, 18 + bob), (1.5, 16.5 + bob), (3 + sway, 7 + bob)), BODY, STR, 2.6)
    # body
    p.ell(6, 15 + bob, 22.5, 24 + bob, fill=BODY, outline=OUTLINE)
    p.chord(7, 16 + bob, 21.5, 23 + bob, 20, 160, fill=BELLY)
    for sx_ in (10, 13):
        p.line(sx_, 15.8 + bob, sx_ + 0.8, 17.6 + bob, STR, 0.9)
    legs(False)
    # head (3/4 view, facing right)
    hx0, hy0 = 14.5, 3.2 + bob
    hx1, hy1 = 30.5, 17 + bob
    for outer, inner, tip in (((hx0 + 0.6, hy0 + 5), (hx0 + 5.5, hy0 + 1), (hx0 + 1.8, hy0 - 2.8 + wave(t * 2) * 0.3)),
                              ((hx0 + 8.5, hy0 + 0.8), (hx1 - 0.6, hy0 + 5), (hx1 - 2.2, hy0 - 2.8))):
        _ear(p, outer, inner, tip, BODY, INNER)
    p.ell(hx0, hy0, hx1, hy1, fill=BODY, outline=OUTLINE)
    p.ell(hx1 - 3.5, hy1 - 6, hx1 + 0.8, hy1 - 1.5, fill=BODY, outline=OUTLINE)   # cheek/muzzle bump
    p.ell(hx0 + 1, hy0 + 1, hx1 - 1, hy1 - 1, fill=BODY)
    p.ell(hx1 - 3, hy1 - 5.5, hx1 + 0.3, hy1 - 2, fill=BODY)
    for sx_, top in ((hx0 + 4.5, 0.8), (hx0 + 6, 0.5), (hx0 + 7.5, 0.8)):
        p.rect(sx_, hy0 + top, sx_ + 1, hy0 + 3, STR)
    ey = hy0 + 5
    p.ell(hx1 - 6.5, ey + 4, hx1 - 0.8, ey + 7.4, fill=MUZZLE)
    blink = blink_amount(t, 0.7, 0.08)
    _cat_eyes(p, hx0 + 4, hx0 + 9.8, ey, "open", blink, (0.5, 0))
    bl = fx_layer(); bp = Pen(bl)
    bp.ell(hx0 + 3, ey + 5, hx0 + 6.5, ey + 6.6, fill=with_alpha(CHEEK[:3], 0.5))
    bp.ell(hx0 + 10, ey + 5, hx0 + 13.5, ey + 6.6, fill=with_alpha(CHEEK[:3], 0.5))
    f.alpha_composite(bl)
    nx = hx1 - 3.5
    p.d.polygon([(q(nx - 1), Pen.y(ey + 4)), (q(nx + 1), Pen.y(ey + 4)), (q(nx), Pen.y(ey + 5.2))], fill=NS)
    p.line(nx, ey + 5.2, nx - 1.2, ey + 6.2, EYE, 0.5)
    p.line(nx, ey + 5.2, nx + 1.1, ey + 6.2, EYE, 0.5)
    for dyw, spread in ((0, -0.5), (1.3, 0.5)):
        p.line(hx1 - 1, ey + 5.2 + dyw, 31.8, ey + 4.9 + dyw + spread, WHISK, 0.5)
    return f


def cat_sleep(t, pal=None):
    """Curled-up sleeping cat (loaf), tail wrapped around, breathing, Zs."""
    C = _cat_pal(pal)
    BODY, BODY_DARK, BELLY, INNER = C["BODY"], C["BODY_DARK"], C["BELLY"], C["ANT"]
    STR = C.get("STRIPE", STRIPE)
    NS = C.get("NOSE", NOSE)
    f = blank(); p = Pen(f)
    breath = (wave(t) + 1) / 2
    sh = fx_layer(); Pen(sh).ell(3, 27.8, 29, 30.3, fill=(0, 0, 0, 70)); f.alpha_composite(sh)
    # body loaf
    top = 16.5 - breath * 0.8
    p.ell(3.5, top, 27.5, 29, fill=BODY, outline=OUTLINE)
    p.chord(4.5, top + 1, 26.5, 28, 15, 165, fill=BODY_DARK)
    for sx_ in (7, 10, 13):
        p.line(sx_, top + 0.8, sx_ + 0.8, top + 3.2, STR, 0.9)
    # head resting on the front-right, tucked down
    hx0, hy0, hx1, hy1 = 12, 12.5 - breath * 0.4, 28.5, 26 - breath * 0.2
    for outer, inner, tip in (((hx0 + 0.6, hy0 + 4.5), (hx0 + 4.8, hy0 + 1), (hx0 + 0.5, hy0 - 3)),
                              ((hx1 - 4.8, hy0 + 1), (hx1 - 0.6, hy0 + 4.5), (hx1 - 0.3, hy0 - 3))):
        _ear(p, outer, inner, tip, BODY, INNER)
    p.ell(hx0, hy0, hx1, hy1, fill=BODY, outline=OUTLINE)
    p.ell(hx0 + 1, hy0 + 1, hx1 - 1, hy1 - 1, fill=BODY)
    for sx_, tp in ((hx0 + 4.5, 0.8), (hx0 + 6, 0.5), (hx0 + 7.5, 0.8)):
        p.rect(sx_, hy0 + tp, sx_ + 1, hy0 + 3, STR)
    ey = hy0 + 5.5
    cxh = (hx0 + hx1) / 2
    p.ell(cxh - 3, ey + 1.5, cxh + 3, ey + 5.5, fill=MUZZLE)
    bl = fx_layer(); bp = Pen(bl)
    bp.ell(cxh - 6.5, ey + 2, cxh - 3, ey + 3.6, fill=with_alpha(CHEEK[:3], 0.5))
    bp.ell(cxh + 3, ey + 2, cxh + 6.5, ey + 3.6, fill=with_alpha(CHEEK[:3], 0.5))
    f.alpha_composite(bl)
    for ex in (cxh - 5.5, cxh + 2.2):   # closed eyes: little arcs
        p.line(ex, ey + 0.3, ex + 1.5, ey + 1.2, EYE, 0.75)
        p.line(ex + 1.5, ey + 1.2, ex + 3, ey + 0.3, EYE, 0.75)
    p.d.polygon([(q(cxh - 1), Pen.y(ey + 2.3)), (q(cxh + 1), Pen.y(ey + 2.3)), (q(cxh), Pen.y(ey + 3.4))], fill=NS)
    # tail wrapped along the front, tip twitching
    tw = wave(t, 0.2) * 0.8
    _tail(p, _bezier((5, 25.5), (8, 30.5), (16 + tw, 28)), BODY, STR, 2.0)
    # front paws peeking under the chin
    for px_ in (cxh - 4, cxh + 1):
        p.ell(px_, hy1 - 1.5, px_ + 3.2, hy1 + 1, fill=PAW, outline=OUTLINE)
    # Zs
    lay = fx_layer(); lp = Pen(lay)
    for k in range(3):
        u = (t + k / 3) % 1.0
        a = math.sin(math.pi * u)
        x = 21 + u * 7 + math.sin(u * TAU) * 0.8
        y = 10 - u * 10
        sz = 1.5 + u * 1.5
        c = with_alpha(ZZZ, a)
        lp.line(x, y, x + sz, y, c); lp.line(x + sz, y, x, y + sz, c); lp.line(x, y + sz, x + sz, y + sz, c)
    f.alpha_composite(lay)
    return f



# ---------------------------------------------------------------- scratch the screen
# Three swipes (left paw, right paw, left paw), each leaves 3 parallel claw lines.
# (start, end) of the middle claw line, in grid units; claws are offset sideways.
SCRATCH_SWIPES = [((9.5, 11.0), (6.5, 23.5)), ((21.5, 10.0), (24.5, 22.5)), ((13.0, 14.5), (11.0, 26.0))]
SCRATCH_WINDOWS = [(0.16, 0.34), (0.38, 0.56), (0.60, 0.78)]   # when each swipe happens


def draw_scratch_marks(p, progress):
    """progress[i] in 0..1 = how much of swipe i has been drawn."""
    for (a, b), pr in zip(SCRATCH_SWIPES, progress):
        if pr <= 0:
            continue
        dx, dy = b[0] - a[0], b[1] - a[1]
        ln = math.hypot(dx, dy)
        nx, ny = -dy / ln, dx / ln                           # sideways unit vector
        for k in (-1, 0, 1):
            off = k * 1.7
            sx, sy = a[0] + nx * off, a[1] + ny * off + abs(k) * 0.8
            ex, ey = sx + dx * pr * (0.9 if k else 1.0), sy + dy * pr * (0.9 if k else 1.0)
            p.line(sx + 0.3, sy + 0.3, ex + 0.3, ey + 0.3, (40, 40, 55, 150), 0.75)   # groove shadow
            p.line(sx, sy, ex, ey, (250, 250, 255, 235), 0.5)                       # bright scratch
            # thicker in the middle -> tapered claw stroke
            m0, m1 = 0.25, min(pr, 0.75) / max(pr, 1e-6)
            if pr > 0.3:
                p.line(sx + (ex - sx) * m0, sy + (ey - sy) * m0,
                       sx + (ex - sx) * m1, sy + (ey - sy) * m1, (250, 250, 255, 245), 1.0)
            if pr >= 1:                                                              # little chips
                p.dot(sx - 0.5, sy - 0.5, (250, 250, 255, 200), 0.5)


def scratch_marks_image():
    img = Image.new("RGBA", (S, SH), (0, 0, 0, 0))
    draw_scratch_marks(Pen(img), [1, 1, 1])
    return img


def a_scratch(t):
    """Bored -> stands up and claws at the screen glass; claw marks appear over it."""
    f = blank()
    # stand up / settle back
    up = ease(t / 0.14) if t < 0.14 else (1 - ease((t - 0.84) / 0.16) if t > 0.84 else 1)
    progress = []
    active = None
    for i, (w0, w1) in enumerate(SCRATCH_WINDOWS):
        if t <= w0:
            progress.append(0.0)
        elif t >= w1:
            progress.append(1.0)
        else:
            u = (t - w0) / (w1 - w0)
            progress.append(ease(u))
            active = (i, ease(u))
    done = t > 0.82
    p = draw_pet(f, dy=-1.6 * up, squash=-1.0 * up, eyes="happy" if done else "open",
                 look=(0, 0), eye_open=1.0, mouth="smile" if done else "open",
                 mouth_open=0.4, arm_r="hide", arm_l="hide",
                 antenna=(wave(t * 4) * 1.2) if active else 0.0, blush=0.6 if done else 0.0,
                 feet=(0.0, 0.0))
    g = p.geo
    cat_mode = (CHAR == "cat")
    limb = CAT["BODY"] if cat_mode else BODY
    # paws: active one follows the swipe tip; the other rests up on the glass
    rest = {0: (g["cx"] - 5, g["cy"] - 3), 1: (g["cx"] + 4, g["cy"] - 3)}
    paws = dict(rest)
    for i, (a, b) in enumerate(SCRATCH_SWIPES):
        side = 0 if i in (0, 2) else 1
        if active and active[0] == i:
            pr = active[1]
            paws[side] = (a[0] + (b[0] - a[0]) * pr - 1.2, a[1] + (b[1] - a[1]) * pr - 1.2)
    if up > 0.05:
        for side, (px_, py_) in paws.items():
            sx = g["cx"] + (-3 if side == 0 else 3)
            sy = g["cy"] + 2
            # blend from resting-down to raised
            px_ = sx + (px_ - sx) * up
            py_ = sy + (py_ - sy) * up
            p.line(sx, sy, px_ + 1.2, py_ + 1.2, OUTLINE, 3.2)
            p.line(sx, sy, px_ + 1.2, py_ + 1.2, limb, 2.0)
            hand(p, px_, py_)
            if cat_mode and up > 0.9:                         # claws out
                for cxk in (0.2, 1.2, 2.2):
                    p.dot(px_ + cxk, py_ + 2.4, (255, 255, 255, 255), 0.5)
    # marks are ON the glass, so they're drawn over the pet
    lay = fx_layer()
    draw_scratch_marks(Pen(lay), progress)
    f.alpha_composite(lay)
    # little "scritch" sparks at the active claw tip
    if active:
        i, pr = active
        a, b = SCRATCH_SWIPES[i]
        x, y = a[0] + (b[0] - a[0]) * pr, a[1] + (b[1] - a[1]) * pr
        sl = fx_layer(); sp = Pen(sl)
        sparkle(sp, x + 1.5, y, 1.2, with_alpha((255, 255, 255), 0.9))
        f.alpha_composite(sl)
    return f


ANIMS = {
    # name: (seconds per loop, loop?, fn)
    "idle": (2.4, True, a_idle),
    "walk": (0.9, True, a_walk),          # faces right; mirror in code for left
    "waiting": (1.2, True, a_waiting),    # Notification hook: permission_prompt / idle_prompt
    "thinking": (1.6, True, a_thinking),  # UserPromptSubmit -> Claude working
    "celebrate": (1.0, True, a_celebrate),  # Stop hook -> turn finished
    "tired": (2.6, True, a_tired),        # 5-hour usage high
    "sleep": (3.0, True, a_sleep),        # limit reached / user away
    "eat": (2.0, False, a_eat),
    "fall": (0.5, True, a_fall),
    "drag": (1.0, True, a_drag),
    "typing": (1.2, True, a_typing),      # user is typing -> Byte mimics with glasses on
    "sad": (2.0, True, a_sad),            # neglected / low happiness -> rain cloud
    # Claude-related
    "context_full": (2.0, True, a_context_full),  # context_window.used_percentage high
    "reading": (2.4, True, a_reading),    # Claude reading files (Read/Grep/Glob) + idle activity
    # your activity
    "coffee": (2.4, True, a_coffee),      # long work stretch -> break nudge; idle activity
    "music": (1.0, True, a_music),        # audio playing
    "watching": (2.0, True, a_watching),  # full-screen video
    "curious": (1.6, True, a_curious),    # cursor lingering near Byte
    "startled": (0.8, False, a_startled), # cursor rushes past / click near Byte
    "bored": (4.0, True, a_bored),        # nothing happening for a while
    "scratch": (2.6, False, a_scratch),   # bored a long time -> scratches the screen (spawns marks overlay)
    # rare surprises
    "dance": (1.6, True, a_dance),
    "ghost": (2.0, True, a_ghost),        # optional "pet can die" mode
    "greet": (1.2, True, a_greet),        # Byte greeting the visiting friend
    "friend_walk": (0.9, True, a_friend_walk),   # visiting friend "Pixie" (faces right; mirror)
    "friend_wave": (1.2, True, a_friend_wave),
}


def build(fps):
    d = OUT / f"{fps}fps"
    d.mkdir(parents=True, exist_ok=True)
    meta = {"character": "miso" if CHAR == "cat" else "byte",
            "fps": fps, "frame_width": S, "frame_height": SH,
            "ground_y": (28 + TOP) * K, "anchor": "feet rest at ground_y; center x = 32",
            "note": "Each animation is a horizontal strip <name>.png. walk faces right; mirror for left.",
            "animations": {}}
    frames_by = {}
    for name, (secs, loop, fn) in ANIMS.items():
        n = max(2, round(secs * fps))
        frames = [fn(i / n) for i in range(n)]
        strip = Image.new("RGBA", (n * S, SH), (0, 0, 0, 0))
        for i, fr in enumerate(frames):
            strip.paste(fr, (i * S, 0))
        strip.save(d / f"{name}.png")
        meta["animations"][name] = {"image": f"{name}.png", "frames": n,
                                    "duration_ms": round(secs * 1000), "loop": loop}
        frames_by[name] = frames
    # scratch marks left on the screen after the "scratch" animation
    scratch_marks_image().save(d / "scratch_marks.png")
    meta["overlays"] = {"scratch_marks": {
        "image": "scratch_marks.png", "width": S, "height": SH,
        "spawn_after": "scratch",
        "placement": "same top-left as the pet frame on the last frame of 'scratch'",
        "note": "identical to the marks on the last frame of 'scratch', so the hand-off is seamless"}}
    # directional look pose: 9 fixed frames, app picks one by cursor direction
    look = [look_frame(dname) for dname in LOOK_DIRS]
    strip = Image.new("RGBA", (len(look) * S, SH), (0, 0, 0, 0))
    for i, fr in enumerate(look):
        strip.paste(fr, (i * S, 0))
    strip.save(d / "look.png")
    meta["animations"]["look"] = {"image": "look.png", "frames": len(look), "directional": True,
                                  "order": LOOK_DIRS, "loop": False,
                                  "note": "not time-based: pick frame by direction to cursor"}
    (d / "sheet.json").write_text(json.dumps(meta, indent=2))
    return frames_by


def preview(frames_by, fps, seconds, path, scale=2):
    names = list(frames_by)
    cols = 6
    rows = math.ceil(len(names) / cols)
    cell = S * scale
    cellh = SH * scale
    lab = 18
    W, H = cols * cell, rows * (cellh + lab)
    W += W % 2; H += H % 2
    imgs = []
    for i in range(int(seconds * fps)):
        cv = Image.new("RGBA", (W, H), (246, 244, 238, 255))
        cd = ImageDraw.Draw(cv)
        for idx, name in enumerate(names):
            fr = frames_by[name]
            big = fr[i % len(fr)].resize((cell, cellh), Image.NEAREST)
            gx, gy = (idx % cols) * cell, (idx // cols) * (cellh + lab)
            cv.alpha_composite(big, (gx, gy))
            cd.text((gx + 8, gy + cellh + 2), f"{name} ({len(fr)}f)", fill=(60, 60, 70, 255))
        imgs.append(cv.convert("RGB"))
    return imgs


if __name__ == "__main__":
    args = sys.argv[1:]
    if "--cat" in args:
        args.remove("--cat")
        CHAR = "cat"
        OUT = Path(__file__).parent / "out_cat"
    fps_list = [int(a) for a in args] or [30, 60]
    results = {fps: build(fps) for fps in fps_list}
    for fps, fb in results.items():
        print(fps, "fps:", {k: len(v) for k, v in fb.items()})

    if 60 in results and shutil.which("ffmpeg"):
        tmp = OUT / "_tmp"; tmp.mkdir(exist_ok=True)
        for i, im in enumerate(preview(results[60], 60, 6, None)):
            im.save(tmp / f"{i:05d}.png")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", "60", "-i",
                        str(tmp / "%05d.png"), "-c:v", "libx264", "-preset", "veryfast",
                        "-crf", "14", "-pix_fmt", "yuv420p", str(OUT / f"{'miso' if CHAR == 'cat' else 'byte'}_preview_60fps.mp4")],
                       check=True)
        shutil.rmtree(tmp)
    if 30 in results:
        ims = preview(results[30], 30, 6, None)
        pal = [im.convert("P", palette=Image.ADAPTIVE, colors=96) for im in ims]
        pal[0].save(OUT / f"{'miso' if CHAR == 'cat' else 'byte'}_preview_30fps.gif", save_all=True, append_images=pal[1:],
                    duration=33, loop=0)
    print("done")
