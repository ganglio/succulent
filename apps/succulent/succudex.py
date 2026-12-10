"""The Succudex: every plant that has ever been planted, so it can be looked at
again and regrown (exactly, or as a mutated child).

A dex is a dict that is saved in its own file, apart from the plant's state:

    {"entries": [entry, ...], "next": the number the next plant will get}
    entry = {"n": serial number, "seed": the seed, "born": when it was first planted,
             "times": how often it has been grown, "parent": the number of the plant
             it is a mutated child of (or None),
             "end": None while it grows, else {"age_h": hours lived or None, "cause": ...}}

Nothing visual is stored: a plant is drawn again from its seed whenever it is shown.
`sync` keeps the dex in step with the plant that is actually growing, so a crash or a
lost save between the two files heals itself on the next start.

Pure Python, no hardware.
"""

import random

import seed as seedlib
import sim

MAX_ENTRIES = 60              # about 25 KB; the oldest finished plants are dropped beyond this
FILE_NAME = "succudex"        # the name it is saved under (/state/succudex.json)
UPROOTED = "uprooted"
_CAUSES = ("age", "thirst", "drowned", UPROOTED)


def new():
    return {"entries": [], "next": 1}


# ---- looking things up -----------------------------------------------------

def find(dex, seed):
    """The entry for exactly this seed (genes, form and layout), or None."""
    for e in dex["entries"]:
        if e["seed"] == seed:
            return e
    return None


def get(dex, n):
    for e in dex["entries"]:
        if e["n"] == n:
            return e
    return None


def newest_first(dex):
    """The entries in the order the list shows them: the newest plant on top. (They are stored oldest
    first; showing the newest first means that when the dex is full and drops its oldest plant, that
    happens out of sight at the bottom, not at the top.)"""
    return list(reversed(dex["entries"]))


def position(dex, n):
    """Where entry number `n` sits in the list (0 is the top, the newest); the top if there is no such number."""
    for i, e in enumerate(newest_first(dex)):
        if e["n"] == n:
            return i
    return 0


def step(dex, n, direction):
    """The number of the entry `direction` places down the list from entry `n` (+1 is one down, to an
    older plant; -1 is one up, to a newer one), wrapping round."""
    shown = newest_first(dex)
    if not shown:
        return 0
    return shown[(position(dex, n) + direction) % len(shown)]["n"]


def current(dex):
    """The entry that is growing now, else the newest one, else None."""
    growing = [e for e in dex["entries"] if e["end"] is None]
    if growing:
        return growing[-1]
    return dex["entries"][-1] if dex["entries"] else None


# ---- recording --------------------------------------------------------------

def _trim(dex):
    """Keep at most MAX_ENTRIES: drop the oldest finished plants, never a growing one."""
    entries = dex["entries"]
    i = 0
    while len(entries) > MAX_ENTRIES and i < len(entries):
        if entries[i]["end"] is not None:
            del entries[i]
        else:
            i += 1


def record(dex, seed, now, parent=None):
    """A plant with this seed has just been planted. A new seed gets the next number;
    one that is already in the dex is counted as grown once more."""
    e = find(dex, seed)
    if e is not None:
        e["times"] += 1
        e["end"] = None
        return e
    e = {"n": dex["next"], "seed": dict(seed), "born": int(now), "times": 1, "parent": parent, "end": None}
    dex["next"] += 1
    dex["entries"].append(e)
    _trim(dex)
    return e


def finish(dex, seed, age_h, cause):
    """The plant with this seed has ended (died, or was uprooted). True if that changed anything."""
    e = find(dex, seed)
    if e is None or e["end"] is not None:
        return False
    e["end"] = {"age_h": None if age_h is None else round(float(age_h), 1),
                "cause": cause if cause in _CAUSES else "age"}
    return True


def sync(dex, state, now):
    """Bring the dex in line with the plant's state. True if the dex changed.

    - a growing plant has an entry that is open (a new one, or a regrown one reopened)
    - a dead plant's entry is closed with how it ended
    - anything else that claims to be growing was uprooted, as there is only ever one plant
    """
    changed = False
    keep = None
    if state["phase"] == sim.PHASE_GROWING:
        keep = find(dex, state["seed"])
        if keep is None:
            keep = record(dex, state["seed"], state["planted_at"] or now)
            changed = True
        elif keep["end"] is not None:
            keep["end"] = None
            keep["times"] += 1
            changed = True
    elif state["phase"] == sim.PHASE_DEAD:
        if find(dex, state["seed"]) is None:
            record(dex, state["seed"], state["planted_at"] or now)
            changed = True
        if finish(dex, state["seed"], state["age_h"], state["cause"] or "age"):
            changed = True
    for e in dex["entries"]:
        if e["end"] is None and e is not keep:
            e["end"] = {"age_h": None, "cause": UPROOTED}
            changed = True
    return changed


# ---- the ways a plant gets planted (each keeps the dex up to date) ------------------

def plant_random(state, dex, now, rand=random.random):
    sim.plant(state, seedlib.random_seed(rand), now)
    return record(dex, state["seed"], now)


def plant_next(state, dex, now, offspring=True):
    """After a death: plant the offspring (a mutated child of the plant that died) or a new random seed."""
    old = find(dex, state["seed"]) if state.get("seed") else None
    child = offspring and state.get("next_seed") is not None
    sim.plant_next(state, now, offspring=offspring)
    return record(dex, state["seed"], now, parent=old["n"] if (old and child) else None)


def regrow(state, dex, entry, mutate, now, rand=random.random):
    """Plant this entry's seed again (an exact replica, same layout) or a mutated child of it.
    A plant that is still growing is uprooted first."""
    if state["phase"] == sim.PHASE_GROWING:
        finish(dex, state["seed"], state["age_h"], UPROOTED)
    seed = seedlib.mutate(entry["seed"], rand=rand) if mutate else dict(entry["seed"])
    sim.plant(state, seed, now)
    return record(dex, state["seed"], now, parent=entry["n"] if mutate else None)


def uproot(state, dex):
    """Throw the plant away and go back to the first-launch state (the dex keeps its entry)."""
    if state["phase"] == sim.PHASE_GROWING:
        finish(dex, state["seed"], state["age_h"], UPROOTED)
    sim.reset(state)


# ---- loading ----------------------------------------------------------------

def sanitize(raw):
    """A safe dex from whatever was loaded. Entries that can't be understood are dropped
    and the rest kept; if the whole thing is unusable the dex starts empty."""
    try:
        return _sanitize(raw)
    except Exception:
        return new()


def _entry(item):
    if not isinstance(item, dict):
        raise ValueError("not an entry")
    end = item.get("end")
    if end is not None:
        if not isinstance(end, dict):
            raise ValueError("bad end")
        age = end.get("age_h")
        end = {"age_h": None if age is None else round(float(seedlib.number(age, 0, 1e6)), 1),
               "cause": end.get("cause") if end.get("cause") in _CAUSES else "age"}
    parent = item.get("parent")
    return {"n": int(seedlib.number(item["n"], 1, 1e9)),
            "seed": seedlib.normalize(item["seed"]),
            "born": int(seedlib.number(item.get("born", 0), 0, 1e12)),
            "times": int(seedlib.number(item.get("times", 1), 1, 1e6)),
            "parent": None if parent is None else int(seedlib.number(parent, 1, 1e9)),
            "end": end}


def _sanitize(raw):
    if not isinstance(raw, dict) or not isinstance(raw.get("entries"), list):
        raise ValueError("unusable dex")
    entries, seen = [], set()
    for item in raw["entries"][:200]:
        try:
            e = _entry(item)
        except Exception:
            continue
        if e["n"] not in seen:
            seen.add(e["n"])
            entries.append(e)
    entries.sort(key=lambda e: e["n"])
    dex = {"entries": entries, "next": 1}
    top = max([e["n"] for e in entries] + [0])
    try:
        dex["next"] = int(seedlib.number(raw.get("next", 1), 1, 1e9))
    except Exception:
        pass
    dex["next"] = max(dex["next"], top + 1)
    _trim(dex)
    return dex
