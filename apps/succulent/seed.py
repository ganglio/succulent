"""Seeds: a plant's genome.

A seed is a plain list of ints (0-255), one per gene, in the fixed order of
GENES. Nothing but this list is needed to regrow the same plant, and it
round-trips through JSON, so it can live in the saved state as-is.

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
)

N_GENES = len(GENES)
_INDEX = {name: i for i, name in enumerate(GENES)}


def gene(seed, name):
    """Gene value as a float in 0..1."""
    return seed[_INDEX[name]] / 255.0


def random_seed(rand=random.random):
    return [int(rand() * 256) for _ in range(N_GENES)]


def mutate(seed, strength=0.12, rare=0.08, rand=random.random):
    """An offspring seed: every gene drifts a little, a few get re-rolled."""
    child = []
    for v in seed:
        if rand() < rare:
            v = int(rand() * 256)
        else:
            drift = (rand() + rand() - 1.0) * strength * 255  # triangular noise
            v = int(round(v + drift))
        child.append(max(0, min(255, v)))
    return child


def is_valid(seed):
    return (
        isinstance(seed, (list, tuple))
        and len(seed) == N_GENES
        and all(isinstance(v, int) and 0 <= v <= 255 for v in seed)
    )
