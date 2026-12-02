# Succulent

A simulated succulent for the Pimoroni Badger 2350 (Badgeware firmware, e-ink).
Plant a seed, water it, watch it grow over about a week, and when it dies plant
its offspring or start from a random seed.

## How it works

| File (`apps/succulent/`) | Role |
|---|---|
| `seed.py`  | A seed is a dict of named genes (ints 0-255: branching, height, leaves, spikes, flowers, thirst, tolerance, lifespan, when it starts to fade...) plus a `salt` that fixes the random layout. `mutate()` makes the offspring seed; `normalize()` repairs a saved one. |
| `plant.py` | `build(seed, size, droop, bloom, fade)` -> draw ops. Deterministic: own integer PRNG seeded from the seed, so a plant at 40% is the same plant as at 100%. |
| `sim.py`   | Growth, water and death over a JSON-friendly state dict. Simulated in 15 min steps, so the badge catches up exactly after sleeping. Thirst stunts growth; staying dry or over-watering shortens life. `sanitize()` makes a loaded state safe. |
| `scene.py` | Each screen (welcome, planted, growing, info, dead) as draw ops. |
| `config.py` | Settings: UTC offset for the on-screen clock. |
| `clock.py` | Seconds from the battery-backed RTC; best-effort NTP sync. |
| `__init__.py` | The badge app: load state, catch up, draw, handle buttons, sleep. |

Everything except `clock.now()` and `__init__.py` is plain Python and runs on a desktop.

The badge wakes every minute to redraw, so the top-right corner doubles as a clock (set `UTC_OFFSET_MIN` in `config.py`).

Buttons: **A** water (after a death: plant the offspring), **B** info / back, **C** reset (asks first; **A** confirms, anything else keeps the plant; after a death: plant a random seed).

If the app crashes, the error is shown on the screen instead of failing silently.

## Saved state

The state is one JSON file, `/state/succulent.json` (see `sim.new_state()` for the fields),
and it survives power-off and app updates. It is made to survive them:

- Genes are stored by name, so an update can add or remove genes. A saved seed missing a
  gene gets a default for it, unknown ones are dropped, and the plant's layout comes from
  the stored `salt`, not from the gene list, so existing plants keep their shape.
- Seeds saved by early versions as a plain list are upgraded on load.
- Fields a newer version added get their defaults; out-of-range numbers are clamped.
- Anything unusable (wrong types, a broken seed, an unknown phase, an unreadable file)
  resets to a first launch instead of crashing.
- If the RTC loses power and restarts in an earlier year, the plant waits instead of aging.
  A plant planted while the clock was unset is re-based when real time returns, so it
  doesn't age by decades at once. (Wi-Fi/NTP is only tried when someone presses a button.)
- To spare the flash, the file is only written after a button press, when a loaded state
  had to be repaired, on a re-base, or when the plant dies. Quiet minute wake-ups don't
  save: the next start recomputes the catch-up from the last save and gets the same plant.

## Life cycle

Growth is driven by growth hours, which stall when the water is below 25%. The plant
reaches full size at 65% of its lifespan (`FULL_SIZE_AT` in `sim.py`) and stays that
size until it starts to fade, at 75-90% of its lifespan depending on the seed
(`fade_start` gene). Leaves then sag and bleach to white from the outside in, and the
plant dies when the last one is white. There is no separate "adult" stage: size just
stops at 100%.

## Possible future improvements

- **Adulthood as part of the seed.** Make the age of maturity a gene instead of the fixed
  65%, so some plants mature early and spend a long time as adults while others grow
  almost until they fade. Optionally give the adult stage its own look (more flowers,
  a visible "mature" state).
- **Nicer early life.** A visible sprout on day 1 (today it is a speck for about two
  days), and leaves that fade in as they grow instead of popping in at full size.
- **Flowers on low plants.** On short, rosette-like plants the flowers can stick out
  sideways at ground level instead of rising above the plant.
- **A cleaner launcher icon**, since the 24x24 pot with a rosette is a chunky silhouette.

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
