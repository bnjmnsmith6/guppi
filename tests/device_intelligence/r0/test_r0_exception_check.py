"""Runtime validator in src/ (not tools/) must enforce the same exception rules as PR #30."""
from __future__ import annotations

import copy
import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from guppi.r0 import exception_check as ox

REPO = Path(__file__).resolve().parents[3]
GATE_PATH = REPO / "docs" / "integration" / "di-enrollment-gate.json"
TODAY = date(2026, 11, 18)
TRIAL_END = date(2026, 12, 2)
WORDS = (
    "I am recording a temporary read-only exception for one non-DI source, "
    "id r0.ha_tv_readonly, property media_state only, no consumer, a separate "
    "kernel database, ending on the trial end date."
)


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
        "kernel_db": ox.KERNEL_DB_PATH,
        "trial_end": TRIAL_END.isoformat(),
        "expires_on": TRIAL_END.isoformat(),
    }
    base.update(overrides)
    return base


def _gate(entry=None, **extra):
    raw = json.loads(GATE_PATH.read_text())
    raw = copy.deepcopy(raw)
    raw.update(extra)
    if entry is not None:
        raw["owner_exceptions"] = [entry]
    return raw


def test_a_valid_entry_is_accepted_and_a_missing_entry_is_none():
    assert ox.valid_entry(_gate(_entry()), TODAY)["source_id"] == "r0.ha_tv_readonly"
    assert ox.valid_entry(_gate(), TODAY) is None
    empty = _gate()
    empty["owner_exceptions"] = []
    assert ox.valid_entry(empty, TODAY) is None


def test_an_entry_requires_the_gate_to_be_open():
    with pytest.raises(ox.OwnerExceptionError, match="status"):
        ox.valid_entry(_gate(_entry(), status="closed"), TODAY)


def test_boolean_fields_reject_zero_and_one():
    with pytest.raises(ox.OwnerExceptionError):
        ox.valid_entry(_gate(_entry(di_enrolled=0)), TODAY)
    with pytest.raises(ox.OwnerExceptionError):
        ox.valid_entry(_gate(_entry(consumer=1)), TODAY)
    with pytest.raises(ox.OwnerExceptionError):
        ox.valid_entry(_gate(_entry(never_actionable=1.0)), TODAY)


def test_recorded_on_must_not_be_in_the_future():
    with pytest.raises(ox.OwnerExceptionError, match="recorded_on"):
        ox.valid_entry(_gate(_entry(recorded_on="2026-11-19")), TODAY)


def test_expires_on_must_equal_trial_end_and_follow_recorded_on():
    with pytest.raises(ox.OwnerExceptionError, match="expires_on must equal trial_end"):
        ox.valid_entry(_gate(_entry(expires_on="2026-12-31")), TODAY)
    with pytest.raises(ox.OwnerExceptionError, match="after recorded_on"):
        ox.valid_entry(_gate(_entry(trial_end=TODAY.isoformat(), expires_on=TODAY.isoformat())), TODAY)


def test_hard_cap_and_expiry_against_today():
    far = (TODAY + timedelta(days=ox.HARD_CAP_DAYS + 1)).isoformat()
    with pytest.raises(ox.OwnerExceptionError, match="more than"):
        ox.valid_entry(_gate(_entry(trial_end=far, expires_on=far)), TODAY)
    with pytest.raises(ox.OwnerExceptionError, match="expired"):
        ox.valid_entry(_gate(_entry()), TRIAL_END + timedelta(days=1))


# --------------------------------------------------------------------------- #30 re-check 3 N2: exact owner_words_source forms

@pytest.mark.parametrize("source", [
    "Ben, directly in GUPPI Lead's chat, 2026-11-18 12:37 CT",
    "Ben's words relayed by Grok Bot, 2026-11-18 12:37 CT",
])
def test_owner_words_source_accepts_the_two_exact_forms(source):
    assert ox.valid_entry(_gate(_entry(owner_words_source=source)), TODAY) is not None


@pytest.mark.parametrize("source", [
    "Ben, not directly in GUPPI Lead's chat, 2026-11-18 13:45 CT",
    "Ben's words never relayed by Grok Bot, 2026-11-18 13:45 CT",
    "Ben, directly in GUPPI Lead's chat relayed by Grok Bot, 2026-11-18 13:45 CT",
    "Ben's words relayed by Grok Bot directly, 2026-11-18 13:45 CT",
    "Grok Bot, directly in GUPPI Lead's chat, 2026-11-18 13:45 CT",
    "Someone's words relayed by Grok Bot, 2026-11-18 13:45 CT",
    " Ben, directly in GUPPI Lead's chat, 2026-11-18 13:45 CT",
    "Ben's words relayed by Grok Bot, 2026-11-16 12:37 CT",  # more than one day before recorded_on
])
def test_owner_words_source_refuses_near_miss_forms(source):
    with pytest.raises(ox.OwnerExceptionError):
        ox.valid_entry(_gate(_entry(owner_words_source=source)), TODAY)
