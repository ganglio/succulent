# Succulent

A simulated succulent for the Pimoroni Badger 2350 (Badgeware firmware, e-ink).
Plant a seed, water it, watch it grow over about a week, and when it dies plant
its offspring or start from a random seed.

## How it works

| File (`apps/succulent/`) | Role |
|---|---|
| `seed.py`  | A seed is 17 genes (ints 0-255): branching, height, leaves, spikes, flowers, thirst, tolerance, lifespan, when it starts to fade... `mutate()` makes the offspring seed. |
| `plant.py` | `build(seed, size, droop, bloom, dead)` -> draw ops. Deterministic: own integer PRNG seeded from the seed, so a plant at 40% is the same plant as at 100%. |
| `sim.py`   | Growth, water and death over a JSON-friendly state dict. Simulated in 15 min steps, so the badge catches up exactly after sleeping. Thirst stunts growth; staying dry or over-watering shortens life. |
| `scene.py` | Each screen (welcome, planted, growing, info, dead) as draw ops. |
| `config.py` | Settings: UTC offset for the on-screen clock. |
| `clock.py` | Seconds from the battery-backed RTC; best-effort NTP sync. |
| `__init__.py` | The badge app: load state, catch up, draw, handle buttons, sleep. |

Everything except `clock.now()` and `__init__.py` is plain Python and runs on a desktop.

The badge wakes every minute to redraw, so the top-right corner doubles as a clock (set `UTC_OFFSET_MIN` in `config.py`).

Buttons: **A** water (after a death: plant the offspring), **B** info / back, **C** (after a death: plant a random seed).

## Develop on the desktop

```sh
python3 -m unittest discover -s tests
python3 -m venv .venv && .venv/bin/pip install -r tools/requirements.txt
.venv/bin/python tools/preview.py gallery      # random seeds -> out/gallery.png
.venv/bin/python tools/preview.py growth 3     # one seed at several ages
.venv/bin/python tools/preview.py life 5       # a whole simulated life
.venv/bin/python tools/preview.py screens      # every UI screen
```

## Install on the badge

Double-tap RESET so the `Badger2350` drive appears, copy `apps/succulent/` into
its `apps/` folder, eject. Put Wi-Fi details in `secrets.py` on the drive if you
want NTP time sync (only used when the RTC has never been set).
