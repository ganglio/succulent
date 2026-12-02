"""Wall-clock seconds from the badge's battery-backed RTC.

Only differences between readings matter to the simulation, so the epoch is
irrelevant, but we need one that is the same on the badge and on a desktop
(MicroPython's time.mktime uses 2000, CPython's 1970, and CPython's is local
time), so the conversion is done by hand.
"""


def days_from_civil(y, m, d):
    """Days since 1970-01-01 for a proleptic Gregorian date."""
    y -= m <= 2
    era = (y if y >= 0 else y - 399) // 400
    yoe = y - era * 400
    doy = (153 * (m + (-3 if m > 2 else 9)) + 2) // 5 + d - 1
    doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
    return era * 146097 + doe - 719468


def to_seconds(dt):
    """(year, month, day, hour, minute, second, ...) -> seconds since 1970."""
    return days_from_civil(dt[0], dt[1], dt[2]) * 86400 + dt[3] * 3600 + dt[4] * 60 + dt[5]


# Earliest time a working clock can show: 2025-01-01 UTC. An RTC that lost power
# restarts years before this.
MIN_EPOCH = days_from_civil(2025, 1, 1) * 86400


def now():
    """Seconds from the badge RTC (`rtc` is a Badgeware global)."""
    return to_seconds(rtc.datetime())


def local_hm(utc_seconds, offset_min):
    """(hour, minute) of day at a fixed UTC offset."""
    t = utc_seconds + offset_min * 60
    return (t // 3600) % 24, (t // 60) % 60


def looks_set():
    """An RTC that was never set reads as a year long before this was written."""
    return now() >= MIN_EPOCH


def sync_ntp(timeout_s=20):
    """Best-effort NTP sync over Wi-Fi. Returns True on success."""
    try:
        import time
        deadline = time.ticks_add(time.ticks_ms(), timeout_s * 1000)
        while not wifi.connect(timeout=timeout_s, retries=1):
            if time.ticks_diff(deadline, time.ticks_ms()) <= 0:
                return False
        rtc.time_from_ntp()
        return True
    except Exception:
        return False
    finally:
        try:
            wifi.disconnect()
        except Exception:
            pass
