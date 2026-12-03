"""Deterministic plant generator.

build(seed, size, droop, bloom, fade) -> list of draw ops.

The same inputs always give the same plant: all variation comes from the seed (its genes
and its salt), through a small integer PRNG of our own (so CPython and MicroPython agree
exactly, and nothing depends on `random`). The PRNG is always consumed in the
same order whatever `size` is, so a plant at 40% is the same plant as at 100%,
just smaller and with fewer leaves: growth is smooth and never reshuffles.

Ops use shades 0..3 (black, dark grey, light grey, white), the four levels the
Badger's e-ink screen can show, and screen pixel coordinates (y down):

    ("poly", [(x, y), ...], fill_shade | None, outline_shade | None)
    ("line", x1, y1, x2, y2, width, shade)
"""

import math

from seed import gene

W, H = 264, 176
GROUND_Y = 158          # top of the soil
BASE_X = W // 2         # where the plant is rooted
MAX_H = 118             # tallest a plant may get, px above the soil
MAX_HALF_W = 120        # widest half-extent a plant may get, px

_DEG = math.pi / 180.0
GROW_IN = 0.12          # how much growth (in `size` units) a new leaf or branch takes to reach full size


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


def _leaf(bx, by, ang, length, width, k):
    """Leaf outline growing from (bx, by) along `ang` (radians, 0 = up, clockwise).

    k shapes the profile: <1 is fat near the base, >1 is widest near the tip.
    Returns (outline, left_edge, right_edge, dx, dy).
    """
    dx, dy = math.sin(ang), math.cos(ang)
    nx, ny = dy, -dx
    n = 6
    left, right = [], []
    for i in range(n + 1):
        t = i / n
        hw = width * 0.5 * math.sin(math.pi * (t ** k))
        px, py = bx + dx * length * t, by + dy * length * t
        left.append((px - nx * hw, py - ny * hw))
        right.append((px + nx * hw, py + ny * hw))
    return left + right[::-1], left, right, dx, dy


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


def build(seed, size, droop=0.0, bloom=0.0, fade=0.0):
    """droop: 0..1 water wilt, every leaf sags. bloom: 0..1 flowering progress.
    fade: 0..1 dying. Leaves sag and bleach to white from the outside in, so
    that at fade == 1 every piece is white (the moment the plant dies)."""
    g = lambda name: gene(seed, name)
    rng = Rng(seed)

    branching, height, lean = g("branching"), g("height"), g("lean")
    n_leaves_g = g("leaves")
    leaf_len = 18 + g("leaf_len") * 30
    leaf_wr = 0.28 + g("leaf_width") * 0.42          # width / length
    shape_k = 0.6 + g("leaf_shape") * 1.2
    spikes = g("spikes")
    base_fill = 1 if g("leaf_shade") < 0.5 else 2
    alt_fill = 3 - base_fill

    # ---- 1. lay the whole plant out at full size, in local coords (y up) ----
    items = []      # ("stem", pts, w) | ("leaf", th, poly, fill, spikes) | ("flower", ...)
    tips = []       # (x, y, angle) at the end of every branch

    def add_leaf(th, bx, by, ang, length, ring_fill):
        poly, left, right, dx, dy = _leaf(bx, by, ang, length, length * leaf_wr, shape_k)
        sp = []
        per_side = int(spikes * 4.99)
        if per_side:
            slen = 2.5 + spikes * 3.5
            for edge, sgn in ((left, -1), (right, 1)):
                for j in range(per_side):
                    i = 1 + int((j + 0.5) / per_side * 5)       # edge points 1..5
                    ex, ey = edge[min(i, 5)]
                    # spines point outward and slightly toward the leaf tip
                    sx = sgn * dy * 0.8 + dx * 0.6
                    sy = -sgn * dx * 0.8 + dy * 0.6
                    sp.append((ex, ey, ex + sx * slen, ey + sy * slen))
        items.append(("leaf", th, poly, ring_fill, sp, ang))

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

    # flowers
    n_fl = int(g("flowers") * 6.99)
    n_pet = 5 + int(g("petals") * 3.99)
    fl_ro = 4.5 + g("flower_size") * 9
    fl_fill = 3 if g("flower_shade") < 0.5 else 2
    for k in range(n_fl):
        tx, ty, ta = tips[k % len(tips)]
        # Lean a little with the branch but always grow upwards: on a low or
        # sideways branch the stalk used to point along the ground. Extra
        # flowers on the same tip fan out either side of vertical.
        lean_deg = max(-40.0, min(40.0, ta / _DEG * 0.35))
        fan = (k // len(tips)) * 12 * (1 if k % 2 else -1)
        a = max(-70.0, min(70.0, lean_deg + rng.span(-25, 25) + fan)) * _DEG
        slen = leaf_len * 0.8 + 6 + rng.f() * 22
        ex, ey = tx + math.sin(a) * slen, ty + math.cos(a) * slen
        th = 0.1 + 0.8 * (k / max(1, n_fl))
        items.append(("flower", th, (tx, ty, ex, ey), a, fl_ro, fl_fill, n_pet))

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
        _, th, poly, fill, sp, ang = it[:6]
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
            shift = (ang * 0.6 + sign * 20 * _DEG) * sag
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
            _, th, (tx, ty, ex, ey), a, ro, fill, n_pet = it
            grown = min(1.0, (bloom - th) * 5 + 0.25)
            ex, ey = tx + (ex - tx) * grown, ty + (ey - ty) * grown
            (x1, y1), (x2, y2) = T(tx, ty), T(ex, ey)
            ops.append(("line", x1, y1, x2, y2, max(1.0, 1.5 * s), 1))
            r = ro * grown
            ops.append(("poly", [T(*p) for p in _star(ex, ey, a, n_pet, r, r * 0.5)], fill, 0))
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
