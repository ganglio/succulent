"""Succulent: a slow-growing virtual plant (and clock) for the Badger 2350.

The badge sleeps between minutes. Waking restarts this script from the top, so
everything the plant is lives in the saved state (see sim.py): on every start we
load it, catch the simulation up to the RTC, draw one frame and sleep until the
next minute. A button wake (or a launch from the menu) also stays up for a few
seconds to take input.

Buttons:  A water (or "plant child" after a death)   B info / back
          C "random seed" after a death
"""

import sys
import time

sys.path.insert(0, "/system/apps/succulent")

import clock
import config
import scene
import seed as seedlib
import sim

STATE_NAME = "succulent"

# TIME_SCALE > 1 makes the plant live faster (e.g. 2016 = a week in 5 minutes)
# for debugging on the device.
TIME_SCALE = 1

# Wake up every minute to redraw (the clock changes, and so does the plant).
# The Badgeware docs show exactly this for a Badger clock, but it is UNVERIFIED
# here: if a timed wake drops back to the app menu instead of restarting this
# app, set it to False (sleeps until a button is pressed; clock then goes stale).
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
            _, s, x, y, size, sh, align = op
            screen.pen = shades[sh]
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


def frame_for(state, mode):
    hm = local_hm()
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


def sleep_to_next_minute():
    badge.sleep(max(1, 60 - rtc.datetime()[5]))


def main():
    state = load()
    mode = "growing"
    quiet = timed_wake()
    if state["phase"] == sim.PHASE_GROWING:
        if not clock.looks_set():
            clock.sync_ntp()
        sim.tick(state, now())

    # We don't use run(): it pushes a frame to the screen every loop, and an
    # e-ink refresh is slow and flashes. Poll the buttons ourselves and draw
    # only when something changed.
    set_refresh(full=not quiet or local_hm()[1] == 0)
    draw(frame_for(state, mode))
    set_refresh(full=False)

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
                draw(frame_for(state, mode))
                deadline = time.ticks_add(time.ticks_ms(), AWAKE_AFTER_INPUT_S * 1000)
            time.sleep_ms(50)

    save(state)
    if WAKE_EVERY_MINUTE:
        sleep_to_next_minute()
    else:
        badge.sleep()    # until a button is pressed; the e-ink keeps the last frame


main()
