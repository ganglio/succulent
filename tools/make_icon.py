"""Draws apps/succulent/icon.png (24x24): an echeveria in a pot, in the
four shades of the Badger's e-ink screen. Needs Pillow.

    python tools/make_icon.py          # writes the icon, and out/icon_big.png to look at
"""
import math
import os

from PIL import Image, ImageDraw

HERE = os.path.dirname(__file__)
BLACK, DARK, LIGHT, WHITE = ((v, v, v, 255) for v in (0, 85, 170, 255))

img = Image.new("RGBA", (24, 24), (0, 0, 0, 0))
d = ImageDraw.Draw(img)


def petal(base, angle, length, width, fill, outline=None):
    """A plump rounded petal from `base`, pointing `angle` degrees clockwise from
    straight up, with a slightly pointed tip."""
    bx, by = base
    a = math.radians(angle)
    dx, dy = math.sin(a), -math.cos(a)           # along the petal (y points down)
    nx, ny = -dy, dx                              # across it
    pts = []
    steps = 14
    for i in range(steps * 2):
        t = i * math.pi / steps                   # around the ellipse
        along = (1 - math.cos(t)) / 2             # 0 at the base .. 1 at the tip
        half = math.sin(t) * width / 2
        if t > math.pi:                           # the other side
            half = math.sin(t) * width / 2
        # pinch the tip a little so it isn't a plain oval
        pinch = 1.0 - 0.25 * max(0.0, along - 0.6) / 0.4
        px = bx + dx * length * along + nx * half * pinch
        py = by + dy * length * along + ny * half * pinch
        pts.append((px, py))
    d.polygon(pts, fill=fill, outline=outline)


BASE = (12, 18)
# A wide, flat rosette, outermost layer first so the inner petals overlap it.
# Only some petals are outlined: more black than that turns to mush at 24 pixels.
petal(BASE, -80, 11, 6, LIGHT, BLACK)
petal(BASE, 80, 11, 6, LIGHT, BLACK)
petal(BASE, -52, 14, 7, DARK, BLACK)
petal(BASE, 52, 14, 7, DARK, BLACK)
petal(BASE, -26, 14.5, 7, LIGHT, BLACK)
petal(BASE, 26, 14.5, 7, LIGHT, BLACK)
petal(BASE, 0, 13.5, 6, WHITE, BLACK)

# the pot: a rim over the petal bases and a tapering body lit from the left
d.polygon([(7, 20), (17, 20), (15, 23), (9, 23)], fill=LIGHT, outline=BLACK)
d.polygon([(13, 21), (16, 21), (15, 22), (13, 22)], fill=DARK)
d.rectangle([6, 18, 18, 20], fill=WHITE, outline=BLACK)
d.line([(7, 19), (17, 19)], fill=LIGHT)

img.save(os.path.join(HERE, "..", "apps", "succulent", "icon.png"))
os.makedirs(os.path.join(HERE, "..", "out"), exist_ok=True)
big = Image.new("RGBA", (24, 24), (255, 255, 255, 255))
big.alpha_composite(img)
big.resize((24 * 16, 24 * 16), Image.NEAREST).save(os.path.join(HERE, "..", "out", "icon_big.png"))
