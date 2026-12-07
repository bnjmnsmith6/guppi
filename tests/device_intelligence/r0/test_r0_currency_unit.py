"""Unit pins for receipt-time currency and sleep detection (R0-PR3)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from guppi.r0 import currency as C

T0 = datetime(2026, 11, 18, 20, 9, 0, tzinfo=timezone.utc)


def test_is_current_is_false_when_there_is_no_receipt():
    assert C.is_current(None, T0, None) is False
    assert C.is_current(None, T0, T0) is False


def test_post_wake_window_is_exactly_six_minutes():
    woke = T0
    assert C.post_wake(woke, woke) is True
    assert C.post_wake(woke + timedelta(minutes=6), woke) is True
    assert C.post_wake(woke + timedelta(minutes=6, seconds=1), woke) is False
    assert C.post_wake(woke - timedelta(seconds=1), woke) is False
    assert C.post_wake(woke, None) is False


def test_sleep_between_uses_wall_minus_monotonic_not_their_sum():
    # 30s of real uptime is not a sleep (wall + mono would be 60s and trip a broken check).
    samples = [(T0, 1_000_000.0), (T0 + timedelta(seconds=30), 1_000_030.0)]
    assert C.sleep_between(samples) is None
    # A 90s wall jump with 1s of monotonic time is a sleep; the wake sample is the later one.
    slept = [(T0, 1_000_000.0), (T0 + timedelta(seconds=90), 1_000_001.0)]
    assert C.sleep_between(slept) == T0 + timedelta(seconds=90)
    assert C.sleep_between([(T0, 0.0)]) is None
