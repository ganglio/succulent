"""Life of a succulent: growth, water, death.

Pure functions over a JSON-friendly state dict and a clock reading `now`
(seconds, any epoch). The app saves the dict; nothing here touches hardware.

Time is simulated in 15 minute steps from `last_tick` to `now`, so a badge that
slept (or was off) for days catches up exactly as if it had been watching.
"""

import random

import seed as seedlib
from seed import gene

STEP_H = 0.25                 # simulation step, hours
BASE_LIFE_H = 168.0           # a week
WATER_DOSE = 0.45             # one press of "water"
FULL_SIZE_AT = 0.65           # fraction of life (in growth hours) to reach full size

PHASE_NEW = "new"             # nothing planted yet
PHASE_GROWING = "growing"
PHASE_DEAD = "dead"           # died, offspring seed waiting to be planted


def new_state():
    return {
        "phase": PHASE_NEW,
        "seed": None,
        "next_seed": None,
        "planted_at": 0,
        "last_tick": 0,
        "age_h": 0.0,         # real hours lived
        "bio_h": 0.0,         # growth hours (slower when thirsty)
        "water": 0.0,         # 0 dry .. 1 full
        "dry_h": 0.0,         # hours spent at zero water
        "drown_h": 0.0,       # life lost to over-watering
        "cause": None,
        "generation": 0,
        "waterings": 0,
    }


# ---- traits derived from the seed ------------------------------------------

def lifespan_h(seed):
    return BASE_LIFE_H * (0.75 + 0.5 * gene(seed, "lifespan"))      # ~126..210 h


def fade_start(seed):
    """Fraction of its life at which the plant starts to bleach: 0.75 .. 0.90."""
    return 0.75 + 0.15 * gene(seed, "fade_start")


def drain_per_h(seed):
    """Water used per hour: a full tank lasts ~1.2 (thirsty) to ~3.5 days."""
    days = 1.2 + (1.0 - gene(seed, "thirst")) * 2.3
    return 1.0 / (days * 24.0)


def _drought_cost(seed):
    """Hours of life lost per hour spent bone dry."""
    return 2.0 - 1.5 * gene(seed, "tolerance")


def _flood_cost(seed):
    """Hours of life lost per unit of water poured in above full."""
    return 30.0 * (1.2 - 0.8 * gene(seed, "tolerance"))


# ---- actions ---------------------------------------------------------------

def plant(state, seed, now):
    gen = state.get("generation", 0) + 1
    state.update(new_state())
    state.update(phase=PHASE_GROWING, seed=list(seed), planted_at=now,
                 last_tick=now, water=0.7, generation=gen)
    return state


def plant_next(state, now, offspring=True):
    """After a death: plant the offspring seed, or a brand new random one."""
    nxt = state.get("next_seed")
    if not offspring or nxt is None:
        nxt = seedlib.random_seed()
    return plant(state, nxt, now)


def tick(state, now):
    """Advance the simulation to `now`."""
    if state["phase"] != PHASE_GROWING:
        return state
    sd = state["seed"]
    life = lifespan_h(sd)
    drain = drain_per_h(sd)
    cost = _drought_cost(sd)
    remaining = (now - state["last_tick"]) / 3600.0
    if remaining < 0:                      # clock moved backwards: just resync
        state["last_tick"] = now
        return state
    while remaining > 1e-6:
        dt = min(STEP_H, remaining)
        remaining -= dt
        w = state["water"]
        rate = max(0.0, min(1.0, w / 0.25))          # thirsty plants stunt
        state["bio_h"] += dt * rate
        state["age_h"] += dt
        w -= drain * dt
        if w <= 0.0:
            w = 0.0
            state["dry_h"] += dt
        state["water"] = w
        if state["age_h"] + state["dry_h"] * cost + state["drown_h"] >= life:
            _die(state, now)
            break
    state["last_tick"] = now
    return state


def water(state, now):
    """Pour a dose. Returns "ok", "soggy" (too much) or None (nothing growing)."""
    if state["phase"] != PHASE_GROWING:
        return None
    tick(state, now)
    if state["phase"] != PHASE_GROWING:
        return None
    total = state["water"] + WATER_DOSE
    excess = max(0.0, total - 1.0)
    state["water"] = min(1.0, total)
    state["waterings"] += 1
    if excess > 0.0:
        state["drown_h"] += excess * _flood_cost(state["seed"])
        return "soggy"
    return "ok"


def _die(state, now):
    sd = state["seed"]
    cost = _drought_cost(sd)
    lost_dry = state["dry_h"] * cost
    lost_drown = state["drown_h"]
    life = lifespan_h(sd)
    if max(lost_dry, lost_drown) > 0.2 * life:
        state["cause"] = "thirst" if lost_dry >= lost_drown else "drowned"
    else:
        state["cause"] = "age"
    state["phase"] = PHASE_DEAD
    state["next_seed"] = seedlib.mutate(sd)
    state["died_at"] = now


# ---- how it looks ----------------------------------------------------------

def _clamp01(x):
    return 0.0 if x < 0.0 else 1.0 if x > 1.0 else x


def view(state):
    """Inputs for plant.build(): size, droop, bloom, fade (+ status numbers)."""
    sd = state["seed"]
    life = lifespan_h(sd)
    x = _clamp01(state["bio_h"] / (FULL_SIZE_AT * life))
    size = x * x * (3 - 2 * x)
    spent = (state["age_h"] + state["dry_h"] * _drought_cost(sd) + state["drown_h"]) / life
    droop_water = _clamp01((0.2 - state["water"]) / 0.2)
    dead = state["phase"] == PHASE_DEAD
    # the last stretch of life is spent bleaching, outside in; all white = dead
    fade = 1.0 if dead else _clamp01((spent - fade_start(sd)) / (1.0 - fade_start(sd)))
    bloom = _clamp01((spent - 0.45) / 0.25) if size > 0.85 else 0.0
    return {
        "size": size,
        "droop": 0.0 if dead else droop_water,
        "bloom": 0.0 if dead else bloom,
        "fade": fade,
        "dead": dead,
        "water": state["water"],
        "life_left_h": max(0.0, life - state["age_h"]),
    }
