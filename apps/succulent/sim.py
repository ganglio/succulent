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
FERT_FACTOR = 4               # while fertilised the plant lives this many times as fast...
FERT_DURATION_S = 2 * 3600    # ...for this many (real) seconds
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
        "died_at": 0,
        "generation": 0,
        "waterings": 0,
        "view": "growing",    # which screen was open: "growing", "info" or "dex"
        "page": 0,            # which page of the info screen was open
        "cursor": 0,          # which Succudex entry (its number) was selected
        "fert_until": 0,      # the clock time the fertiliser runs out (0: none is working)
    }


# ---- loading ----------------------------------------------------------------

_PHASES = (PHASE_NEW, PHASE_GROWING, PHASE_DEAD)
_CAUSES = ("age", "thirst", "drowned")
_VIEWS = ("growing", "info", "dex")
_FLOATS = (("age_h", 1e6), ("bio_h", 1e6), ("dry_h", 1e6), ("drown_h", 1e6), ("water", 1.0))
_INTS = (("planted_at", 1e12), ("last_tick", 1e12), ("died_at", 1e12),
         ("generation", 1e9), ("waterings", 1e9), ("page", 1000), ("cursor", 1e9), ("fert_until", 1e12))


def sanitize(raw):
    """A safe state from whatever was loaded from flash.

    Anything it can't make sense of (wrong types, nonsense numbers, a broken or
    missing seed, an unknown phase) gives a fresh state, as on a first launch,
    rather than an error. Fields a newer version added are filled with their
    defaults, and seeds from older versions are upgraded (see seed.normalize).
    """
    try:
        return _sanitize(raw)
    except Exception:
        return new_state()


def _sanitize(raw):
    if not isinstance(raw, dict) or raw.get("phase") not in _PHASES:
        raise ValueError("unusable state")
    st = new_state()
    if raw["phase"] == PHASE_NEW:
        # nothing is planted, but the Succudex can be open (a plant can be chosen from it)
        st["view"] = "dex" if raw.get("view") == "dex" else "growing"
        st["cursor"] = int(seedlib.number(raw.get("cursor", 0), 0, 1e9)) if st["view"] == "dex" else 0
        return st
    st["phase"] = raw["phase"]
    for key, hi in _FLOATS:
        st[key] = float(seedlib.number(raw.get(key, st[key]), 0, hi))
    for key, hi in _INTS:
        st[key] = int(seedlib.number(raw.get(key, st[key]), 0, hi))
    st["cause"] = raw.get("cause") if raw.get("cause") in _CAUSES else None
    st["view"] = raw.get("view") if raw.get("view") in _VIEWS else "growing"
    st["seed"] = seedlib.normalize(raw.get("seed"))          # raises if unusable
    try:
        st["next_seed"] = None if raw.get("next_seed") is None else seedlib.normalize(raw["next_seed"])
    except Exception:
        st["next_seed"] = None                               # a random one is made when needed
    return st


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

def reset(state):
    """Back to the first-launch state, in place (no plant, no offspring, generation 0)."""
    state.clear()
    state.update(new_state())
    return state


def plant(state, seed, now):
    gen = state.get("generation", 0) + 1
    state.update(new_state())
    state.update(phase=PHASE_GROWING, seed=seedlib.normalize(seed), planted_at=now,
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
    real_h = (now - state["last_tick"]) / 3600.0
    if real_h < 0:
        # The clock is behind where we last left it (reset, or set back). Leave
        # last_tick alone: the plant waits until the clock catches up, rather
        # than later being aged by however far the clock jumps forward.
        return state
    # Fertiliser: while it lasts, an hour of real time is FERT_FACTOR hours in the plant's
    # life (it grows, drinks and ages that much faster). `remaining` counts those hours.
    fert_until = state.get("fert_until", 0)
    boosted_h = 0.0
    if fert_until > state["last_tick"]:
        boosted_h = (min(now, fert_until) - state["last_tick"]) / 3600.0
    remaining = boosted_h * FERT_FACTOR + (real_h - boosted_h)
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
    if fert_until and now >= fert_until:
        state["fert_until"] = 0                          # used up
    return state


def advance(state, now, min_epoch=0):
    """Catch the plant up to the clock, unless the clock can't be trusted.

    `min_epoch` is the earliest time a working clock can show (an RTC that lost
    power restarts in an earlier year). Before that, nothing is known about
    elapsed time, so the plant waits. A plant last updated before that point
    (planted while the clock was unset) is re-based on the first good reading:
    it didn't age, instead of aging by decades.

    Returns True if the state was changed in a way that must be saved even if
    nothing else happens (a re-base). Ordinary catch-up is not worth saving: the
    same result is recomputed from the last save.
    """
    if state["phase"] != PHASE_GROWING or now < min_epoch:
        return False
    if state["last_tick"] < min_epoch:
        state["planted_at"] = state["last_tick"] = now
        return True
    tick(state, now)
    return False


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


def fertiliser_left_s(state, now):
    """Seconds of fertiliser left (0 if none is working, or nothing is growing)."""
    if state["phase"] != PHASE_GROWING:
        return 0
    return max(0, int(state.get("fert_until", 0) - now))


def fertilise(state, now):
    """Fertilise the plant: for the next two hours it lives four times as fast. Not possible
    while a dose is still working. Returns True if it started."""
    if state["phase"] != PHASE_GROWING:
        return False
    tick(state, now)                                     # bring it up to date before the speed changes
    if state["phase"] != PHASE_GROWING or state.get("fert_until", 0) > now:
        return False
    state["fert_until"] = int(now + FERT_DURATION_S)
    return True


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

def growth_curve(x):
    """Share of full size (0..1) after `x` (0..1) of the growth needed to mature.

    Half straight line, half smoothstep: a plant that is already a visible
    sprout on its first day (a plain smoothstep leaves it a speck for two), and
    still eases gently into its full size."""
    return 0.5 * x + 0.5 * x * x * (3 - 2 * x)


def _clamp01(x):
    return 0.0 if x < 0.0 else 1.0 if x > 1.0 else x


def view(state):
    """Inputs for plant.build(): size, droop, bloom, fade (+ status numbers)."""
    sd = state["seed"]
    life = lifespan_h(sd)
    x = _clamp01(state["bio_h"] / (FULL_SIZE_AT * life))
    size = growth_curve(x)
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
