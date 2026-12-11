"""Screens as lists of draw ops (see plant.py for the op format, plus text).

    ("text", string, x, y, size, shade, align)    align: "l" | "c" | "r"

Pure Python: the badge draws these ops with its own renderer and
tools/preview.py draws the very same ops to a PNG on the desktop.
"""

import math

import seed as seedlib
import sim
import succudex as dexlib
from plant import W, H, GROUND_Y, BASE_X, FORM_NAMES, build, form_of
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
            + [_text("Plant a seed", W // 2, 62, 2, BLACK, "c"),
               _text("press A or C, or B for the Succudex", W // 2, 86, 1, BLACK, "c")]
            + _hints("plant", "succudex", "plant") + _clock(hm))


def seed_planted(seed, hm=None):
    mound = [(BASE_X - 14, GROUND_Y + 1), (BASE_X - 8, GROUND_Y - 3), (BASE_X, GROUND_Y - 5),
             (BASE_X + 8, GROUND_Y - 3), (BASE_X + 14, GROUND_Y + 1)]
    return (_soil()
            + [("poly", mound, DARK, BLACK), ("poly", _seed_shape(seed), LIGHT, BLACK),
               _text("Seed planted", W // 2, 40, 2, BLACK, "c"),
               _text("A is for water and fertiliser", W // 2, 66, 1, BLACK, "c")]
            + _hints("care", "info", "reset") + _clock(hm))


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


def _fert_icon(x, y):
    """A little fertiliser sack with a plus, about 15 x 14 px."""
    P = lambda pts: [(x + px, y + py) for px, py in pts]
    return [("poly", P([(3, 0), (11, 0), (12, 3), (14, 7), (14, 13), (0, 13), (0, 7), (2, 3)]), BLACK, None),
            ("line", x + 7, y + 6, x + 7, y + 11, 2, WHITE),
            ("line", x + 4.5, y + 8.5, x + 9.5, y + 8.5, 2, WHITE)]


def _left_text(seconds):
    m = max(1, (int(seconds) + 59) // 60)
    return "%dh%02d" % (m // 60, m % 60) if m >= 60 else "%dm" % m


def growing(state, hm=None, fert_left=0):
    """`fert_left` is the seconds of fertiliser still working (0: none). While it works the
    plant page shows a sack icon with how much is left, and A is plain "water" again."""
    v = sim.view(state)
    ops = build(state["seed"], v["size"], v["droop"], v["bloom"], v["fade"]) + _soil()
    ops += _can(6, 5) + _water_bar(v["water"])
    if fert_left > 0:
        ops += _fert_icon(84, 5)
        ops.append(_text("%dx %s" % (sim.FERT_FACTOR, _left_text(fert_left)), 103, 8, 1, BLACK, "l"))
    day = int(state["age_h"] // 24) + 1
    ops.append(_text("Day %d" % day, W - 8, 36, 1, BLACK, "r"))
    if v["water"] < 0.2:
        ops.append(_text("thirsty!", W - 8, 48, 1, BLACK, "r"))
    return ops + _hints("water" if fert_left > 0 else "care", "info", "reset") + _clock(hm)


def care(state, hm=None):
    """The care screen: water, or fertilise (only offered while no fertiliser is working).
    No clock (`hm` is ignored), like the other screens that are looked at briefly."""
    v = sim.view(state)
    ops = _soil() + _can(6, 5) + _water_bar(v["water"]) + [
        _text("Care", 10, 28, 2, BLACK, "l"),
        _text("A  Water", 10, 62, 1, BLACK, "l"),
        _text("a drink for the plant: +%d%% water." % int(sim.WATER_DOSE * 100), 10, 76, 1, BLACK, "l"),
        _text("C  Fertilise", 10, 96, 1, BLACK, "l"),
        _text("%dx faster for %d hours: it grows," % (sim.FERT_FACTOR, sim.FERT_DURATION_S // 3600), 10, 110, 1, BLACK, "l"),
        _text("drinks and ages %dx as fast." % sim.FERT_FACTOR, 10, 124, 1, BLACK, "l"),
        _text("Not again until it has worn off.", 10, 138, 1, BLACK, "l")]
    return ops + _hints("water", "back", "fertilise")


# The info screen is a few fixed pages (not a scrolling list: every press is one
# clean e-ink refresh, and a page never cuts a row in half). The genes are grouped.
GENE_GROUPS = (
    ("Shape", ("form", "height", "branching", "lean", "leaves")),
    ("Leaves", ("leaf_len", "leaf_width", "leaf_shape", "leaf_shade", "spikes")),
    ("Flowers", ("flowers", "flower_size", "petals", "flower_shade")),
    ("Life", ("thirst", "tolerance", "lifespan", "fade_start")),
)
_ROW_Y, _ROW_H, _PER_PAGE = 44, 14, 7


def _gene_row(sd, name):
    """(label, number, bar, note): `bar` draws a 0-255 bar; `note` is text set where the
    bar would be. The form is a category, not a quantity: it has no number and no bar,
    only its name there."""
    if name == "form":
        return (name, "", None, FORM_NAMES[form_of(sd)])
    return (name, "%d" % sd[name], sd[name], None)


def info_pages(state):
    """The pages of the info screen: [(title, [(label, text, bar, note), ...]), ...]."""
    v = sim.view(state)
    sd = state["seed"]
    pages = [("Your succulent", [
        ("Generation", "%d" % state["generation"], None, None),
        ("Age", "%.1f days (about %.1f left)" % (state["age_h"] / 24.0, v["life_left_h"] / 24.0), None, None),
        ("Water", "%d%%" % int(v["water"] * 100), None, None),
        ("Drinks a tank in", "%.1f days" % (1.0 / sim.drain_per_h(sd) / 24.0), None, None),
        ("Lifespan", "~%.1f days" % (sim.lifespan_h(sd) / 24.0), None, None),
        ("Waterings", "%d" % state["waterings"], None, None),
    ])]
    shown = set()
    for title, names in GENE_GROUPS:
        rows = [_gene_row(sd, n) for n in names]
        shown.update(names)
        if title == "Life":
            rows.append(("layout salt", "%d" % sd["salt"], None, None))
        pages.append(("Genes: " + title.lower(), rows))
    extra = [n for n in seedlib.GENES if n not in shown]          # genes added later still get shown
    for i in range(0, len(extra), _PER_PAGE):
        pages.append(("Genes: more", [_gene_row(sd, n) for n in extra[i:i + _PER_PAGE]]))
    return pages


def info_page_count(state):
    return len(info_pages(state))


def turn_info_page(state, step):
    """The page number after turning `step` pages (+1 next, -1 back); it wraps round."""
    return (state.get("page", 0) + step) % info_page_count(state)


def info(state, hm=None, page=None):
    """No clock on this page (`hm` is accepted and ignored): nothing here changes
    by the minute, so it doesn't need a refresh for the clock's sake.
    `page` is the page to show (default: the saved one)."""
    pages = info_pages(state)
    n = state.get("page", 0) if page is None else page
    n = max(0, min(len(pages) - 1, n))
    title, rows = pages[n]
    ops = _soil() + [_text(title, 10, 10, 2, BLACK, "l")]
    x0, bw = 124, 74                                              # where the bars (and notes) sit
    for i, (label, text, bar, note) in enumerate(rows):
        y = _ROW_Y + i * _ROW_H
        ops.append(_text(label, 10, y, 1, BLACK, "l"))
        if text:
            ops.append(_text(text, W - 12, y, 1, BLACK, "r"))
        if note is not None:                                      # e.g. the form's name, lined up with the bars
            ops.append(_text(note, x0, y, 1, BLACK, "l"))
        if bar is not None:                                       # a small bar for the gene's 0-255 value
            fill = bw * bar / 255.0
            ops += [("poly", [(x0, y + 3), (x0 + bw, y + 3), (x0 + bw, y + 8), (x0, y + 8)], WHITE, BLACK),
                    ("poly", [(x0, y + 3), (x0 + fill, y + 3), (x0 + fill, y + 8), (x0, y + 8)], BLACK, None)]
    ops += _page_dots(n, len(pages))
    # the buttons that turn the pages: up at the top, down level with the dots
    ops += [_arrow(W - 16, 17, True), _arrow(W - 16, 148, False)]
    return ops + _hints("succudex", "back", "reset")


def _arrow(cx, cy, up):
    """A small solid triangle, 10 px wide and 8 tall, pointing up or down."""
    tip, base = (cy - 4, cy + 4) if up else (cy + 4, cy - 4)
    return ("poly", [(cx - 5, base), (cx + 5, base), (cx, tip)], BLACK, BLACK)


DOT_CURRENT = DARK        # fill of the current page's dot (LIGHT would be a lighter grey)


def _page_dots(current, count, y=148):
    """One dot per page, centred, all with a black rim: white inside for the other
    pages, mid-grey inside for the current one."""
    ops = []
    for i in range(count):
        cx = W / 2 + (i - (count - 1) / 2.0) * 12
        ring = [(cx + math.sin(a * math.pi / 6) * 3, y + math.cos(a * math.pi / 6) * 3) for a in range(12)]
        ops.append(("poly", ring, DOT_CURRENT if i == current else WHITE, BLACK))
    return ops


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
    return ops + _hints("plant child", "succudex", "random seed") + _clock(hm)


# ---- the Succudex ------------------------------------------------------------

DEX_ROWS = 3                       # plants on a page
_DEX_TOP, _DEX_ROW_H = 34, 38


def thumbnail(seed, x, y, w, h):
    """The plant as an adult and without fine detail, shrunk to fit a w x h box at (x, y),
    standing on a strip of soil. Nothing is stored: it is drawn again from the seed."""
    ops = build(seed, 1.0, 0.0, 0.0, 0.0, False)
    half = height = 1.0
    for op in ops:
        pts = op[1] if op[0] == "poly" else ((op[1], op[2]), (op[3], op[4]))
        for px, py in pts:
            half = max(half, abs(px - BASE_X))
            height = max(height, GROUND_Y - py)
    ground = y + h - 5
    k = min((w / 2.0 - 3) / half, (ground - y - 4) / height, 1.0)       # never bigger than life size, with a little margin
    cx = x + w / 2.0

    def T(px, py):                                   # leaves that droop below the ground stay in the box
        return (round(cx + (px - BASE_X) * k, 1), round(min(y + h, ground + (py - GROUND_Y) * k), 1))

    out = [("poly", [(x, y), (x + w, y), (x + w, y + h), (x, y + h)], WHITE, BLACK)]
    for op in ops:
        if op[0] == "poly":
            out.append(("poly", [T(*q) for q in op[1]], op[2], op[3]))
        else:
            (x1, y1), (x2, y2) = T(op[1], op[2]), T(op[3], op[4])
            out.append(("line", x1, y1, x2, y2, max(1, round(op[5] * k)), op[6]))
    out.append(("poly", [(x, ground), (x + w, ground), (x + w, y + h), (x, y + h)], DARK, BLACK))
    return out


def _dex_status(e):
    end = e["end"]
    if end is None:
        return "growing now"
    days = "" if end["age_h"] is None else "%.1f days" % (end["age_h"] / 24.0)
    cause = end["cause"]
    if cause == "age":
        return ("lived " + days) if days else "lived a full life"
    if cause == "thirst":
        return "died of thirst" + (", " + days if days else "")
    if cause == "drowned":
        return "drowned" + (", " + days if days else "")
    return "uprooted" + (", " + days if days else "")


def _dex_extra(e):
    parts = []
    if e["parent"]:
        parts.append("child of #%03d" % e["parent"])
    if e["times"] > 1:
        parts.append("grown %d times" % e["times"])
    return ", ".join(parts)


def dex_screen(dex, state, hm=None):
    """The list, newest plant first: three plants a page, each with a snapshot, and a frame round
    the selected one. No clock here (`hm` is ignored), like the info pages."""
    entries = dexlib.newest_first(dex)                       # the newest plant on top
    ops = _soil() + [_text("Succudex", 10, 8, 2, BLACK, "l")]
    if not entries:
        return (ops + [_text("Nothing here yet.", W // 2, 70, 1, BLACK, "c"),
                       _text("Every plant you grow is listed here.", W // 2, 86, 1, BLACK, "c")]
                + _hints("", "back", ""))
    idx = dexlib.position(dex, state.get("cursor", 0))
    first = idx // DEX_ROWS * DEX_ROWS
    ops.append(_text("%d/%d" % (idx + 1, len(entries)), W - 28, 14, 1, BLACK, "r"))
    for r, e in enumerate(entries[first:first + DEX_ROWS]):
        y = _DEX_TOP + r * _DEX_ROW_H
        ops += thumbnail(e["seed"], 12, y, 64, 34)
        ops.append(_text("#%03d  %s" % (e["n"], FORM_NAMES[form_of(e["seed"])]), 86, y + 2, 1, BLACK, "l"))
        ops.append(_text(_dex_status(e), 86, y + 14, 1, BLACK, "l"))
        extra = _dex_extra(e)
        if extra:
            ops.append(_text(extra, 86, y + 26, 1, BLACK, "l"))
        if first + r == idx:                                          # the selected row: a 2 px frame
            for inset in (0, 1):
                ops.append(("poly", [(6 + inset, y - 2 + inset), (W - 26 - inset, y - 2 + inset),
                                     (W - 26 - inset, y + 36 - inset), (6 + inset, y + 36 - inset)], None, BLACK))
    ops += [_arrow(W - 16, 17, True), _arrow(W - 16, 148, False)]
    return ops + _hints("regrow", "back", "mutate")


def confirm_regrow(entry, mutate, hm=None):
    """Asked before a plant that is growing is replaced from the Succudex."""
    n = entry["n"] if entry else 0
    what = ("a mutated child of #%03d" % n) if mutate else ("#%03d again" % n)
    return (_soil()
            + [_text("Replace plant?", W // 2, 48, 2, BLACK, "c"),
               _text("Grow %s." % what, W // 2, 78, 1, BLACK, "c"),
               _text("Your current plant will be uprooted.", W // 2, 92, 1, BLACK, "c")]
            + _hints("replace", "keep", ""))
