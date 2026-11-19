"""Receipt-time currency and host-sleep detection (spec 4.1).  Injected clocks only; no wall clock in tests."""
from __future__ import annotations

from datetime import datetime, timedelta

from . import defaults as D

SLEEP_JUMP = timedelta(seconds=60)
POST_WAKE_FOR = timedelta(minutes=6)


def is_current(last_receipt: datetime | None, now: datetime, slept_at: datetime | None) -> bool:
    if last_receipt is None or now < last_receipt:
        return False
    if now - last_receipt > D.CURRENT_FOR:
        return False
    if slept_at is not None and last_receipt < slept_at:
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
        wall = w1 - w0
        mono = timedelta(seconds=m1 - m0)
        if wall - mono >= SLEEP_JUMP:
            woke = w1
    return woke


def post_wake(now: datetime, woke_at: datetime | None) -> bool:
    return woke_at is not None and woke_at <= now <= woke_at + POST_WAKE_FOR
