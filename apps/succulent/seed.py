"""Seeds: a plant's genome.

A seed is a dict of gene name -> int (0-255), plus a "salt" that fixes the
plant's random layout (where each leaf goes). Names, not positions, so the set
of genes can change between app versions without breaking saved plants:
normalize() fills in any gene a saved seed lacks with a default, and drops
ones that no longer exist.

Pure Python, runs unchanged on CPython and MicroPython.
"""

import random

GENES = (
    "branching",     # how many stems / sub-branches
    "height",        # stem length; ~0 gives a ground-hugging rosette
    "lean",          # how much stems curve to one side
    "leaves",        # number of leaves per stem and per rosette
    "leaf_len",
    "leaf_width",
    "leaf_shape",    # fat at the base (0) .. paddle / spoon shaped (1)
    "spikes",        # spine density along leaf edges
    "flowers",       # how many flowers it can produce
    "flower_size",
    "petals",
    "flower_shade",  # white .. grey petals
    "leaf_shade",    # mid grey .. light grey leaves
    "thirst",        # how fast it uses water
    "tolerance",     # how well it survives drought / over-watering
    "lifespan",      # shorter .. longer lived (around a week on average)
    "fade_start",    # when it starts to bleach: 75% .. 90% of its life
    "form",          # growth form: rosette, paddle, column, trailing, cluster (see plant.form_of)
)

N_GENES = len(GENES)

# What a saved seed gets for a gene it doesn't have yet (e.g. one added by an
# app update). An average plant trait, unless listed here.
DEFAULT_GENE = 128
# A plant saved before the `form` gene existed was a rosette, so it stays one.
GENE_DEFAULTS = {"form": 0}

SALT_MAX = 0x3FFFFFFF        # 30 bits: a small int on every MicroPython build


def gene(seed, name):
    """Gene value as a float in 0..1."""
    return seed[name] / 255.0


def number(v, lo, hi):
    """`v` as a number clamped to lo..hi. ValueError if it isn't a real number."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValueError("not a number")
    if v != v or v in (float("inf"), float("-inf")):
        raise ValueError("not finite")
    return max(lo, min(hi, v))


def _gene_value(v):
    return int(round(number(v, 0, 255)))


def _salt_from(values):
    """A stable salt derived from gene values (FNV-1a), for seeds that have none."""
    h = 2166136261
    for b in values:
        h = ((h ^ b) * 16777619) & 0xFFFFFFFF
    return h & SALT_MAX


def random_seed(rand=random.random):
    seed = {name: int(rand() * 256) for name in GENES}
    seed["salt"] = int(rand() * (SALT_MAX + 1))
    return seed


def mutate(seed, strength=0.12, rare=0.08, rand=random.random):
    """An offspring seed: every gene drifts a little, a few get re-rolled. It keeps
    the parent's layout (salt) so it looks like a relative, unless that gets re-rolled."""
    child = {}
    for name in GENES:
        v = seed[name]
        if rand() < rare:
            v = int(rand() * 256)
        else:
            v = int(round(v + (rand() + rand() - 1.0) * strength * 255))   # triangular noise
        child[name] = max(0, min(255, v))
    child["salt"] = int(rand() * (SALT_MAX + 1)) if rand() < rare else seed["salt"]
    return child


def normalize(seed):
    """A complete, clean seed from whatever was stored. Raises ValueError if it can't be used.

    - a dict: genes it lacks get a default, unknown keys are dropped
    - a list: the format of early versions, genes in GENES order
    """
    if isinstance(seed, (list, tuple)):
        values = [_gene_value(v) for v in seed]
        out = {name: (values[i] if i < len(values) else GENE_DEFAULTS.get(name, DEFAULT_GENE))
               for i, name in enumerate(GENES)}
        out["salt"] = _salt_from(values)
        return out
    if not isinstance(seed, dict):
        raise ValueError("not a seed")
    out = {}
    for name in GENES:
        out[name] = _gene_value(seed[name]) if name in seed else GENE_DEFAULTS.get(name, DEFAULT_GENE)
    if "salt" in seed:
        out["salt"] = int(number(seed["salt"], 0, SALT_MAX))
    else:
        out["salt"] = _salt_from([out[name] for name in GENES])
    return out


def is_valid(seed):
    """True if `seed` is already complete and clean (no repair needed)."""
    try:
        return normalize(seed) == seed
    except ValueError:
        return False
