"""Helpers for R0-PR3 adapter tests.  Synthetic data only.  Never writes the live gate file."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from r0_helpers import REPO

LIVE_GATE = REPO / "docs" / "integration" / "di-enrollment-gate.json"
TODAY = date(2026, 11, 18)
T0 = datetime(2026, 11, 18, 20, 9, 0, tzinfo=timezone.utc)
TRIAL_END = date(2026, 12, 2)
WORDS = (
    "I am recording a temporary read-only exception for one non-DI source, "
    "id r0.ha_tv_readonly, property media_state only, no consumer, a separate "
    "kernel database, ending on the trial end date."
)
KERNEL_DB_PATH = "~/guppi-r0/trial-<START_DATE>/r0-kernel.sqlite"


def _entry(**overrides):
    base = {
        "exception_id": "R0-TV",
        "gate": "DI-ENROLL-GATE-1",
        "recorded_on": TODAY.isoformat(),
        "owner_words": WORDS,
        "owner_words_source": "Ben's words relayed by Grok Bot in GUPPI Lead chat, 2026-11-18 12:37 CT",
        "source_id": "r0.ha_tv_readonly",
        "resource": "tv_media",
        "property": "media_state",
        "di_enrolled": False,
        "mode": "read-only",
        "consumer": False,
        "never_actionable": True,
        "kernel_db": KERNEL_DB_PATH,
        "trial_end": TRIAL_END.isoformat(),
        "expires_on": TRIAL_END.isoformat(),
    }
    base.update(overrides)
    return base


def fixture_gate(path: Path, entry=None, **extra) -> Path:
    """Write a copy of the live gate, plus a fixture exception, to path.  Never touches the live file."""
    gate = json.loads(LIVE_GATE.read_text())
    gate.update(extra)
    if entry is not False:
        gate["owner_exceptions"] = [entry or _entry()]
    path.write_text(json.dumps(gate, indent=2) + "\n")
    return path


def inbox_row(state, received_at, *, flags=(), entity_id="media_player.example_tv",
              seq=1, epoch="aaaaaaaaaaaaaaaa", sent_at=None):
    if sent_at is None:
        sent_at = received_at
    return {
        "entity_id": entity_id,
        "state": state,
        "epoch": epoch,
        "seq": seq,
        "sent_at": sent_at.strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
        "received_at": received_at.strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
        "flags": list(flags),
    }


def write_inbox(trial_dir: Path, rows) -> Path:
    trial_dir.mkdir(parents=True, exist_ok=True)
    path = trial_dir / "inbox.jsonl"
    path.write_text("".join(json.dumps(r, sort_keys=True, separators=(",", ":")) + "\n" for r in rows))
    path.chmod(0o600)  # #31 read_rows / purge refuse a group- or other-readable file
    return path


class DualClock:
    """Injected wall + monotonic clocks for sleep tests."""

    def __init__(self, wall: datetime, mono: float = 1_000_000.0):
        self.wall = wall
        self.mono = mono

    def __call__(self) -> datetime:
        return self.wall

    def monotonic(self) -> float:
        return self.mono

    def set(self, wall: datetime, mono: float | None = None):
        self.wall = wall
        if mono is not None:
            self.mono = mono
        return self.wall

    def advance(self, **delta):
        step = timedelta(**delta)
        self.wall = self.wall + step
        self.mono += step.total_seconds()
        return self.wall

    def sleep(self, **delta):
        """Advance the wall clock without advancing monotonic (a host sleep)."""
        self.wall = self.wall + timedelta(**delta)
        return self.wall
