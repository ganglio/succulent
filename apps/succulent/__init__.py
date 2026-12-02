"""Succulent: a slow-growing virtual plant (and clock) for the Badger 2350.

The clock drives the screen: after every draw we set an RTC alarm for the start
of the next minute and sleep (the same way the stock Badger clock app does), and
the e-ink is refreshed only when the minute changes or a button is pressed.
Waking restarts this script from the top, so everything the plant is lives in
the saved state (see sim.py): on every start we load it, catch the simulation up
to the RTC and draw one frame. A button wake (or a launch from the menu) also
stays up for a few seconds to take input.

Buttons:  A water (or "plant child" after a death)   B info / back
          C "random seed" after a death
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
AWAKE_AFTER_INPUT_S = 20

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
    state = sim.new_state()
    State.load(STATE_NAME, state)
    if state["phase"] == sim.PHASE_GROWING and not seedlib.is_valid(state["seed"]):
        state = sim.new_state()
    return state


def local_hm():
    return clock.local_hm(clock.now(), config.UTC_OFFSET_MIN)


def frame_for(state, mode, hm):
    if state["phase"] == sim.PHASE_NEW:
        return scene.welcome(hm)
    if state["phase"] == sim.PHASE_DEAD:
        return scene.dead(state, hm)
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
    else:
        if down(BUTTON_A):
            sim.water(state, t)
            return "growing", True
        if down(BUTTON_B):
            return ("growing" if mode == "info" else "info"), True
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


def main():
    rtc.clear_alarm()            # the alarm that woke us, if that's what did
    state = load()
    mode = "growing"
    quiet = timed_wake()
    if state["phase"] == sim.PHASE_GROWING:
        if not clock.looks_set():
            clock.sync_ntp()
        sim.tick(state, now())

    shown = [None]               # the (hour, minute) currently on the screen

    def show(full=False):
        hm = local_hm()
        set_refresh(full or hm[1] == 0)      # a full refresh on the hour
        draw(frame_for(state, mode, hm))
        shown[0] = hm
        if WAKE_EVERY_MINUTE:
            arm_alarm()

    # We don't use run(): it pushes a frame to the screen every loop, and an
    # e-ink refresh is slow and flashes. Poll the buttons ourselves and draw
    # only when the minute changed or a button was pressed.
    show(full=not quiet)

    if not quiet:
        # The press that woke us is still down: count it, once.
        down = lambda b: badge.pressed(b) or badge.pressed_to_wake(b)
        deadline = time.ticks_add(time.ticks_ms(), AWAKE_AFTER_INPUT_S * 1000)
        while time.ticks_diff(deadline, time.ticks_ms()) > 0:
            badge.poll()
            if state["phase"] == sim.PHASE_GROWING:
                sim.tick(state, now())
            new_mode, pressed = handle_buttons(state, mode, down)
            down = badge.pressed
            if pressed:
                mode = new_mode
                save(state)
                deadline = time.ticks_add(time.ticks_ms(), AWAKE_AFTER_INPUT_S * 1000)
            if pressed or local_hm() != shown[0]:
                show()
            time.sleep_ms(50)

    save(state)
    if not WAKE_EVERY_MINUTE:
        rtc.clear_alarm()
    badge.sleep()    # wakes on the alarm (or a button); the e-ink keeps the last frame


try:
    main()
except Exception as e:
    crash_screen(e)
