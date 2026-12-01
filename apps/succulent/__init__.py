"""Succulent: a slow-growing virtual plant for the Badger 2350.

The badge sleeps almost all the time. Waking restarts this script from the top,
so everything the plant is lives in the saved state (see sim.py) and on every
start we load it, catch the simulation up to the RTC, draw one frame, and go
back to sleep. If a button woke us, we stay up for a while to take input.

Buttons:  A water (or "plant child" after a death)   B info / back
          C "random seed" after a death
"""

import sys
import time

sys.path.insert(0, "/system/apps/succulent")

import clock
import scene
import seed as seedlib
import sim

STATE_NAME = "succulent"

# TIME_SCALE > 1 makes the plant live faster (e.g. 2016 = a week in 5 minutes)
# for debugging on the device.
TIME_SCALE = 1

# Seconds between timed wake-ups to redraw while idle, or None to sleep until a
# button is pressed. UNVERIFIED on hardware: the docs say a wake restarts the
# firmware and, on the default firmware, returns to the app menu, which would
# replace the plant on screen with the menu. Until that is checked, None.
IDLE_REDRAW_S = None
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


def frame_for(state, mode):
    if state["phase"] == sim.PHASE_NEW:
        return scene.welcome()
    if state["phase"] == sim.PHASE_DEAD:
        return scene.dead(state)
    if mode == "planted":
        return scene.seed_planted(state["seed"])
    if mode == "info":
        return scene.info(state)
    return scene.growing(state)


def handle_buttons(state, mode):
    """Returns (new_mode, changed). Mutates state."""
    t = now()
    phase = state["phase"]
    if phase == sim.PHASE_NEW:
        if badge.pressed(BUTTON_A) or badge.pressed(BUTTON_B) or badge.pressed(BUTTON_C):
            if not clock.looks_set():
                clock.sync_ntp()
                t = now()
            sim.plant(state, seedlib.random_seed(), t)
            return "planted", True
    elif phase == sim.PHASE_DEAD:
        if badge.pressed(BUTTON_A):
            sim.plant_next(state, t, offspring=True)
            return "planted", True
        if badge.pressed(BUTTON_C):
            sim.plant_next(state, t, offspring=False)
            return "planted", True
    else:
        if badge.pressed(BUTTON_A):
            sim.water(state, t)
            return "growing", True
        if badge.pressed(BUTTON_B):
            return ("growing" if mode == "info" else "info"), True
    return mode, False


def main():
    state = load()
    mode = "growing"
    if state["phase"] == sim.PHASE_GROWING:
        if not clock.looks_set():
            clock.sync_ntp()
        sim.tick(state, now())

    # We don't use run(): it pushes a frame to the screen every loop, and an
    # e-ink refresh is slow and flashes. Poll the buttons ourselves and draw
    # only when something changed.
    draw(frame_for(state, mode))
    deadline = time.ticks_add(time.ticks_ms(), AWAKE_AFTER_INPUT_S * 1000)
    while time.ticks_diff(deadline, time.ticks_ms()) > 0:
        badge.poll()
        if state["phase"] == sim.PHASE_GROWING:
            sim.tick(state, now())
        new_mode, pressed = handle_buttons(state, mode)
        if pressed:
            mode = new_mode
            save(state)
            draw(frame_for(state, mode))
            deadline = time.ticks_add(time.ticks_ms(), AWAKE_AFTER_INPUT_S * 1000)
        time.sleep_ms(50)

    save(state)
    if state["phase"] == sim.PHASE_GROWING and IDLE_REDRAW_S:
        badge.sleep(max(60, IDLE_REDRAW_S // TIME_SCALE))
    else:
        badge.sleep()    # until a button is pressed; the e-ink keeps the last frame


main()
