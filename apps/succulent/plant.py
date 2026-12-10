"""Deterministic plant generator.

build(seed, size, droop, bloom, fade) -> list of draw ops.

The same inputs always give the same plant: all variation comes from the seed (its genes
and its salt), through a small integer PRNG of our own (so CPython and MicroPython agree
exactly, and nothing depends on `random`). The PRNG is always consumed in the
same order whatever `size` is, so a plant at 40% is the same plant as at 100%,
just smaller and with fewer leaves: growth is smooth and never reshuffles.

A plant has one of five growth forms, chosen by the seed's `form` (a name, see seed.FORMS):

    rosette   stems with leaves along them and a rosette of leaves on every tip
    paddle    flat pads growing out of the edges of other pads, like a prickly pear
    column    a ribbed upright column, with arms, like a cactus
    trailing  fountains of pearls arching out of the soil
    cluster   a tight clump of plump pebble-like leaves, like living stones

Ops use shades 0..3 (black, dark grey, light grey, white), the four levels the
Badger's e-ink screen can show, and screen pixel coordinates (y down):

    ("poly", [(x, y), ...], fill_shade | None, outline_shade | None)
    ("line", x1, y1, x2, y2, width, shade)
"""

import math

from seed import FORMS, gene

W, H = 264, 176
GROUND_Y = 158          # top of the soil
BASE_X = W // 2         # where the plant is rooted
MAX_H = 118             # tallest a plant may get, px above the soil
MAX_HALF_W = 120        # widest half-extent a plant may get, px

_DEG = math.pi / 180.0
GROW_IN = 0.12          # how much growth (in `size` units) a new leaf or branch takes to reach full size


ROSETTE, PADDLE, COLUMN, TRAILING, CLUSTER = range(5)
# How each form's flowers are drawn: a notched star; a pompom, a cloud of small white balls
# (the pale puffs of a string of pearls); a fan of petals opening from a cleft (like living stones).
FLOWER_STYLES = ("star", "star", "star", "pompom", "daisy")
FORM_NAMES = FORMS


def form_of(seed):
    """The growth form's number (ROSETTE..CLUSTER) from the seed's `form` name."""
    f = seed.get("form")
    return FORMS.index(f) if f in FORMS else ROSETTE


def _clamp01(x):
    return 0.0 if x < 0.0 else 1.0 if x > 1.0 else x


class Rng:
    """xorshift32, seeded from the seed's salt (mixed with FNV-1a)."""

    def __init__(self, seed):
        salt = seed["salt"]
        h = 2166136261
        for shift in (0, 8, 16, 24):
            h = ((h ^ ((salt >> shift) & 255)) * 16777619) & 0xFFFFFFFF
        self.s = h or 1

    def f(self):
        """Float in [0, 1)."""
        s = self.s
        s ^= (s << 13) & 0xFFFFFFFF
        s ^= s >> 17
        s ^= (s << 5) & 0xFFFFFFFF
        self.s = s
        return s / 4294967296.0

    def span(self, lo, hi):
        return lo + (hi - lo) * self.f()


LEAF_N = 8              # segments along a leaf outline


def _leaf(bx, by, ang, length, width, k, p=1.0):
    """Leaf outline growing from (bx, by) along `ang` (radians, 0 = up, clockwise).

    k places the widest point: <1 near the base, >1 near the tip. p rounds the
    ends: above 1 they are sharp, below 1 they are blunt. The outline starts at
    the base point, which is what scaling and swaying a leaf pivot on.
    Returns (outline, left_edge, right_edge, dx, dy).
    """
    dx, dy = math.sin(ang), math.cos(ang)
    nx, ny = dy, -dx
    left, right = [], []
    for i in range(LEAF_N + 1):
        t = i / LEAF_N
        hw = width * 0.5 * (max(0.0, math.sin(math.pi * (t ** k))) ** p)
        px, py = bx + dx * length * t, by + dy * length * t
        left.append((px - nx * hw, py - ny * hw))
        right.append((px + nx * hw, py + ny * hw))
    return left + right[::-1], left, right, dx, dy


def _tube(path, half_widths):
    """The outline of a thick curved tube along `path` (it starts at the first point)."""
    left, right = [], []
    n = len(path)
    for i, (x, y) in enumerate(path):
        x0, y0 = path[max(0, i - 1)]
        x1, y1 = path[min(n - 1, i + 1)]
        dx, dy = x1 - x0, y1 - y0
        d = math.sqrt(dx * dx + dy * dy) or 1.0
        nx, ny = -dy / d, dx / d
        left.append((x + nx * half_widths[i], y + ny * half_widths[i]))
        right.append((x - nx * half_widths[i], y - ny * half_widths[i]))
    return left + right[::-1]


def _outline_spines(poly, count, length):
    """`count` short spines along an outline, pointing away from its middle."""
    if count <= 0:
        return []
    n = len(poly)
    cx = sum(p[0] for p in poly) / n
    cy = sum(p[1] for p in poly) / n
    out = []
    for j in range(count):
        x, y = poly[min(n - 1, 1 + int((j + 0.5) / count * (n - 1)))]      # not the base point
        dx, dy = x - cx, y - cy
        d = math.sqrt(dx * dx + dy * dy) or 1.0
        out.append((x, y, x + dx / d * length, y + dy / d * length))
    return out


def _star(cx, cy, rot, n, ro, ri):
    pts = []
    for i in range(n * 2):
        r = ro if i % 2 == 0 else ri
        a = rot + i * math.pi / n
        pts.append((cx + math.sin(a) * r, cy + math.cos(a) * r))
    return pts


def _ring(cx, cy, r, n=6):
    return [(cx + math.sin(i * 2 * math.pi / n) * r, cy + math.cos(i * 2 * math.pi / n) * r)
            for i in range(n)]


# ---- the non-rosette forms ----------------------------------------------------
# Each lays a whole plant out at full size in local coordinates (y up, the base at
# the origin) by adding ("leaf", threshold, outline, fill, spines, angle, sway) items
# and flower tips. Whatever they draw grows in, bleaches and sways like a leaf:
# every outline starts at its base point, which is what those effects pivot on.

def _form_column(g, rng, items, tips, base_fill, alt_fill):
    """A ribbed column, plus up to two arms that go out and then up. The `lean`
    gene tilts the whole plant, arms and flower tips included."""
    first_item, first_tip = len(items), len(tips)
    spikes = g("spikes")
    height = 26 + g("height") * 84
    width = 9 + g("leaf_width") * 20
    barrel = g("leaf_shape")                      # straight sides .. a bulging barrel
    ribs = 3 + 2 * int(g("leaves") * 2.99)        # 3, 5 or 7 visible ribs
    ts = (0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.88, 0.94, 0.98, 1.0)

    def half(t):
        dome = math.sqrt(max(0.0, 1.0 - t ** 6))               # a rounded top
        return width / 2 * (0.92 + 0.08 * t) * dome * (1 + 0.25 * barrel * math.sin(math.pi * t))

    def tufts(sp, x, y, length):
        for ax in (-0.7, 0.0, 0.7):
            sp.append((x, y, x + ax * length, y + (1.0 if ax == 0.0 else 0.7) * length))

    # arms first, so the column is drawn over where they join it
    n_arms = int(g("branching") * 2.99)           # 0..2
    for j in range(n_arms):
        flip = rng.f()
        side = (-1 if j == 0 else 1) if n_arms == 2 else (-1 if flip < 0.5 else 1)
        y0 = height * (0.28 + 0.18 * rng.f() + 0.1 * j)
        hx = half(y0 / height)
        aw = max(2.0, width * 0.28)
        reach = 5 + width * 0.5
        rise = height * (0.22 + 0.22 * rng.f())
        path = [(side * (hx * 0.85 + (hx * 0.15 + reach) * q / 2), y0) for q in range(3)]
        cx = side * (hx + reach)
        rc = aw * 1.6
        for q in range(1, 4):                      # a quarter turn upwards
            a = (math.pi / 2) * q / 3
            path.append((cx + side * rc * math.sin(a), y0 + rc * (1 - math.cos(a))))
        ex, ey = path[-1]
        for q in range(1, 4):                      # then straight up
            path.append((ex, ey + rise * q / 3))
        poly = _tube(path, [aw] * (len(path) - 2) + [aw * 0.8, aw * 0.35])
        sp = [path[i] + path[i + 1] for i in range(1, len(path) - 2)]       # the arm's rib
        if spikes > 0.1:
            for x, y in path[2::2]:
                tufts(sp, x, y, 2.2 + spikes * 3.2)
        items.append(("leaf", 0.3 + 0.1 * j, poly, base_fill, sp, 0.0, 0.25))
        tips.append((path[-1][0], path[-1][1], 0.0))

    left = [(-half(t), height * t) for t in ts]
    right = [(half(t), height * t) for t in reversed(ts[:-1])]
    poly = [(0.0, 0.0)] + left + right                  # starts at the base, the middle of the bottom
    sp = []
    for j in range(ribs):
        f = math.sin((-70 + 140 * j / (ribs - 1)) * _DEG)
        prev = None
        for t in ts[:-2]:
            p = (f * half(t), height * t)
            if prev is not None:
                sp.append(prev + p)
            prev = p
        if spikes > 0.1:
            n_tufts = 3 + int(spikes * 3)
            for q in range(n_tufts):
                t = 0.12 + 0.75 * (q + 0.5) / n_tufts
                tufts(sp, f * half(t), height * t, 2.2 + spikes * 3.2)
    items.append(("leaf", 0.0, poly, base_fill, sp, 0.0, 0.25))
    tips.append((0.0, height, 0.0))

    tilt = (g("lean") - 0.5) * 0.56                 # up to about 16 degrees either way
    c, sn = math.cos(tilt), math.sin(tilt)

    def turn(x, y):                                  # clockwise about the base, like every angle here
        return (x * c + y * sn, -x * sn + y * c)

    for i in range(first_item, len(items)):
        kind, th, poly, fill, sp, ang, sway = items[i]
        items[i] = (kind, th, [turn(*q) for q in poly], fill,
                    [turn(a, b) + turn(c2, d) for a, b, c2, d in sp], ang + tilt, sway)
    for j in range(first_tip, len(tips)):
        x, y, ang = tips[j]
        tips[j] = turn(x, y) + (ang + tilt,)


def _form_paddle(g, rng, items, tips, base_fill, alt_fill):
    """Flat pads, each growing out of the edge of the one before."""
    spikes = g("spikes")
    lean = g("lean")
    first = 24 + g("leaf_len") * 18
    aspect = 0.55 + g("leaf_width") * 0.5           # pad width / length
    k = 0.7 + g("leaf_shape") * 0.8                 # round .. egg-shaped
    max_depth = 1 + int(g("height") * 2.99)         # generations above the first pad
    kids_max = 1 + int(g("branching") * 1.99)       # pads growing from each pad
    count = [0]

    def pad(bx, by, ang, length, depth, th):
        count[0] += 1
        width = length * aspect
        poly, _left, _right, dx, dy = _leaf(bx, by, ang, length, width, k, 0.5)
        sp = _outline_spines(poly, int(spikes * 8), 2.2 + spikes * 3.0)
        items.append(("leaf", th, poly, base_fill if depth % 2 == 0 else alt_fill, sp, ang, 0.6))
        n_kids = 0
        if depth < max_depth and count[0] < 20:
            # the first pad always splits in two (a lone child would give a straight chain)
            n_kids = 2 if depth == 0 else max(1, kids_max - (1 if depth >= 2 else 0))
        for c in range(n_kids):
            side = 1 if (c + depth) % 2 == 0 else -1
            t = 0.7 + 0.22 * rng.f()
            hw = width / 2 * (math.sin(math.pi * t ** k) ** 0.5)
            ax = bx + dx * length * t + dy * side * hw * 0.85
            ay = by + dy * length * t - dx * side * hw * 0.85
            child_ang = ang + side * rng.span(18, 55) * _DEG + (lean - 0.5) * 0.3
            pad(ax, ay, child_ang, length * rng.span(0.72, 0.86), depth + 1, th + 0.2 + 0.08 * rng.f())
        if n_kids == 0:
            tips.append((bx + dx * length * 0.9, by + dy * length * 0.9, 0.0))

    pad(0.0, 0.0, (lean - 0.5) * 0.5, first * 1.3, 0, 0.0)


def _form_trailing(g, rng, items, tips, base_fill, alt_fill):
    """Strands of pearls that rise out of the soil and arch over, like a fountain."""
    lean = g("lean")
    r = 2.2 + g("leaf_width") * 2.6                 # bead radius
    reach = 24 + g("leaf_len") * 50
    apex = 16 + g("height") * 70
    n_strands = 3 + int(g("branching") * 6)         # 3..9
    strands = []
    for i in range(n_strands):
        side = 1 if i % 2 == 0 else -1
        spread = reach * rng.span(0.75, 1.25) * (1 + (lean - 0.5) * 0.6 * side)
        top = apex * rng.span(0.7, 1.3)
        x0 = side * rng.span(0.0, 6.0)
        beads = [(x0, 0.0)]
        px, py, dist = x0, 0.0, 0.0
        for q in range(1, 121):
            u = q / 120
            x, y = x0 + side * spread * u, top * 4 * u * (1 - u)
            dist += math.sqrt((x - px) ** 2 + (y - py) ** 2)
            if dist >= 1.9 * r:
                beads.append((x, y))
                dist = 0.0
            px, py = x, y
        strands.append((x0 + side * spread * 0.5, top, beads))
    total = sum(len(b) for _x, _y, b in strands)
    keep = min(1.0, 110.0 / total)                  # a cap, to keep the drawing cheap
    for ax, ay, beads in strands:
        beads = beads[:max(2, int(len(beads) * keep))]
        for idx, (x, y) in enumerate(beads):
            th = 0.04 + 0.86 * (idx / max(1, len(beads) - 1))
            items.append(("leaf", th, _ring(x, y, r, 10), alt_fill if idx % 5 == 4 else base_fill, [], 0.0, 0.3))
        tips.append((ax, ay, 0.0))


def _form_cluster(g, rng, items, tips, base_fill, alt_fill):
    """A tight clump of plump pebbles, each with a pale window on top and a cleft."""
    spikes = g("spikes")
    n = 4 + int(g("leaves") * 8)
    spread = 8 + g("branching") * 30
    k = 0.7 + g("leaf_shape") * 0.9
    pebbles = []
    for i in range(n):
        row = i % 3                                  # 0 front .. 2 back
        x = ((i + 0.8 * rng.f()) / n * 2 - 1) * spread
        h = (36 + g("leaf_len") * 34 + g("height") * 36) * rng.span(0.65, 1.0) * (1.0 - 0.1 * row)
        w = h * (0.42 + g("leaf_width") * 0.42)
        tilt = (x / spread * 14 + rng.span(-6, 6)) * _DEG
        # sunk into the soil by a third, which hides the pointed base and makes
        # them look like stones sitting in it (the soil is drawn over the plant)
        pebbles.append((row, i, x, row * 4.0 - h * 0.35, h, w, tilt))
    tall = sorted(pebbles, key=lambda p: -p[4])[:2]
    pebbles.sort(key=lambda p: (-p[0], p[1]))        # the back row first
    for row, i, x, y, h, w, tilt in pebbles:
        th = 0.85 * (i / n)
        poly, _left, _right, dx, dy = _leaf(x, y, tilt, h, w, k, 0.45)
        sp = _outline_spines(poly, int(spikes * 7), 2.0 + spikes * 3.0)
        tx, ty = x + dx * h, y + dy * h
        sp.append((tx, ty, tx - dx * h * 0.35, ty - dy * h * 0.35))          # the cleft
        body = base_fill if i % 2 == 0 else alt_fill
        items.append(("leaf", th, poly, body, sp, tilt, 0.5))
        window = _leaf(x + dx * h * 0.5, y + dy * h * 0.5, tilt, h * 0.42, w * 0.6, 1.0, 0.5)[0]
        items.append(("leaf", th, window, alt_fill if body == base_fill else base_fill, [], tilt, 0.5))
    for row, i, x, y, h, w, tilt in tall:
        tips.append((x + math.sin(tilt) * h * 0.95, y + math.cos(tilt) * h * 0.95, 0.0))


def build(seed, size, droop=0.0, bloom=0.0, fade=0.0, detail=True):
    """droop: 0..1 water wilt, every leaf sags. bloom: 0..1 flowering progress.
    fade: 0..1 dying. Leaves sag and bleach to white from the outside in, so
    that at fade == 1 every piece is white (the moment the plant dies).
    detail=False leaves out the fine lines (spines, ribs): for thumbnails, where
    they would be invisible and a spiky rosette would be thousands of shapes."""
    g = lambda name: gene(seed, name)
    rng = Rng(seed)

    branching, height, lean = g("branching"), g("height"), g("lean")
    n_leaves_g = g("leaves")
    leaf_len = 18 + g("leaf_len") * 30
    leaf_wr = 0.28 + g("leaf_width") * 0.42          # width / length
    shape_k = 0.45 + g("leaf_shape") * 1.7            # widest near the base .. near the tip
    shape_p = 1.5 - g("leaf_shape") * 0.95            # sharp ends .. blunt, spoon-like ends
    form = form_of(seed)
    spikes = g("spikes")
    base_fill = 1 if g("leaf_shade") < 0.5 else 2
    alt_fill = 3 - base_fill

    # ---- 1. lay the whole plant out at full size, in local coords (y up) ----
    items = []      # ("stem", pts, w) | ("leaf", th, poly, fill, spikes) | ("flower", ...)
    tips = []       # (x, y, angle) at the end of every branch

    def add_leaf(th, bx, by, ang, length, ring_fill):
        poly, left, right, dx, dy = _leaf(bx, by, ang, length, length * leaf_wr, shape_k, shape_p)
        sp = []
        per_side = int(spikes * 4.99)
        if per_side:
            slen = 2.5 + spikes * 3.5
            for edge, sgn in ((left, -1), (right, 1)):
                for j in range(per_side):
                    i = 1 + int((j + 0.5) / per_side * (LEAF_N - 1))      # edge points 1..N-1
                    ex, ey = edge[i]
                    # spines point outward and slightly toward the leaf tip
                    sx = sgn * dy * 0.8 + dx * 0.6
                    sy = -sgn * dx * 0.8 + dy * 0.6
                    sp.append((ex, ey, ex + sx * slen, ey + sy * slen))
        items.append(("leaf", th, poly, ring_fill, sp, ang, 1.0))

    def grow(x, y, ang, length, depth, start):
        segs = 5
        bend = (lean - 0.5) * 0.35 + rng.span(-0.08, 0.08)
        pts = [(x, y)]
        angs = [ang]
        a = ang
        for _ in range(segs):
            a += bend
            x += math.sin(a) * length / segs
            y += math.cos(a) * length / segs
            pts.append((x, y))
            angs.append(a)
        items.append(("stem", start, pts, 3.4 - depth * 1.2))

        # leaves along the stem. A sub-branch's stem grows in first (GROW_IN), so
        # its leaves wait for it instead of hanging in the air.
        lead = GROW_IN if start > 0 else 0.0
        n = 3 + int(n_leaves_g * (8 if depth == 0 else 4))
        if length < 10:
            n = 0
        for i in range(n):
            t = 0.1 + 0.85 * (i / n)
            seg = min(segs - 1, int(t * segs))
            f = t * segs - seg
            lx = pts[seg][0] + (pts[seg + 1][0] - pts[seg][0]) * f
            ly = pts[seg][1] + (pts[seg + 1][1] - pts[seg][1]) * f
            side = 1 if i % 2 == 0 else -1
            spread = (25 + 40 * (1 - t) + rng.span(-8, 8)) * _DEG
            ln = leaf_len * (1.0 - 0.45 * t) * rng.span(0.85, 1.15)
            th = start + lead + (0.92 - start - lead) * (i / n) * 0.8
            add_leaf(th, lx, ly, angs[seg] + side * spread, ln, base_fill if i % 3 else alt_fill)

        # sub-branches
        if depth == 0 and branching > 0.35:
            for _ in range(int(branching * 2.2)):
                t = rng.span(0.35, 0.65)
                seg = min(segs - 1, int(t * segs))
                side = 1 if rng.f() < 0.5 else -1
                sub_ang = angs[seg] + side * rng.span(30, 55) * _DEG
                sub_len = length * rng.span(0.45, 0.65)
                grow(pts[seg][0], pts[seg][1], sub_ang, sub_len, 1, rng.span(0.3, 0.5))

        # rosette on the tip
        tx, ty, ta = pts[-1][0], pts[-1][1], angs[-1]
        tips.append((tx, ty, ta))
        total = 5 + int(n_leaves_g * 7)
        counts = [total * 45 // 100, total * 35 // 100, 0]
        counts[2] = total - counts[0] - counts[1]
        j_all = 0
        for r in range(3):
            spread = (76 - 26 * r) * _DEG
            cnt = max(1, counts[r])
            for j in range(cnt):
                frac = (j + 0.5) / cnt * 2 - 1
                a = ta + frac * spread + rng.span(-6, 6) * _DEG
                ln = leaf_len * (1.0 - 0.15 * r) * rng.span(0.9, 1.1)
                th = start + lead + (0.92 - start - lead) * (0.25 + 0.75 * (j_all / total))
                add_leaf(th, tx, ty, a, ln, base_fill if r % 2 == 0 else alt_fill)
                j_all += 1

    if form == ROSETTE:
        n_stems = 1 + int(branching * 3.99)
        for s in range(n_stems):
            if n_stems == 1:
                a0 = (lean - 0.5) * 30 * _DEG
                x0 = 0.0
            else:
                a0 = ((s / (n_stems - 1)) * 2 - 1) * 35 * _DEG + (lean - 0.5) * 30 * _DEG
                x0 = ((s / (n_stems - 1)) * 2 - 1) * n_stems * 3.0
            length = (8 + height * 85) * rng.span(0.75, 1.0)
            grow(x0, 0.0, a0 + rng.span(-5, 5) * _DEG, length, 0, 0.0)
    else:
        builder = (None, _form_paddle, _form_column, _form_trailing, _form_cluster)[form]
        builder(g, rng, items, tips, base_fill, alt_fill)

    # flowers
    n_fl = int(g("flowers") * 6.99)
    n_pet = 4 + int(g("petals") * 8.99)                    # 4 broad petals .. 12 narrow ones
    pet_depth = 0.7 - 0.03 * (n_pet - 4)                   # how deep the notches between them go
    fl_style = FLOWER_STYLES[form]
    fl_ro = (4.5 + g("flower_size") * 9) * (1.3 if fl_style == "daisy" else 1.0)     # a daisy's petals are long
    fl_fill = 3 if g("flower_shade") < 0.5 else 2
    for k in range(n_fl):
        tx, ty, ta = tips[k % len(tips)]
        # Lean a little with the branch but always grow upwards: on a low or
        # sideways branch the stalk used to point along the ground. Extra
        # flowers on the same tip fan out either side of vertical.
        lean_deg = max(-40.0, min(40.0, ta / _DEG * 0.35))
        fan = (k // len(tips)) * 12 * (1 if k % 2 else -1)
        a = max(-70.0, min(70.0, lean_deg + rng.span(-25, 25) + fan)) * _DEG
        reach, var = ((leaf_len * 0.8 + 6, 22), (5, 8), (4, 6), (11, 14), (3, 4))[form]
        slen = reach + rng.f() * var
        ex, ey = tx + math.sin(a) * slen, ty + math.cos(a) * slen
        th = 0.1 + 0.8 * (k / max(1, n_fl))
        items.append(("flower", th, (tx, ty, ex, ey), a, fl_ro, fl_fill, n_pet, pet_depth, fl_style))

    # ---- 2. fit: scale so even the biggest possible plant stays on screen ----
    xs, ys = [], []
    for it in items:
        if it[0] == "leaf":
            for p in it[2]:
                xs.append(p[0]); ys.append(p[1])
        elif it[0] == "stem":
            for p in it[2]:
                xs.append(p[0]); ys.append(p[1])
        else:
            xs.append(it[2][2] + it[4]); xs.append(it[2][2] - it[4])
            ys.append(it[2][3] + it[4])
    fit = min(1.0, MAX_H / max(1.0, max(ys)), MAX_HALF_W / max(1.0, max(abs(v) for v in xs)))

    size = max(0.04, min(1.0, size))
    s = size * fit
    vis = size * 1.1

    def T(x, y):
        return (round(BASE_X + x * s, 1), round(GROUND_Y - y * s, 1))

    # ---- 3. emit what has grown so far ----
    ops = []
    stem_fill = 1 if fade < 0.5 else 2
    for it in items:
        kind = it[0]
        if kind == "stem":
            if it[1] > vis:
                continue
            pts, w = it[2], max(1.0, it[3] * s)
            if it[1] > 0:                      # a sub-branch: grow out from its base
                k = _clamp01((vis - it[1]) / GROW_IN)
                bx, by = pts[0]
                pts = [(bx + (x - bx) * k, by + (y - by) * k) for x, y in pts]
            for a, b in zip(pts, pts[1:]):
                (x1, y1), (x2, y2) = T(*a), T(*b)
                ops.append(("line", x1, y1, x2, y2, w, stem_fill))
    # how far each leaf is from the middle of the plant: far ones go first
    cents = []
    for it in items:
        if it[0] == "leaf":
            pl = it[2]
            cents.append((sum(p[0] for p in pl) / len(pl), sum(p[1] for p in pl) / len(pl)))
    mx = sum(c[0] for c in cents) / len(cents)
    my = sum(c[1] for c in cents) / len(cents)
    dists = [math.sqrt((c[0] - mx) ** 2 + (c[1] - my) ** 2) for c in cents]
    # rank by distance (not raw distance) so leaves go white at an even pace
    by_far = sorted(range(len(dists)), key=lambda i: -dists[i])
    rank = [0] * len(dists)
    for r, i in enumerate(by_far):
        rank[i] = r / max(1, len(dists) - 1)
    n_leaf = 0
    for it in items:
        if it[0] != "leaf":
            continue
        order = rank[n_leaf]
        n_leaf += 1
        if it[1] > vis:
            continue
        _, th, poly, fill, sp, ang, sway = it
        if not detail:
            sp = []
        # A leaf grows to full size over GROW_IN once its turn comes, quickly at
        # first (square root), instead of appearing full size.
        grow = math.sqrt(_clamp01((vis - th) / GROW_IN))
        if grow < 0.15:
            continue
        if grow < 1.0:
            poly, sp = _scale_leaf(poly, sp, grow)
        # p: this leaf's dying progress, 0 (healthy) .. 1 (white and limp).
        # Order 0 = outermost; every leaf has p == 1 by the time fade == 1.
        p = _clamp01((fade - order * 0.8) / 0.2) if fade > 0.0 else 0.0
        sag = max(droop, p)
        if sag > 0.0:
            sign = 1 if ang >= 0 else -1
            shift = (ang * 0.6 + sign * 20 * _DEG) * sag * sway
            poly, sp = _rotate_leaf(poly, sp, shift)
        if p > 0.0:
            fill = min(3, fill + 1 + (1 if p > 0.5 else 0))
        ops.append(("poly", [T(*q) for q in poly], fill, 0))
        for x1, y1, x2, y2 in sp:
            (a, b), (c, d) = T(x1, y1), T(x2, y2)
            ops.append(("line", a, b, c, d, 1, 0))
    if bloom > 0.0 and droop < 0.5 and fade < 0.25:
        for it in items:
            if it[0] != "flower" or it[1] > bloom:
                continue
            _, th, (tx, ty, ex, ey), a, ro, fill, n_pet, pet_depth, style = it
            grown = min(1.0, (bloom - th) * 5 + 0.25)
            ex, ey = tx + (ex - tx) * grown, ty + (ey - ty) * grown
            (x1, y1), (x2, y2) = T(tx, ty), T(ex, ey)
            ops.append(("line", x1, y1, x2, y2, max(1.0, 1.5 * s), 1))
            r = ro * grown
            if style == "pompom":
                balls = 5 + n_pet // 2                                   # 7..11 small balls round a centre
                for i in range(balls):
                    ang = a + i * 2 * math.pi / balls
                    cx, cy = ex + math.sin(ang) * r * 0.62, ey + math.cos(ang) * r * 0.62
                    ops.append(("poly", [T(*p) for p in _ring(cx, cy, r * 0.4, 8)], fill, 0))
                ops.append(("poly", [T(*p) for p in _ring(ex, ey, r * 0.5, 8)], fill, 0))
            elif style == "daisy":
                count = 5 + (n_pet - 4) // 2                             # 5..9 broad petals across the top
                for i in range(count):
                    pa = a + (i / (count - 1) * 2 - 1) * 75 * _DEG
                    dx, dy = math.sin(pa), math.cos(pa)
                    mx, my, w = ex + dx * r * 0.55, ey + dy * r * 0.55, r * 0.3
                    ops.append(("poly", [T(ex, ey), T(mx + dy * w, my - dx * w),
                                         T(ex + dx * r, ey + dy * r), T(mx - dy * w, my + dx * w)], fill, 0))
                ops.append(("poly", [T(*p) for p in _ring(ex, ey, r * 0.24, 8)], 1, 0))
            else:
                ops.append(("poly", [T(*p) for p in _star(ex, ey, a, n_pet, r, r * pet_depth)], fill, 0))
                ops.append(("poly", [T(*p) for p in _ring(ex, ey, r * 0.28)], 0, None))
    return ops


def _scale_leaf(poly, sp, k):
    """A leaf (and its spikes) scaled by `k` about its base point."""
    bx, by = poly[0]
    return ([(bx + (x - bx) * k, by + (y - by) * k) for x, y in poly],
            [(bx + (a - bx) * k, by + (b - by) * k, bx + (c - bx) * k, by + (d - by) * k)
             for a, b, c, d in sp])


def _rotate_leaf(poly, sp, delta):
    """Rotate a leaf (and its spikes) about its base point by `delta` radians
    (clockwise from up, to match the angle convention)."""
    bx, by = poly[0]                      # the outline starts at the base
    c, sn = math.cos(delta), math.sin(delta)

    def rot(x, y):
        dx, dy = x - bx, y - by
        return (bx + dx * c + dy * sn, by - dx * sn + dy * c)

    return [rot(*p) for p in poly], [rot(a, b) + rot(c2, d) for a, b, c2, d in sp]
