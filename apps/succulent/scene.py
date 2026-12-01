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


def _text(s, x, y, size=1, shade=BLACK, align="l"):
    return ("text", s, x, y, size, shade, align)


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
    y = H - 11
    return [_text(a, 14, y, 1, shade, "l"), _text(b, W // 2, y, 1, shade, "c"),
            _text(c, W - 14, y, 1, shade, "r")]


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
            + _hints("water", "info", "") + _clock(hm))


def _water_bar(level, x=8, y=8, w=44, h=7):
    fill = int((w - 2) * max(0.0, min(1.0, level)))
    ops = [("poly", [(x, y), (x + w, y), (x + w, y + h), (x, y + h)], WHITE, BLACK)]
    if fill > 0:
        ops.append(("poly", [(x + 1, y + 1), (x + 1 + fill, y + 1), (x + 1 + fill, y + h - 1), (x + 1, y + h - 1)], BLACK, None))
    return ops


def growing(state, hm=None):
    v = sim.view(state)
    ops = build(state["seed"], v["size"], v["droop"], v["bloom"], False) + _soil()
    ops += _water_bar(v["water"])
    ops.append(_text("water", 8, 18, 1, BLACK, "l"))
    day = int(state["age_h"] // 24) + 1
    ops.append(_text("Day %d" % day, W - 8, 26, 1, BLACK, "r"))
    if v["droop"] > 0.3 and v["water"] < 0.2:
        ops.append(_text("thirsty!", W - 8, 38, 1, BLACK, "r"))
    return ops + _hints("water", "info", "") + _clock(hm)


def info(state, hm=None):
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
    return ops + _hints("water", "back", "") + _clock(hm)


_CAUSE = {
    "age": "It lived a full life.",
    "thirst": "It died of thirst.",
    "drowned": "It was over-watered.",
}


def dead(state, hm=None):
    ops = build(state["seed"], sim.view(state)["size"], 1.0, 0.0, True) + _soil()
    ops += [_text("Gone to seed", 8, 6, 2, BLACK, "l"),
            _text(_CAUSE.get(state.get("cause"), ""), 8, 28, 1, BLACK, "l")]
    return ops + _hints("plant child", "", "random seed") + _clock(hm)
