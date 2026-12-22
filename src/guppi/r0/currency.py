"""Receipt-time currency and host-sleep detection (spec 4.1).  Injected clocks only; no wall clock in tests."""
from __future__ import annotations

from datetime import datetime, timedelta

from . import defaults as D

SLEEP_JUMP = timedelta(seconds=60)
POST_WAKE_FOR = timedelta(minutes=6)


def is_current(last_receipt: datetime | None, now: datetime, slept_at: datetime | None) -> bool:
    if last_receipt is None:
        return False
    try:
        if now < last_receipt:
            return False
        if now - last_receipt > D.CURRENT_FOR:
            return False
        if slept_at is not None and last_receipt < slept_at:
            return False
    except TypeError:   # a timezone-naive time mixed with aware ones cannot be compared: not current (fail closed)
        return False
    return True


def sleep_between(samples: list[tuple[datetime, float]]) -> datetime | None:
    """Return the wall time of the latest sample after a sleep jump, or None.

    A sleep is a wall-clock advance of ``SLEEP_JUMP`` or more beyond the monotonic clock
    between two consecutive samples.  ASSUMPTION (spec 4.1): the monotonic clock does not
    advance during host sleep.
    """
    if len(samples) < 2:
        return None
    woke = None
    for (w0, m0), (w1, m1) in zip(samples, samples[1:]):
        try:
            wall = w1 - w0
            mono = timedelta(seconds=m1 - m0)
            jumped = wall - mono >= SLEEP_JUMP
        except (TypeError, ValueError, OverflowError):   # naive/aware mix, NaN or infinite monotonic: not comparable
            continue
        if jumped:
            woke = w1
    return woke


def _naive(when: datetime) -> bool:
    try:
        return when.tzinfo is None or when.utcoffset() is None
    except AttributeError:
        return False


def restart_wake(last_wall: datetime, last_mono: float | None, now: datetime, mono_now: float) -> datetime | None:
    """Across a restart, the cut-off before which a reading may predate a host sleep, or None if there was none.

    The decision uses wall-clock times (the last sample and each reading), not how long the process was down:

    - Same boot (monotonic moved forward): sleep = wall gap minus monotonic gap.  Under ``SLEEP_JUMP`` there
      was no sleep, however long the adapter was not running.
    - Monotonic unknown (no saved value, or it went backwards after a reboot): the sleep may be as short as
      ``SLEEP_JUMP``.
    - A sleep of length S that ended by ``now`` cannot follow a reading younger than S, and every reading up to
      the last sample came before it.  So readings at or before ``max(now - S, last_wall)`` are not current.
    """
    try:
        gap = now - last_wall
    except TypeError:   # a naive saved wall time cannot be compared with the aware clock
        if _naive(last_wall) and not _naive(now):
            # Unreadable sleep evidence: assume the shortest sleep (the unknown-monotonic rule), so a reading
            # taken before a possible host sleep is not shown as current (fail closed).
            return now - SLEEP_JUMP + timedelta(microseconds=1)
        raise ValueError("last_wall") from None
    if gap < SLEEP_JUMP:
        return None
    if last_mono is not None and mono_now >= last_mono:
        slept = gap - timedelta(seconds=mono_now - last_mono)
        if slept < SLEEP_JUMP:
            return None
    else:
        slept = SLEEP_JUMP
    return max(now - slept, last_wall) + timedelta(microseconds=1)


def post_wake(now: datetime, woke_at: datetime | None) -> bool:
    if woke_at is None:
        return False
    try:
        return woke_at <= now <= woke_at + POST_WAKE_FOR
    except (TypeError, OverflowError):   # naive/aware mix, or woke_at within 6 minutes of datetime.max
        return False
