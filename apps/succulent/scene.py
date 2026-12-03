"""Screens as lists of draw ops (see plant.py for the op format, plus text).

    ("text", string, x, y, size, shade, align)    align: "l" | "c" | "r"

Pure Python: the badge draws these ops with its own renderer and
tools/preview.py draws the very same ops to a PNG on the desktop.
"""

import math

import sim
from plant import W, H, GROUND_Y, BASE_X, build
from seed import gene

BLACK, DARK, LIGHT, WHITE = 0, 1, 2, 3


def _text(s, x, y, size=1, shade=BLACK, align="l", valign="t"):
    """valign "t": y is the top of the text. "m": y is the vertical middle."""
    return ("text", s, x, y, size, shade, align, valign)


def _soil():
    ops = [("poly", [(0, GROUND_Y), (W, GROUND_Y), (W, H), (0, H)], DARK, None),
           ("line", 0, GROUND_Y, W, GROUND_Y, 2, BLACK)]
    # fixed speckles so the soil looks like soil and never changes between frames
    s = 12345
    for _ in range(46):
        s = (s * 1103515245 + 12345) & 0x7FFFFFFF
        x = (s >> 4) % W
        s = (s * 1103515245 + 12345) & 0x7FFFFFFF
        y = GROUND_Y + 4 + (s >> 4) % (H - GROUND_Y - 6)
        ops.append(("line", x, y, x + 1 + (s & 1), y, 1, LIGHT if s & 2 else BLACK))
    return ops


def _clock(hm):
    """Small clock, top right. `hm` is local (hour, minute), or None to omit."""
    if hm is None:
        return []
    return [_text("%02d:%02d" % hm, W - 8, 6, 2, BLACK, "r")]


def _hints(a="", b="", c="", shade=WHITE):
    """Button labels, set in the soil above where the A/B/C buttons are."""
    y = (GROUND_Y + H) // 2          # middle of the soil band
    ops = []
    for label, x, align in ((a, 14, "l"), (b, W // 2, "c"), (c, W - 14, "r")):
        if label:
            ops.append(_text(label, x, y, 1, shade, align, "m"))
    return ops


def _seed_shape(seed):
    """A little teardrop, sunk into the soil; its size follows the seed's genes."""
    wid = 3.0 + gene(seed, "leaf_width") * 2.5
    ln = 4.0 + gene(seed, "leaf_len") * 3.0
    cx, cy = BASE_X, GROUND_Y + 9
    pts = []
    for i in range(10):
        a = i * 2 * math.pi / 10
        pts.append((cx + math.sin(a) * wid, cy + math.cos(a) * ln * (0.85 if math.cos(a) < 0 else 0.65)))
    return pts


def welcome(hm=None):
    return (_soil()
            + [_text("Press a button", W // 2, 62, 2, BLACK, "c"),
               _text("to plant your seed", W // 2, 86, 1, BLACK, "c")]
            + _hints("", "plant", "") + _clock(hm))


def seed_planted(seed, hm=None):
    mound = [(BASE_X - 14, GROUND_Y + 1), (BASE_X - 8, GROUND_Y - 3), (BASE_X, GROUND_Y - 5),
             (BASE_X + 8, GROUND_Y - 3), (BASE_X + 14, GROUND_Y + 1)]
    return (_soil()
            + [("poly", mound, DARK, BLACK), ("poly", _seed_shape(seed), LIGHT, BLACK),
               _text("Seed planted", W // 2, 40, 2, BLACK, "c"),
               _text("Water it with A", W // 2, 66, 1, BLACK, "c")]
            + _hints("water", "info", "reset") + _clock(hm))


def _can(x, y):
    """A little watering can, about 21 x 16 px, spout pointing right at the bar."""
    P = lambda pts: [(x + px, y + py) for px, py in pts]
    ops = [("poly", P([(3, 6), (13, 6), (14, 16), (2, 16)]), BLACK, None),         # body
           ("poly", P([(5, 8), (11, 8), (11, 10), (5, 10)]), WHITE, None)]          # a highlight
    for (x1, y1, x2, y2, w) in ((13, 14, 18, 8, 2),                                  # spout
                                (3, 8, 0, 8, 2), (0, 8, 0, 14, 2), (0, 14, 3, 14, 2)):  # handle
        ops.append(("line", x + x1, y + y1, x + x2, y + y2, w, BLACK))
    ops.append(("poly", P([(16, 4), (21, 6), (19, 10), (15, 8)]), BLACK, None))     # rose
    return ops


def _water_bar(level, x=32, y=11, w=44, h=7):
    fill = int((w - 2) * max(0.0, min(1.0, level)))
    ops = [("poly", [(x, y), (x + w, y), (x + w, y + h), (x, y + h)], WHITE, BLACK)]
    if fill > 0:
        ops.append(("poly", [(x + 1, y + 1), (x + 1 + fill, y + 1), (x + 1 + fill, y + h - 1), (x + 1, y + h - 1)], BLACK, None))
    return ops


def growing(state, hm=None):
    v = sim.view(state)
    ops = build(state["seed"], v["size"], v["droop"], v["bloom"], v["fade"]) + _soil()
    ops += _can(6, 5) + _water_bar(v["water"])
    day = int(state["age_h"] // 24) + 1
    ops.append(_text("Day %d" % day, W - 8, 36, 1, BLACK, "r"))
    if v["water"] < 0.2:
        ops.append(_text("thirsty!", W - 8, 48, 1, BLACK, "r"))
    return ops + _hints("water", "info", "reset") + _clock(hm)


def info(state, hm=None):
    """No clock on this page (`hm` is accepted and ignored): nothing here changes
    by the minute, so it doesn't need a refresh for the clock's sake."""
    v = sim.view(state)
    sd = state["seed"]
    life_d = sim.lifespan_h(sd) / 24.0
    left_d = v["life_left_h"] / 24.0
    lines = [
        "Generation %d" % state["generation"],
        "Age %.1f days  (about %.1f left)" % (state["age_h"] / 24.0, left_d),
        "Water %d%%" % int(v["water"] * 100),
        "Drinks a tank in %.1f days" % (1.0 / sim.drain_per_h(sd) / 24.0),
        "Lifespan ~%.1f days" % life_d,
        "Waterings %d" % state["waterings"],
    ]
    ops = _soil() + [_text("Your succulent", 10, 10, 2, BLACK, "l")]
    for i, ln in enumerate(lines):
        ops.append(_text(ln, 10, 44 + i * 14, 1, BLACK, "l"))
    return ops + _hints("water", "back", "reset")


def confirm_reset(hm=None):
    """Asked before throwing the plant away. Anything but A keeps it."""
    return (_soil()
            + [_text("Pull it up?", W // 2, 48, 2, BLACK, "c"),
               _text("The plant and its seed will be gone.", W // 2, 78, 1, BLACK, "c"),
               _text("You will start again from scratch.", W // 2, 92, 1, BLACK, "c")]
            + _hints("uproot", "keep", "") + _clock(hm))


_CAUSE = {
    "age": "It lived a full life.",
    "thirst": "It died of thirst.",
    "drowned": "It was over-watered.",
}


def dead(state, hm=None):
    ops = build(state["seed"], sim.view(state)["size"], 0.0, 0.0, 1.0) + _soil()
    ops += [_text("Gone to seed", 8, 6, 2, BLACK, "l"),
            _text(_CAUSE.get(state.get("cause"), ""), 8, 28, 1, BLACK, "l")]
    return ops + _hints("plant child", "", "random seed") + _clock(hm)
