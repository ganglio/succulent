"""Render succulents and UI screens to PNG on the desktop (needs Pillow).

    python tools/preview.py gallery [N]        N random seeds at full size
    python tools/preview.py growth [SEED_NO]   one seed at several ages
    python tools/preview.py life [SEED_NO]     one simulated life, one frame a day
    python tools/preview.py frames [SEED_NO]   one life every 15 min: PNG per frame, GIF, contact sheets
    python tools/preview.py variety            adult plants: random seeds, then one-gene sweeps
    python tools/preview.py forms [TAG]        the five growth forms, six plants each (TAG names the PNG)
    python tools/preview.py formgrowth [TAG]   one plant per form: sprout, adult, fading
    python tools/preview.py infopages          every page of the info screen
    python tools/preview.py succudex           the Succudex: its list pages and the "replace plant?" question
    python tools/preview.py care               the plant page, the care screen, and the plant page while fertilised
    python tools/preview.py early [TAG]        the first days of three plants (TAG names the PNG)
    python tools/preview.py lowflowers [TAG]   low, flowering plants (TAG names the PNG)
    python tools/preview.py screens            every UI screen

SEED_NO makes the random seed reproducible. PNGs go to ./out/.
The preview uses Pillow's built-in font, so text widths differ slightly from
the badge's pixel font; shapes are drawn from the exact same ops.
"""

import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "apps", "succulent"))

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

import plant  # noqa: E402
import scene  # noqa: E402
import seed as seedlib  # noqa: E402
import sim  # noqa: E402
import succudex  # noqa: E402

W, H = plant.W, plant.H
SHADE = (0, 85, 170, 255)
OUT = os.path.join(os.path.dirname(__file__), "..", "out")


def render(ops, zoom=1):
    img = Image.new("L", (W, H), 255)
    d = ImageDraw.Draw(img)
    fonts = {}
    for op in ops:
        k = op[0]
        if k == "poly":
            _, pts, fill, outline = op
            d.polygon(pts, fill=None if fill is None else SHADE[fill],
                      outline=None if outline is None else SHADE[outline])
        elif k == "line":
            _, x1, y1, x2, y2, w, sh = op
            d.line([(x1, y1), (x2, y2)], fill=SHADE[sh], width=max(1, round(w)))
        elif k == "text":
            _, s, x, y, size, sh, align, valign = op
            f = fonts.setdefault(size, ImageFont.load_default(size=7 + 5 * size))
            anchor = {"l": "l", "c": "m", "r": "r"}[align] + ("m" if valign == "m" else "a")
            d.text((x, y), s, fill=SHADE[sh], font=f, anchor=anchor)
    return img.resize((W * zoom, H * zoom), Image.NEAREST) if zoom != 1 else img


def sheet(frames, cols, zoom=2, gap=4):
    rows = (len(frames) + cols - 1) // cols
    cw, ch = W * zoom, H * zoom
    out = Image.new("L", (cols * (cw + gap) + gap, rows * (ch + gap) + gap), 120)
    for i, f in enumerate(frames):
        out.paste(f, (gap + (i % cols) * (cw + gap), gap + (i // cols) * (ch + gap)))
    return out


def save(img, name):
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, name)
    img.save(path)
    print(path)


def full(sd, size=1.0, droop=0.0, bloom=1.0, fade=0.0):
    return plant.build(sd, size, droop, bloom, fade) + scene._soil()


def cmd_gallery(n=12, rng_seed=None):
    rnd = random.Random(rng_seed)
    seeds = [seedlib.random_seed(rnd.random) for _ in range(n)]
    save(sheet([render(full(s), 2) for s in seeds], 3), "gallery.png")


def cmd_growth(rng_seed=None):
    rnd = random.Random(rng_seed)
    sd = seedlib.random_seed(rnd.random)
    print("seed", sd)
    # (size, droop, bloom, fade)
    steps = [(0.05, 0, 0, 0), (0.2, 0, 0, 0), (0.4, 0, 0, 0), (0.7, 0, 0, 0), (1.0, 0, 0.3, 0),
             (1.0, 0, 1.0, 0), (1.0, 0.8, 0.0, 0), (1.0, 0, 0, 0.25), (1.0, 0, 0, 0.5),
             (1.0, 0, 0, 0.75), (1.0, 0, 0, 0.9), (1.0, 0, 0, 1.0)]
    save(sheet([render(full(sd, *st), 2) for st in steps], 3), "growth.png")


def cmd_life(rng_seed=None):
    rnd = random.Random(rng_seed)
    sd = seedlib.random_seed(rnd.random)
    st = sim.plant(sim.new_state(), sd, 0)
    now, frames = 0, [render(scene.seed_planted(sd, (14, 32)), 1)]
    day = 0
    while st["phase"] == sim.PHASE_GROWING and day < 12:
        # a reasonable keeper: waters when the tank drops under 35%
        for _ in range(24):
            now += 3600
            sim.tick(st, now)
            if st["phase"] != sim.PHASE_GROWING:
                break
            if st["water"] < 0.35:
                sim.water(st, now)
        day += 1
        frames.append(render(scene.growing(st, (14, 32)) if st["phase"] == sim.PHASE_GROWING else scene.dead(st, (14, 32)), 1))
    print("lived %.1f days of ~%.1f, cause=%s" % (st["age_h"] / 24, sim.lifespan_h(sd) / 24, st["cause"]))
    save(sheet(frames, 3, zoom=1), "life%s.png" % ("" if rng_seed is None else "_%d" % rng_seed))


def cmd_frames(rng_seed=None, step_min=15, start=(9, 0)):
    """A whole life at `step_min` intervals, with a keeper who waters under 35%."""
    import shutil
    rnd = random.Random(rng_seed)
    sd = seedlib.random_seed(rnd.random)
    tag = "seed%s" % ("" if rng_seed is None else rng_seed)
    folder = os.path.join(OUT, "frames_" + tag)
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)

    st = sim.plant(sim.new_state(), sd, 0)
    frames = [scene.seed_planted(sd, start)]
    t = 0
    while st["phase"] == sim.PHASE_GROWING:
        t += step_min * 60
        sim.tick(st, t)
        hm = ((start[0] * 60 + start[1] + t // 60) // 60 % 24, (start[1] + t // 60) % 60)
        if st["phase"] == sim.PHASE_GROWING and st["water"] < 0.35:
            sim.water(st, t)
        frames.append(scene.growing(st, hm) if st["phase"] == sim.PHASE_GROWING else scene.dead(st, hm))
    for _ in range(4):                       # linger on the death screen
        frames.append(frames[-1])
    print("lived %.1f days (%d frames) of ~%.1f, cause=%s" % (st["age_h"] / 24, len(frames), sim.lifespan_h(sd) / 24, st["cause"]))

    imgs = [render(ops, 2) for ops in frames]
    for i, im in enumerate(imgs):
        im.save(os.path.join(folder, "frame_%04d.png" % i))
    imgs[0].save(os.path.join(OUT, "life_%s.gif" % tag), save_all=True, append_images=imgs[1:], duration=70, loop=0)
    per_hour = 60 // step_min
    hourly = [render(ops, 1) for ops in frames[::per_hour]]
    page = 48
    for n in range(0, len(hourly), page):
        save(sheet(hourly[n:n + page], 6, zoom=1), "sheet_%s_%d.png" % (tag, n // page + 1))
    print(folder, "-", len(imgs), "PNG frames")


def labeled(img, text):
    """`img` with a small caption in its top-left corner."""
    img = img.convert("L")
    d = ImageDraw.Draw(img)
    f = ImageFont.load_default(size=11)
    w = d.textlength(text, font=f)
    d.rectangle([0, 0, w + 8, 15], fill=255, outline=0)
    d.text((4, 1), text, fill=0, font=f)
    return img


SWEEPS = {
    "structure": ("height", "branching", "lean", "leaves"),
    "leaves": ("leaf_len", "leaf_width", "leaf_shape", "spikes"),
    "flowers": ("flowers", "flower_size", "petals", "flower_shade", "leaf_shade"),
}


def cmd_variety(count=24, rng_seed=7):
    """Adult plants (full size, flowering): random seeds, then one gene at a time."""
    rnd = random.Random(rng_seed)
    adults = [seedlib.random_seed(rnd.random) for _ in range(count)]
    save(sheet([labeled(render(full(sd), 1), "#%d" % (i + 1)) for i, sd in enumerate(adults)], 4, zoom=1),
         "variety_random.png")

    # sweeps: everything average and a fixed layout, one gene from 0 to 255
    base = {name: 128 for name in seedlib.GENES}
    base.update(flowers=170, form="rosette", salt=123456789 & seedlib.SALT_MAX)       # form 0: a rosette
    values = (0, 64, 128, 192, 255)
    for sheet_name, genes in SWEEPS.items():
        frames = []
        for gene in genes:
            for v in values:
                sd = dict(base, **{gene: v})
                frames.append(labeled(render(full(sd), 1), "%s = %d" % (gene, v)))
        save(sheet(frames, len(values), zoom=1), "variety_sweep_%s.png" % sheet_name)


def cmd_forms(tag="", per_form=6):
    """One row per growth form; everything but the form gene is random."""
    rnd = random.Random(21)
    frames = []
    for form in range(5):
        for i in range(per_form):
            sd = seedlib.random_seed(rnd.random)
            sd["form"] = plant.FORM_NAMES[form]
            assert plant.form_of(sd) == form
            frames.append(labeled(render(full(sd), 1), "%s #%d" % (plant.FORM_NAMES[form], i + 1)))
    save(sheet(frames, per_form, zoom=1), "forms%s.png" % (("_" + tag) if tag else ""))


def cmd_formgrowth(tag=""):
    """One plant per form, from sprout to adult to dead: how each grows in and bleaches."""
    rnd = random.Random(4)
    steps = ((0.08, 0, 0), (0.25, 0, 0), (0.5, 0, 0), (0.8, 0, 0), (1.0, 0, 0), (1.0, 0.5, 0), (1.0, 1.0, 0))
    frames = []
    for form in range(5):
        sd = seedlib.random_seed(rnd.random)
        sd["form"], sd["flowers"] = plant.FORM_NAMES[form], 200
        for size, fade, _ in steps:
            frames.append(labeled(render(plant.build(sd, size, 0.0, 1.0 if fade == 0 else 0.0, fade) + scene._soil(), 1),
                                  "%s  size %.2f  fade %.1f" % (plant.FORM_NAMES[form], size, fade)))
    save(sheet(frames, len(steps), zoom=1), "formgrowth%s.png" % (("_" + tag) if tag else ""))


def cmd_early(tag="", seeds=(11, 22, 33), hours=(3, 12, 24, 36, 48, 72, 96)):
    """The first days of a few plants, as the app would draw them (a keeper waters them)."""
    frames = []
    for n in seeds:
        sd = seedlib.random_seed(random.Random(n).random)
        st = sim.plant(sim.new_state(), sd, 0)
        t = 0
        for h in hours:
            while t < h * 3600:
                t += 900
                sim.tick(st, t)
                if st["water"] < 0.35:
                    sim.water(st, t)
            v = sim.view(st)
            ops = plant.build(sd, v["size"], v["droop"], v["bloom"], v["fade"]) + scene._soil()
            frames.append(labeled(render(ops, 1), "seed %d, hour %d (size %.2f)" % (n, h, v["size"])))
    save(sheet(frames, len(hours), zoom=1), "early%s.png" % (("_" + tag) if tag else ""))


def cmd_lowflowers(tag="", count=12):
    """Random plants that are low and flower a lot: where the flowers used to go wrong."""
    rnd = random.Random(5)
    picks = []
    while len(picks) < count:
        sd = seedlib.random_seed(rnd.random)
        if sd["height"] < 70 and sd["flowers"] > 150:
            picks.append(sd)
    save(sheet([labeled(render(full(sd), 1), "#%d" % (i + 1)) for i, sd in enumerate(picks)], 4, zoom=1),
         "lowflowers%s.png" % (("_" + tag) if tag else ""))


def cmd_infopages():
    """Every page of the info screen, for a plant a few days old."""
    sd = seedlib.random_seed(random.Random(8).random)
    sd.update(form="column", branching=200, height=170, lean=190)
    st = sim.plant(sim.new_state(), sd, 0)
    t = 0
    while t < 3 * 86400:
        t += 900
        sim.tick(st, t)
        if st["water"] < 0.3:
            sim.water(st, t)
    n = scene.info_page_count(st)
    save(sheet([render(scene.info(st, page=i), 1) for i in range(n)], 3, zoom=1), "infopages.png")


def sample_dex(count=8):
    """A believable history: plants of every form that ended in different ways, one regrown, one a
    child, and the last still growing."""
    rnd = random.Random(11)
    dex = succudex.new()
    ends = [("age", 6.4), ("thirst", 2.9), ("age", 7.1), (succudex.UPROOTED, 1.2),
            ("drowned", 3.0), ("age", 5.5), ("age", 6.8)]
    for i in range(count):
        sd = seedlib.random_seed(rnd.random)
        sd["form"] = seedlib.FORMS[i % 5]
        e = succudex.record(dex, sd, 1796000000 + i * 700000, parent=(3 if i == 5 else None))
        if i < count - 1:
            cause, days = ends[i % len(ends)]
            succudex.finish(dex, sd, days * 24, cause)
    dex["entries"][2]["times"] = 3
    return dex


def cmd_succudex():
    dex = sample_dex()
    base = dict(sim.new_state(), phase=sim.PHASE_GROWING)
    frames = [render(scene.dex_screen(dex, dict(base, cursor=8)), 2),          # opens on the growing plant, newest on top
              render(scene.dex_screen(dex, dict(base, cursor=4)), 2),
              render(scene.dex_screen(dex, dict(base, cursor=1)), 2),
              render(scene.confirm_regrow(dex["entries"][2], True), 2)]
    save(sheet(frames, 2, zoom=2), "succudex.png")


def cmd_care():
    sd = seedlib.random_seed(random.Random(8).random)
    sd.update(form="rosette", flowers=170, leaves=170, height=110, leaf_len=140)
    st = sim.plant(sim.new_state(), sd, 0)
    t = 0
    while t < 4 * 86400:
        t += 900
        sim.tick(st, t)
        if st["water"] < 0.3:
            sim.water(st, t)
    st["water"] = 0.55
    frames = [render(scene.growing(st, (14, 32)), 2),
              render(scene.care(st), 2),
              render(scene.growing(st, (14, 32), 85 * 60), 2)]
    save(sheet(frames, 3, zoom=2), "care.png")


def cmd_screens():
    sd = seedlib.random_seed(random.Random(7).random)
    st = sim.plant(sim.new_state(), sd, 0)
    sim.tick(st, 4 * 24 * 3600)
    sim.water(st, 4 * 24 * 3600)
    dead = dict(st)
    dead["phase"] = sim.PHASE_DEAD
    dead["cause"] = "age"
    hm = (14, 32)
    frames = [scene.welcome(hm), scene.seed_planted(sd, hm), scene.growing(st, hm), scene.info(st, hm), scene.confirm_reset(hm), scene.dead(dead, hm)]
    save(sheet([render(o, 2) for o in frames], 2), "screens.png")


if __name__ == "__main__":
    cmd, args = (sys.argv[1] if len(sys.argv) > 1 else "gallery"), sys.argv[2:]
    n = int(args[0]) if args and args[0].isdigit() else None
    {"gallery": lambda: cmd_gallery(n or 12, 1), "growth": lambda: cmd_growth(n),
     "life": lambda: cmd_life(n), "frames": lambda: cmd_frames(n if args else 33), "variety": cmd_variety,
     "early": lambda: cmd_early(args[0] if args else ""),
     "forms": lambda: cmd_forms(args[0] if args else ""),
     "infopages": cmd_infopages,
     "succudex": cmd_succudex,
     "care": cmd_care,
     "formgrowth": lambda: cmd_formgrowth(args[0] if args else ""),
     "lowflowers": lambda: cmd_lowflowers(args[0] if args else ""),
     "screens": cmd_screens}[cmd]()
