"""Draws apps/succulent/icon.png (24x24): a tiny rosette in a pot. Needs Pillow."""
import math
import os

from PIL import Image, ImageDraw

img = Image.new("RGBA", (24, 24), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
BLACK, GREY = (0, 0, 0, 255), (150, 150, 150, 255)
d.polygon([(5, 17), (19, 17), (17, 23), (7, 23)], fill=BLACK)
for i, a in enumerate((-70, -35, 0, 35, 70)):
    r = math.radians(a)
    tip = (12 + math.sin(r) * 9, 16 - math.cos(r) * 11)
    base = (12, 17)
    mid = ((tip[0] + base[0]) / 2, (tip[1] + base[1]) / 2)
    nx, ny = math.cos(r) * 2.6, math.sin(r) * 2.6
    d.polygon([base, (mid[0] - nx, mid[1] + ny), tip, (mid[0] + nx, mid[1] - ny)],
              fill=GREY if i % 2 else BLACK, outline=BLACK)
img.save(os.path.join(os.path.dirname(__file__), "..", "apps", "succulent", "icon.png"))
