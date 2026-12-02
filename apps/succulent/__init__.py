"""Succulent: a slow-growing virtual plant (and clock) for the Badger 2350.

The clock drives the screen: after every draw we set an RTC alarm for the start
of the next minute and sleep (the same way the stock Badger clock app does), and
the e-ink is refreshed only when the minute changes or a button is pressed.
Waking restarts this script from the top, so everything the plant is lives in
the saved state (see sim.py): on every start we load it, catch the simulation up
to the RTC and draw one frame. A button wake (or a launch from the menu) also
stays up for a few seconds to take input.

Buttons:  A water (or "plant child" after a death)   B info / back
          C reset (asks first; after a death: plant a random seed)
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
except Exception as e:
    crash_screen(e)

STATE_NAME = "succulent"

# TIME_SCALE > 1 makes the plant live faster (e.g. 2016 = a week in 5 minutes)
# for debugging on the device.
TIME_SCALE = 1

# Wake up on every minute change to redraw (an RTC alarm, like the stock clock
# app). False: sleep until a button is pressed, and the clock goes stale.
WAKE_EVERY_MINUTE = True
AWAKE_AFTER_INPUT_S = 20     # stay up this long after a button press
AWAKE_AFTER_REFRESH_S = 5    # ... and this long after a timed redraw, so buttons
                             # (HOME too: it cannot wake the badge) get a chance
BOOT_WINDOW_MS = 6000        # a wake press is only trusted this soon after boot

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


def advance(state):
    """Catch the plant up to the RTC. True if the state needs saving (a re-base)."""
    return sim.advance(state, clock.now() * TIME_SCALE, clock.MIN_EPOCH * TIME_SCALE)


def local_hm():
    return clock.local_hm(clock.now(), config.UTC_OFFSET_MIN)


def frame_for(state, mode, hm):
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
    return scene.growing(state, hm)


def handle_buttons(state, mode, down):
    """`down(button)` says whether a button was just pressed.
    Returns (new_mode, changed). Mutates state."""
    t = now()
    phase = state["phase"]
    if phase == sim.PHASE_NEW:
        if down(BUTTON_A) or down(BUTTON_B) or down(BUTTON_C):
            if not clock.looks_set():
                clock.sync_ntp()
                t = now()
            sim.plant(state, seedlib.random_seed(), t)
            return "planted", True
    elif phase == sim.PHASE_DEAD:
        if down(BUTTON_A):
            sim.plant_next(state, t, offspring=True)
            return "planted", True
        if down(BUTTON_C):
            sim.plant_next(state, t, offspring=False)
            return "planted", True
    elif mode == "confirm_reset":
        # A really does it; anything else keeps the plant. (Nothing is saved
        # in this mode, so the next wake-up shows the plant again anyway.)
        if down(BUTTON_A):
            sim.reset(state)
            return "growing", True
        if down(BUTTON_B) or down(BUTTON_C):
            return "growing", True
    else:
        if down(BUTTON_A):
            sim.water(state, t)
            return "growing", True
        if down(BUTTON_B):
            return ("growing" if mode == "info" else "info"), True
        if down(BUTTON_C):
            return "confirm_reset", True
    return mode, False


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


def arm_alarm():
    """RTC alarm at the start of the next minute. The RTC has its own crystal,
    so unlike badge.sleep(seconds) it doesn't wake early or late."""
    rtc.set_alarm(seconds=60 - rtc.datetime()[5])


def wake_button():
    """The button whose press woke the badge, or None.

    Waking from sleep is a cold boot, and the firmware only reads which buttons
    are held once it is up. A quick tap is over by then, so the wake reason is
    the only record of it. That reason lasts for the whole boot, so it is only
    trusted shortly after boot; later we were launched from the menu."""
    if time.ticks_ms() > BOOT_WINDOW_MS:
        return None
    try:
        import powman
        return {powman.WAKE_BUTTON_A: BUTTON_A, powman.WAKE_BUTTON_B: BUTTON_B,
                powman.WAKE_BUTTON_C: BUTTON_C}.get(badge.wake_reason())
    except Exception:
        return None


def main():
    rtc.clear_alarm()            # the alarm that woke us, if that's what did
    state, dirty = load()        # dirty: needs saving even if nothing else happens
    phase0 = state["phase"]
    mode = "growing"
    quiet = timed_wake()
    woke = None if quiet else wake_button()
    # Only try Wi-Fi when someone is there: doing it on every minute wake would
    # flatten the battery if the clock stays unset.
    if state["phase"] == sim.PHASE_GROWING and not quiet and not clock.looks_set():
        clock.sync_ntp()
    dirty = advance(state) or dirty

    shown = [None]               # the (hour, minute) currently on the screen

    def show(full=False):
        hm = local_hm()
        set_refresh(full or hm[1] == 0)      # a full refresh on the hour
        draw(frame_for(state, mode, hm))
        shown[0] = hm
        if WAKE_EVERY_MINUTE:
            arm_alarm()

    # A press that woke us counts. Apply it before the first draw, so the screen
    # is refreshed once with the result and not twice.
    if not quiet:
        badge.poll()
        down = lambda b: b == woke or badge.pressed(b) or badge.pressed_to_wake(b)
        mode, pressed = handle_buttons(state, mode, down)
        if pressed:
            save(state)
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
            next_advance = time.ticks_add(time.ticks_ms(), 1000)
        mode, pressed = handle_buttons(state, mode, badge.pressed)
        if pressed:
            save(state)
            dirty = True
            deadline = time.ticks_add(time.ticks_ms(), AWAKE_AFTER_INPUT_S * 1000)
        if pressed or local_hm() != shown[0]:
            show()
        time.sleep_ms(50)

    # Flash wears out, so don't rewrite the file on every quiet minute wake: the
    # next start recomputes the catch-up from the last save and gets the same
    # plant. Save when something happened (a press, a repair, a re-base) or the
    # plant died (its random offspring seed would otherwise be rolled again).
    if dirty or state["phase"] != phase0:
        save(state)
    if not WAKE_EVERY_MINUTE:
        rtc.clear_alarm()
    badge.sleep()    # wakes on the alarm (or a button); the e-ink keeps the last frame


try:
    main()
except Exception as e:
    crash_screen(e)
