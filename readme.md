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
| `scene.py` | Each screen (welcome, planted, growing, info, dead, the Succudex) as draw ops. |
| `succudex.py` | The Succudex: every plant ever grown, kept in its own file, with the logic to record, regrow and repair it. |
| `config.py` | Settings: UTC offset for the on-screen clock. |
| `clock.py` | Seconds from the battery-backed RTC; best-effort NTP sync. |
| `__init__.py` | The badge app: load state, catch up, draw, handle buttons, sleep. |
| `icon.png` | The 24x24 launcher icon: a rosette of plump petals in a shaded pot, in the screen's four shades. Drawn by `tools/make_icon.py`. |

Everything except `clock.now()` and `__init__.py` is plain Python and runs on a desktop.

The badge wakes every minute to redraw, so the top-right corner doubles as a clock (set `UTC_OFFSET_MIN` in `config.py`).

Buttons: **A** care (opens the care screen, see below; after a death: plant the offspring), **B** info / back (the info page stays open until you leave it; it has no clock and refreshes every 10 minutes, set by `INFO_REFRESH_MIN`), **UP / DOWN** turn the pages of the info screen (the plant's numbers, then the genes in groups; dots show which page you are on, grey for this one and white for the others, and the arrows by them mark the two buttons), **C** reset (asks first; **A** confirms, anything else keeps the plant; after a death: plant a random seed). On the info screen **A** opens the Succudex; it is also **B** on the welcome and death screens.

If the app crashes, the error is shown on the screen instead of failing silently.

## Care and fertiliser

**A** on the plant page opens the care screen, with two options:

- **A, water:** a drink for the plant, +45% water, as before.
- **C, fertilise:** for the next **two hours** the plant lives **four times as fast**. It grows, drinks
  and ages at four times the speed, so two real hours are eight hours of its life and it will live six
  hours less in real time (a week-long plant dies six hours sooner for each dose). **B** goes back.

While the fertiliser is working the plant page shows a small sack icon with `4x` and the time left,
and **A** is plain "water" again, so a second dose cannot be given until the first has worn off. It is
simulated in the plant's own clock (`FERT_FACTOR` and `FERT_DURATION_S` in `sim.py`): the plant's state
holds when the dose runs out (`fert_until`), and catching up after a sleep counts the hours before that
moment at four times and the rest at the normal speed, so it comes out the same however the badge slept.

## The Succudex

Every plant you plant is added to the Succudex, a list with a small snapshot of each one, its number,
form and how it ended (lived N days, died of thirst, drowned, uprooted, or growing now), and a note
if it is a mutated child of another plant or has been grown more than once. Open it from the info
screen (**A**), or with **B** on the welcome and death screens.

- The newest plant is on top. **UP / DOWN** move the selection up (newer) and down (older), three plants a
  page, wrapping round, and **B** goes back. It opens on the plant that is growing, at the top.
- **A** regrows the selected plant exactly: the same genes, form and layout, so it is the same plant.
- **C** regrows a mutated child of it, which is a new entry that remembers its parent.
- If a plant is growing, either asks "Replace plant?" first; the old one is recorded as uprooted.

Nothing visual is stored: a snapshot is the plant drawn again from its seed, as an adult and without the
fine detail (spines, ribs), scaled into a small box. The Succudex lives in `/state/succudex.json`, apart
from the plant's state, and holds up to 60 plants (about 25 KB, six flash blocks); beyond that the oldest
finished ones are dropped, never the one that is growing. Because the newest is on top, that happens at
the bottom of the list, out of sight, and the plants above never shift. It is only written when a plant is planted or
ends. It is kept in step with the plant on every start (a death noticed during sleep is recorded then),
and a damaged file loses only the entries that can't be read. Plants from before the Succudex existed
are not in it: it starts with the plant that is growing when you update.

## Saved state

The state is one JSON file, `/state/succulent.json` (see `sim.new_state()` for the fields),
and it survives power-off and app updates. It is made to survive them:

- Genes are stored by name, so an update can add or remove genes. A saved seed missing a
  gene gets a default for it, unknown ones are dropped, and the plant's layout comes from
  the stored `salt`, not from the gene list, so existing plants keep their shape.
- Seeds saved by early versions as a plain list are upgraded on load, and so is a form
  saved as a 0-255 number (it becomes the name of the form that number stood for). A seed
  with no form at all, from before forms existed, is a rosette, and a form name this version
  doesn't know (from a newer one) also becomes a rosette.
- Fields a newer version added get their defaults; out-of-range numbers are clamped.
- Anything unusable (wrong types, a broken seed, an unknown phase, an unreadable file)
  resets to a first launch instead of crashing.
- If the RTC loses power and restarts in an earlier year, the plant waits instead of aging.
  A plant planted while the clock was unset is re-based when real time returns, so it
  doesn't age by decades at once. (Wi-Fi/NTP is only tried when someone presses a button.)
- To spare the flash, the file is only written after a button press, when a loaded state
  had to be repaired, on a re-base, or when the plant dies. Quiet minute wake-ups don't
  save: the next start recomputes the catch-up from the last save and gets the same plant.

## Anatomy of a plant

How `plant.build()` lays out a plant of the rosette form (the other forms are below). Everything is generated at full size
and then scaled and revealed as the plant grows (see the life cycle below).

```mermaid
flowchart TD
    seed(["Seed<br/>17 genes + form + salt"]) --> plant["Plant"]

    plant --> stems["1-4 main stems<br/>genes: branching, height, lean"]
    plant --> flowers["0-6 flowers<br/>genes: flowers, flower_size, petals, flower_shade"]

    stems --> stem["Each stem<br/>5 gently curved segments"]
    stem --> sideleaves["Leaves along the stem<br/>alternating sides, shorter towards the tip<br/>gene: leaves"]
    stem --> sub["0-2 sub-branches<br/>main stems only, when branching is above 0.35"]
    stem --> rosette["Rosette on the tip<br/>gene: leaves"]
    sub -->|"same structure, shorter,<br/>no further branching"| stem

    rosette --> ring1["Outer ring<br/>45% of the leaves, spread wide"]
    rosette --> ring2["Middle ring<br/>35%, more upright"]
    rosette --> ring3["Inner ring<br/>the rest, nearly vertical"]

    sideleaves --> leaf
    ring1 --> leaf
    ring2 --> leaf
    ring3 --> leaf
    leaf["Leaf<br/>a polygon: width profile set by leaf_shape,<br/>size by leaf_len and leaf_width, grey by leaf_shade<br/>plus 0-4 spikes per side (gene: spikes)"]

    rosette -.->|"flowers sit on branch tips<br/>on a stalk longer than the leaves"| flowers
    flowers --> flower["Flower<br/>a star of 5-8 petals<br/>with a dark centre"]
```

Genes that don't change how a plant looks but how it lives: `thirst` (how fast it uses
water), `tolerance` (drought and over-watering), `lifespan` and `fade_start`.

### Growth forms

A seed's `form` picks one of five forms, and everything else in the seed then shapes that
form. The form is a category, not a quantity, so it is stored by name (`"column"`), apart
from the 17 genes that are numbers from 0 to 255. A random seed is equally likely to be any
of the five forms (20% each). A child keeps its parent's form about nine times in ten;
otherwise it gets a random one of the five (`FORM_CHANGE` in `seed.py`).

| Form | Looks like | What the genes do |
|---|---|---|
| rosette | stems with leaves along them and a rosette of leaves on every tip | `height` stem length, `branching` stems and sub-branches, `leaves` leaf count, `leaf_len`, `leaf_width` and `leaf_shape` the leaf (from sharp and narrow to a blunt spoon) |
| paddle | flat pads growing out of the edges of other pads, like a prickly pear; the first pad always splits in two | `height` how many generations of pads, `branching` pads per pad further out (1-2), `leaf_len` pad size, `leaf_width` how round, `leaf_shape` round to egg-shaped |
| column | a ribbed upright column with up to two arms, like a saguaro | `height`, `leaf_width` thickness, `leaf_shape` straight or a bulging barrel, `leaves` 3, 5 or 7 ribs, `branching` arms (0-2), `lean` tilts the whole plant (up to about 16 degrees) |
| trailing | strands of pearls rising out of the soil and arching over like a fountain | `branching` strands (3-9), `height` how high they arch, `leaf_len` how far they reach, `leaf_width` bead size, `lean` which way they favour |
| cluster | a tight clump of plump pebbles with a pale window on top, like living stones | `leaves` how many (4-12), `branching` how spread out, `leaf_len` and `height` pebble size, `leaf_width` how round |

All forms share `spikes` (spines), `leaf_shade` and the flower genes (`flowers`, `flower_size`,
`petals`, `flower_shade`). The flowers are drawn to suit the form: a notched star on rosettes, paddles
and columns (`petals` from 4 broad petals to 12 narrow ones); a pompom on trailing plants, a cloud of
small white balls on a thin stalk like the puffs of a string of pearls (7 to 11 balls); and a fan of
broad petals opening straight from the cleft on clusters, like living stones (5 to 9 petals). Whatever a form draws grows in,
sways when thirsty and bleaches from the outside in like a leaf does.

### From seed and time to pixels

```mermaid
flowchart LR
    seed(["Seed"]) --> build
    state["Saved state<br/>age, growth hours, water"] --> view["sim.view()"]
    view -->|"size, droop, bloom, fade"| build["plant.build()"]
    build -->|"draw ops: polygons and lines"| scene["scene.py<br/>adds soil, bar, text, clock"]
    scene --> badge["Badge: vector shapes on the e-ink"]
    scene --> preview["Desktop: Pillow PNG"]
```

| Input | Driven by | Effect on the drawing |
|---|---|---|
| `size` | growth hours (stall when thirsty), through the growth curve | scales the whole plant; each leaf and sub-branch grows in over a short stretch once `size` passes its threshold |
| `droop` | low water | every leaf sags outward and down |
| `bloom` | share of life spent | flowers open one by one |
| `fade` | share of life spent, after `fade_start` | leaves sag and bleach to white from the outside in, flowers drop; fully white at death |

## Life cycle

Growth is driven by growth hours, which stall when the water is below 25%. The plant
reaches full size at 65% of its lifespan (`FULL_SIZE_AT` in `sim.py`), along a curve that
is half straight line and half smoothstep (`growth_curve`), so it is already a small
sprout on day one and eases into its full size. Each leaf grows in over a short stretch
of growth instead of appearing at full size. It stays that size until it starts to fade,
at 75-90% of its lifespan depending on the seed (`fade_start` gene). Leaves then sag and bleach to white from the outside in, and the
plant dies when the last one is white. There is no separate "adult" stage: size just
stops at 100%.

## Backlog

### To do

- [ ] Support plant colors for Tufty
- [ ] Figure out how to support Blinky
- [ ] Check the "Gone to seed" title doesn't touch the clock on the real font
- [ ] Adulthood as part of the seed: make the age of maturity a gene instead of the fixed 65% of life, optionally with its own adult look (more flowers, a visible "mature" state)
- [ ] A fake-badge test harness that runs the real `__init__.py` through scripted wake, button and crash scenarios on the desktop (and perhaps the same run on the real MicroPython interpreter)

### Done

- [x] ~~First launch: "press a button to plant your seed", and a seed shown planted in the soil~~
- [x] ~~Seeds as a set of randomised genes (branching, height, leaves, spikes, flowers, thirst...)~~
- [x] ~~Deterministic plant generator: the same seed and age always give the same plant, and it grows continuously from a sprout to full size~~
- [x] ~~Life cycle of about a week: growth, flowering, then fading~~
- [x] ~~Watering with a water level that drains at a rate set by the seed; thirst stunts growth, drought and over-watering shorten life~~
- [x] ~~The plant bleaches from the outside in and dies when every leaf is white; the start of the fade is a gene (75-90% of life)~~
- [x] ~~On death, plant the offspring (a mutated seed) or a random one~~
- [x] ~~Clock in the top-right corner, with a configurable UTC offset~~
- [x] ~~Time from the battery-backed RTC, with a Wi-Fi/NTP sync when the clock isn't set~~
- [x] ~~Screen refreshed by an RTC alarm on each minute change, so the clock drives the redraw~~
- [x] ~~Button labels centred in the soil, and a watering can icon next to the water bar~~
- [x] ~~Info page: stays open across wake-ups, has no clock, and refreshes every 10 minutes~~
- [x] ~~Reset button (C) with a confirmation, back to the first-launch screen~~
- [x] ~~Seeds saved as named genes with a layout salt, so app updates don't break or reshuffle existing plants~~
- [x] ~~Resilient saved state: repaired on load, and reset to a first launch if it is unusable~~
- [x] ~~Guard against a reset RTC, and no flash writes on quiet minute wake-ups~~
- [x] ~~Errors shown on the e-ink screen instead of failing silently~~
- [x] ~~Buttons: a tap that wakes the badge counts, without replaying a stale press when launched from the menu~~
- [x] ~~Launcher icon redrawn in the screen's four shades~~
- [x] ~~Desktop tools: preview renders, life-cycle frames and GIF, plant variety sheets, and unit tests~~
- [x] ~~Readme with plant anatomy diagrams and install steps~~
- [x] ~~Check everything on the real Badger: the per-minute RTC alarm wake, the 10-minute info refresh, button wake handling, the new labels and clock layout on the real font~~
- [x] ~~Nicer early life: a visible sprout on the first day, and leaves and branches grow in instead of popping in at full size~~
- [x] ~~Flowers always rise above the plant, including on low plants~~
- [x] ~~More plant variety: a `form` gene with five growth forms (rosette, paddle, column, trailing, cluster), and clearly visible `leaf_shape` and `petals`~~
- [x] ~~Info screen in pages (UP / DOWN, with dots for the current page): the plant's numbers, then every gene grouped as shape, leaves, flowers and life~~
- [x] ~~The growth form stored as a category (by name) instead of a 0-255 number: a child keeps its parent's form about nine times in ten and otherwise gets a random one of the five; saved numeric forms are converted, so existing plants keep their form~~
- [x] ~~Flowers that suit the form: pompoms on trailing plants and a daisy-like fan from the cleft on clusters~~
- [x] ~~The Succudex: every plant ever grown, with a snapshot, that can be regrown exactly or as a mutated child~~
- [x] ~~A care screen on A with water and fertilise: fertiliser makes the plant live four times as fast for two hours, shows an icon with the time left, and cannot be repeated while it works~~

## Develop on the desktop

```sh
python3 -m unittest discover -s tests
python3 -m venv .venv && .venv/bin/pip install -r tools/requirements.txt
.venv/bin/python tools/preview.py gallery      # random seeds -> out/gallery.png
.venv/bin/python tools/preview.py growth 3     # one seed at several ages
.venv/bin/python tools/preview.py life 5       # a whole simulated life
.venv/bin/python tools/preview.py screens      # every UI screen
.venv/bin/python tools/preview.py frames 33    # a whole life every 15 min: PNGs, GIF, contact sheets
.venv/bin/python tools/preview.py variety      # adult plants: random seeds and one-gene sweeps
.venv/bin/python tools/preview.py forms        # the five growth forms, six plants each
.venv/bin/python tools/preview.py formgrowth   # one plant per form: sprout, adult, fading
.venv/bin/python tools/preview.py infopages    # every page of the info screen
.venv/bin/python tools/preview.py succudex     # the Succudex list and its replace question
.venv/bin/python tools/preview.py care         # the plant page, the care screen and the fertilised plant page
.venv/bin/python tools/preview.py early        # the first days of three plants
.venv/bin/python tools/preview.py lowflowers   # low, flowering plants
.venv/bin/python tools/make_icon.py            # redraw apps/succulent/icon.png (+ a big preview in out/)
```

## Install on the Badger

1. Double-tap RESET so the `Badger2350` drive appears.
2. Copy the `apps/succulent/` folder into the drive's `apps/` folder.
3. While the drive is still mounted, set up what you need:
   - **Time zone:** the clock shows UTC unless you set `UTC_OFFSET_MIN` in
     `apps/succulent/config.py` (for example `60` for CET).
   - **Wi-Fi, for automatic time sync (optional):** put your details in the `secrets.py`
     on the drive:

     ```python
     WIFI_SSID = "your network"
     WIFI_PASSWORD = "your password"
     ```

     It's only used to fetch the time over NTP, when the Badger's clock isn't set (for
     example after the battery went flat), and only when you press a button.
4. Eject the drive. The Badger reboots into its menu, and the app is there.
