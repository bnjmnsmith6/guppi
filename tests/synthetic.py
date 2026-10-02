"""Deterministic test doubles: a fake clock and (later) synthetic devices.  No wall clock, no randomness
unless seeded by the caller, no network."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

T0 = datetime(2026, 10, 1, 18, 0, 0, tzinfo=timezone.utc)        # 1790877600 epoch seconds


class FakeClock:
    """Callable clock the kernel is injected with; tests move time explicitly."""

    def __init__(self, start: datetime = T0):
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **delta) -> datetime:
        self.now += timedelta(**delta)
        return self.now

    def set(self, when: datetime) -> datetime:
        self.now = when
        return self.now
