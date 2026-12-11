"""Succulent: a slow-growing virtual plant (and clock) for the Badger 2350.

The clock drives the screen: after every draw we set an RTC alarm for the start
of the next minute and sleep (the same way the stock Badger clock app does), and
the e-ink is refreshed only when the minute changes or a button is pressed.
Waking restarts this script from the top, so everything the plant is lives in
the saved state (see sim.py): on every start we load it, catch the simulation up
to the RTC and draw one frame. A button wake (or a launch from the menu) also
stays up for a few seconds to take input.

Buttons:  A care (water or fertilise; plain "water" while fertiliser is working; "plant child" after a
          death)   B info / back, UP/DOWN turn the pages of the info screen
          C reset (asks first; after a death: plant a random seed)
          On the info screen A opens the Succudex (every plant ever grown, newest first: A regrows the
          selected one, C regrows a mutated child, UP/DOWN choose, B goes back); it is
          also B on the welcome and death screens.
"""

import sys
import time

sys.path.insert(0, "/system/apps/succulent")


def crash_screen(exc):
    """No console on the badge, so show what went wrong on the e-ink and stop.
    Press any button to try again."""
    try:
        import io
        buf = io.StringIO()
        sys.print_exception(exc, buf)
        text = "\n".join(buf.getvalue().strip().split("\n")[-7:])
        print(text)
        screen.pen = color.rgb(255, 255, 255)
        screen.clear()
        screen.pen = color.rgb(0, 0, 0)
        screen.font = font.smart
        screen.text("Succulent crashed:", 4, 3)
        screen.text(text, rect(4, 18, 256, 154))
        display.update()
    except Exception:
        pass
    badge.sleep()


# The imports are inside the try too, so a missing file shows up on screen.
try:
    import clock
    import config
    import scene
    import seed as seedlib
    import sim
    import succudex
except Exception as e:
    crash_screen(e)

STATE_NAME = "succulent"

# TIME_SCALE > 1 makes the plant live faster (e.g. 2016 = a week in 5 minutes)
# for debugging on the device.
TIME_SCALE = 1

# Wake up on every minute change to redraw (an RTC alarm, like the stock clock
# app). False: sleep until a button is pressed, and the clock goes stale.
WAKE_EVERY_MINUTE = True
INFO_REFRESH_MIN = 10        # the info page has no clock, so it only needs a refresh now and then
AWAKE_AFTER_INPUT_S = 20     # stay up this long after a button press
AWAKE_AFTER_REFRESH_S = 5    # ... and this long after a timed redraw, so buttons
                             # (HOME too: it cannot wake the badge) get a chance
BOOT_WINDOW_MS = 6000        # the wake-time button snapshot is only trusted this soon after boot

SHADES = None


def _shades():
    global SHADES
    if SHADES is None:
        SHADES = [color.rgb(v, v, v) for v in (0, 85, 170, 255)]
    return SHADES


def now():
    return clock.now() * TIME_SCALE


def draw(ops):
    shades = _shades()
    screen.font = font.smart
    screen.antialias = image.X2
    screen.pen = shades[3]
    screen.clear()
    for op in ops:
        kind = op[0]
        if kind == "poly":
            _, pts, fill, outline = op
            if fill is not None:
                screen.pen = shades[fill]
                screen.shape(shape.custom([vec2(x, y) for x, y in pts]))
            if outline is not None:
                screen.pen = shades[outline]
                screen.shape(shape.custom([vec2(x, y) for x, y in pts]).stroke(1, shape.ALIGN_CENTER | shape.JOIN_ROUND))
        elif kind == "line":
            _, x1, y1, x2, y2, w, sh = op
            screen.pen = shades[sh]
            screen.shape(shape.line(x1, y1, x2, y2, w))
        elif kind == "text":
            _, s, x, y, size, sh, align, valign = op
            screen.pen = shades[sh]
            if valign == "m":
                # let the font's own metrics centre it: lay it out in a band
                # (18 px, as tall as the soil) centred on y
                if align == "c":
                    band = rect(x - 100, y - 9, 200, 18)
                    h = image.CENTER
                elif align == "r":
                    band = rect(0, y - 9, x, 18)
                    h = image.RIGHT
                else:
                    band = rect(x, y - 9, screen.width - x, 18)
                    h = image.LEFT
                screen.text(s, band, size, align=(h, image.MIDDLE))
            else:
                w, _h = screen.measure_text(s, size)
                if align == "c":
                    x -= w / 2
                elif align == "r":
                    x -= w
                screen.text(s, x, y, size)
    display.update()      # push the framebuffer to the e-ink, nothing else


def save(state):
    State.save(STATE_NAME, state)


def load():
    """The saved state, repaired. Never raises: if what is on flash is unusable we
    start over as on a first launch (sim.sanitize) rather than crash.
    Returns (state, repaired): repaired is True if it differs from what was saved."""
    raw = sim.new_state()
    try:
        State.load(STATE_NAME, raw)
    except Exception:
        pass
    state = sim.sanitize(raw)
    return state, state != raw


def load_dex():
    """The Succudex, repaired the same way. Returns (dex, repaired)."""
    raw = succudex.new()
    try:
        State.load(succudex.FILE_NAME, raw)
    except Exception:
        pass
    dex = succudex.sanitize(raw)
    return dex, dex != raw


DEX_DIRTY = [False]              # the Succudex changed and has to be saved
PENDING = {}                     # a regrow that waits for a yes: {"n": entry number, "mutate": bool}
DEX_BACK = ["growing"]           # where B in the Succudex goes back to


def flush_dex(dex):
    if DEX_DIRTY[0]:
        State.save(succudex.FILE_NAME, dex)
        DEX_DIRTY[0] = False


def sync_dex(state, dex):
    """Keep the Succudex in step with the plant (a death, say, is noticed here)."""
    if succudex.sync(dex, state, now()):
        DEX_DIRTY[0] = True


def advance(state):
    """Catch the plant up to the RTC. True if the state needs saving (a re-base)."""
    return sim.advance(state, clock.now() * TIME_SCALE, clock.MIN_EPOCH * TIME_SCALE)


def local_hm():
    return clock.local_hm(clock.now(), config.UTC_OFFSET_MIN)


def frame_for(state, dex, mode, hm):
    if mode == "dex":                                   # the Succudex works in every phase
        return scene.dex_screen(dex, state, hm)
    if mode == "confirm_regrow" and succudex.get(dex, PENDING.get("n")):
        return scene.confirm_regrow(succudex.get(dex, PENDING["n"]), PENDING["mutate"], hm)
    if state["phase"] == sim.PHASE_NEW:
        return scene.welcome(hm)
    if state["phase"] == sim.PHASE_DEAD:
        return scene.dead(state, hm)
    if mode == "confirm_reset":
        return scene.confirm_reset(hm)
    if mode == "planted":
        return scene.seed_planted(state["seed"], hm)
    if mode == "info":
        return scene.info(state, hm)
    if mode == "care":
        return scene.care(state, hm)
    return scene.growing(state, hm, sim.fertiliser_left_s(state, now()))


def open_dex(state, dex, back):
    """Open the Succudex on the plant that is growing (else the newest one)."""
    DEX_BACK[0] = back
    entry = succudex.current(dex)
    state["cursor"] = entry["n"] if entry else 0
    return "dex", True


def regrow_now(state, dex, entry, mutate):
    t = now()
    if not clock.looks_set():
        clock.sync_ntp()
        t = now()
    succudex.regrow(state, dex, entry, mutate, t)
    DEX_DIRTY[0] = True
    return "planted", True


def handle_dex(state, dex, down):
    """The Succudex (newest plant on top): UP/DOWN move up and down the list, A regrows the
    selected plant exactly, C regrows a mutated child of it, B goes back."""
    if down(BUTTON_B):
        return DEX_BACK[0], True
    entries = dex["entries"]
    if not entries:
        return "dex", False
    if down(BUTTON_DOWN) or down(BUTTON_UP):
        state["cursor"] = succudex.step(dex, state["cursor"], 1 if down(BUTTON_DOWN) else -1)
        return "dex", True
    for button, mutate in ((BUTTON_A, False), (BUTTON_C, True)):
        if down(button):
            entry = succudex.get(dex, state["cursor"]) or entries[-1]
            if state["phase"] == sim.PHASE_GROWING:        # a living plant is about to be replaced: ask
                PENDING.clear()
                PENDING.update({"n": entry["n"], "mutate": mutate})
                return "confirm_regrow", True
            return regrow_now(state, dex, entry, mutate)
    return "dex", False


def handle_care(state, down, t):
    """The care screen: A waters, C fertilises, B goes back. Both return to the plant page."""
    if down(BUTTON_A):
        sim.water(state, t)
        return "growing", True
    if down(BUTTON_C):
        sim.fertilise(state, t)
        return "growing", True
    if down(BUTTON_B):
        return "growing", True
    return "care", False


def handle_buttons(state, dex, mode, down):
    """`down(button)` says whether a button was just pressed.
    Returns (new_mode, changed). Mutates state and the Succudex."""
    t = now()
    phase = state["phase"]
    if mode == "dex":
        return handle_dex(state, dex, down)
    if mode == "confirm_regrow":
        entry = succudex.get(dex, PENDING.get("n"))
        if entry is None:
            return "dex", True
        if down(BUTTON_A):
            return regrow_now(state, dex, entry, PENDING["mutate"])
        if down(BUTTON_B) or down(BUTTON_C):
            return "dex", True
        return mode, False
    if mode == "care" and phase == sim.PHASE_GROWING:
        return handle_care(state, down, t)
    if phase == sim.PHASE_NEW:
        if down(BUTTON_B):
            return open_dex(state, dex, "growing")
        if down(BUTTON_A) or down(BUTTON_C):
            if not clock.looks_set():
                clock.sync_ntp()
                t = now()
            succudex.plant_random(state, dex, t)
            DEX_DIRTY[0] = True
            return "planted", True
    elif phase == sim.PHASE_DEAD:
        if down(BUTTON_B):
            return open_dex(state, dex, "growing")
        if down(BUTTON_A):
            succudex.plant_next(state, dex, t, offspring=True)
            DEX_DIRTY[0] = True
            return "planted", True
        if down(BUTTON_C):
            succudex.plant_next(state, dex, t, offspring=False)
            DEX_DIRTY[0] = True
            return "planted", True
    elif mode == "confirm_reset":
        # A really does it; anything else keeps the plant. (Nothing is saved
        # in this mode, so the next wake-up shows the plant again anyway.)
        if down(BUTTON_A):
            succudex.uproot(state, dex)
            DEX_DIRTY[0] = True
            return "growing", True
        if down(BUTTON_B) or down(BUTTON_C):
            return "growing", True
    else:
        if down(BUTTON_A):
            if mode == "info":                              # the info screen's A is the Succudex
                return open_dex(state, dex, "info")
            if sim.fertiliser_left_s(state, t) > 0:         # fertiliser is working: nothing left to choose
                sim.water(state, t)
                return "growing", True
            return "care", True                             # otherwise A opens the care screen
        if down(BUTTON_B):
            return ("growing" if mode == "info" else "info"), True
        if down(BUTTON_C):
            return "confirm_reset", True
        if mode == "info":
            if down(BUTTON_DOWN):
                state["page"] = scene.turn_info_page(state, 1)
                return "info", True
            if down(BUTTON_UP):
                state["page"] = scene.turn_info_page(state, -1)
                return "info", True
    return mode, False


def remember_view(state, mode):
    """Minute wake-ups restart the app, so the page that is open has to live in
    the saved state or the info page would close itself. Only the info screen and the
    Succudex are kept: the questions and the planted splash are meant to be gone by
    the next wake."""
    state["view"] = mode if mode in ("info", "dex") else "growing"
    if mode != "info":
        state["page"] = 0              # the info screen always opens on its first page
    if mode != "dex":
        state["cursor"] = 0            # the Succudex always opens on the current plant


def timed_wake():
    """True if the RTC or sleep timer woke us, i.e. nobody is at the buttons."""
    try:
        import powman
        return badge.wake_reason() in (powman.WAKE_RTC, powman.WAKE_ALARM)
    except Exception:
        return False


def set_refresh(full):
    """Fast refreshes every minute ghost a little; do a full one now and then."""
    try:
        badge.mode(FULL_UPDATE if full else FAST_UPDATE)
    except Exception:
        pass


def has_clock(state, mode):
    """The info pages, the Succudex and the care screen have no clock (nothing on them changes by the minute)."""
    if mode in ("dex", "confirm_regrow", "care"):
        return False
    return not (state["phase"] == sim.PHASE_GROWING and mode == "info")


def arm_alarm(clock_shown):
    """RTC alarm for the next redraw: the start of the next minute if the clock is
    on screen, otherwise a slower refresh of the numbers. The RTC has its own
    crystal, so unlike badge.sleep(seconds) it doesn't wake early or late."""
    if clock_shown:
        rtc.set_alarm(seconds=60 - rtc.datetime()[5])
    else:
        rtc.set_alarm(minutes=INFO_REFRESH_MIN)


def held_at_wake(button):
    """Was `button` held down when the badge woke up?

    The firmware latches the button state once, early in power-up, and that
    snapshot lasts for the whole boot. So it is only meaningful just after a
    wake; if we were launched from the menu later in the same boot it is stale,
    and trusting it would press the button that woke the menu all over again."""
    return time.ticks_ms() < BOOT_WINDOW_MS and badge.pressed_to_wake(button)


def main():
    rtc.clear_alarm()            # the alarm that woke us, if that's what did
    state, dirty = load()        # dirty: needs saving even if nothing else happens
    dex, repaired = load_dex()
    DEX_DIRTY[0] = repaired
    phase0 = state["phase"]
    mode = state["view"]
    quiet = timed_wake()
    # Only try Wi-Fi when someone is there: doing it on every minute wake would
    # flatten the battery if the clock stays unset.
    if state["phase"] == sim.PHASE_GROWING and not quiet and not clock.looks_set():
        clock.sync_ntp()
    dirty = advance(state) or dirty
    sync_dex(state, dex)          # notices a death (or a first run after an update), and a missing entry

    shown = [None]               # the (hour, minute) currently on the screen

    def show(full=False):
        hm = local_hm()
        set_refresh(full or hm[1] == 0)      # a full refresh on the hour
        draw(frame_for(state, dex, mode, hm))
        shown[0] = hm
        if WAKE_EVERY_MINUTE:
            arm_alarm(has_clock(state, mode))

    # A press that woke us counts. Apply it before the first draw, so the screen
    # is refreshed once with the result and not twice.
    if not quiet:
        badge.poll()
        down = lambda b: badge.pressed(b) or held_at_wake(b)
        mode, pressed = handle_buttons(state, dex, mode, down)
        if pressed:
            remember_view(state, mode)
            sync_dex(state, dex)
            save(state)
            flush_dex(dex)
            dirty = True
    show(full=not quiet)

    # We don't use run(): it pushes a frame to the screen every loop, and an
    # e-ink refresh is slow and flashes. Poll the buttons ourselves and draw
    # only when the minute changed or a button was pressed.
    window = AWAKE_AFTER_REFRESH_S if quiet else AWAKE_AFTER_INPUT_S
    deadline = time.ticks_add(time.ticks_ms(), window * 1000)
    next_advance = time.ticks_add(time.ticks_ms(), 1000)
    while time.ticks_diff(deadline, time.ticks_ms()) > 0:
        badge.poll()
        if time.ticks_diff(time.ticks_ms(), next_advance) >= 0:
            # once a second is plenty (it notices a death); many tiny steps
            # would only add float32 rounding noise
            dirty = advance(state) or dirty
            sync_dex(state, dex)
            next_advance = time.ticks_add(time.ticks_ms(), 1000)
        mode, pressed = handle_buttons(state, dex, mode, badge.pressed)
        if pressed:
            remember_view(state, mode)
            sync_dex(state, dex)
            save(state)
            flush_dex(dex)
            dirty = True
            deadline = time.ticks_add(time.ticks_ms(), AWAKE_AFTER_INPUT_S * 1000)
        if pressed or (has_clock(state, mode) and local_hm() != shown[0]):
            show()
        time.sleep_ms(50)

    # Flash wears out, so don't rewrite the file on every quiet minute wake: the
    # next start recomputes the catch-up from the last save and gets the same
    # plant. Save when something happened (a press, a repair, a re-base) or the
    # plant died (its random offspring seed would otherwise be rolled again).
    if dirty or state["phase"] != phase0:
        save(state)
    flush_dex(dex)               # only if it changed: a death, a plant, a repair
    if not WAKE_EVERY_MINUTE:
        rtc.clear_alarm()
    badge.sleep()    # wakes on the alarm (or a button); the e-ink keeps the last frame


try:
    main()
except Exception as e:
    crash_screen(e)
