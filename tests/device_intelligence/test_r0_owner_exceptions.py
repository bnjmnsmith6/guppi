"""R0-PR3a: owner_exceptions checker (spec 4.3 / Bedrock G1–G6).

The checker runs in CI now, before any owner_exceptions entry exists.  It does not write an
entry, and it does not close the gate.  A proposal or a passing test is not authorization.
"""
from __future__ import annotations

import copy
import json
from datetime import date, timedelta
from pathlib import Path

import re
import sys

import pytest

from test_m1_blockers import gate_may_close

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import r0_gate_exception as ox  # noqa: E402
GATE_PATH = ROOT / "docs" / "integration" / "di-enrollment-gate.json"
WORKFLOW_PATH = ROOT / "docs" / "integration" / "r0-gate-exception.workflow.yml"
READONLY_WORKFLOW_PATH = ROOT / "docs" / "integration" / "r0-gate-exception-readonly.workflow.yml"

TODAY = date(2026, 11, 18)
TRIAL_END = date(2026, 12, 2)  # 14 days later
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
    raw.update(extra)
    if entry is not None:
        raw["owner_exceptions"] = [entry]
    return raw


# --------------------------------------------------------------------------- G1: checker runs now, with no entry

def test_live_gate_file_has_no_owner_exceptions_and_the_checker_passes():
    gate = json.loads(GATE_PATH.read_text())
    assert "owner_exceptions" not in gate or gate["owner_exceptions"] in (None, [])
    ox.validate_gate(gate, today=TODAY)  # does not raise
    assert ox.r0_may_register(gate, today=TODAY) is False


def test_empty_owner_exceptions_array_is_also_ok():
    gate = _gate()
    gate["owner_exceptions"] = []
    ox.validate_gate(gate, today=TODAY)
    assert ox.r0_may_register(gate, today=TODAY) is False


def test_a_valid_entry_passes_and_may_register_before_expiry():
    gate = _gate(_entry())
    ox.validate_gate(gate, today=TODAY)
    assert ox.r0_may_register(gate, today=TODAY) is True


# --------------------------------------------------------------------------- exact scope and exact DB path (G2)

@pytest.mark.parametrize("field,value", [
    ("exception_id", "OTHER"),
    ("gate", "SOME-OTHER-GATE"),
    ("source_id", "r0.something_else"),
    ("resource", "tv_power"),
    ("property", "app_name"),
    ("di_enrolled", True),
    ("mode", "read-write"),
    ("consumer", True),
    ("never_actionable", False),
    ("kernel_db", "r0-kernel.sqlite"),  # a bare name is not the exact path
    ("kernel_db", "/tmp/r0-kernel.sqlite"),
    ("kernel_db", "~/guppi-r0/r0-kernel.sqlite"),
])
def test_wrong_scope_or_path_fails(field, value):
    gate = _gate(_entry(**{field: value}))
    with pytest.raises(ox.OwnerExceptionError):
        ox.validate_gate(gate, today=TODAY)
    assert ox.r0_may_register(gate, today=TODAY) is False


def test_kernel_db_is_the_exact_trial_folder_path_not_a_filename():
    assert ox.KERNEL_DB_PATH == "~/guppi-r0/trial-<START_DATE>/r0-kernel.sqlite"
    assert "/" in ox.KERNEL_DB_PATH and "trial-<START_DATE>" in ox.KERNEL_DB_PATH


def test_extra_keys_and_a_second_entry_fail():
    entry = _entry()
    entry["counts_toward_gate_may_close"] = False
    with pytest.raises(ox.OwnerExceptionError):
        ox.validate_gate(_gate(entry), today=TODAY)
    gate = _gate(_entry())
    gate["owner_exceptions"].append(_entry())
    with pytest.raises(ox.OwnerExceptionError):
        ox.validate_gate(gate, today=TODAY)


def test_owner_words_hygiene_and_length():
    with pytest.raises(ox.OwnerExceptionError):
        ox.validate_gate(_gate(_entry(owner_words="too short")), today=TODAY)
    with pytest.raises(ox.OwnerExceptionError):
        ox.validate_gate(_gate(_entry(owner_words="x" * (ox.OWNER_WORDS_MAX + 1))), today=TODAY)
    with pytest.raises(ox.OwnerExceptionError):
        ox.validate_gate(_gate(_entry(owner_words=WORDS + " media_player.living_room")), today=TODAY)
    with pytest.raises(ox.OwnerExceptionError):
        ox.validate_gate(_gate(_entry(owner_words=WORDS + " 192.168.1.50")), today=TODAY)
    with pytest.raises(ox.OwnerExceptionError):
        ox.validate_gate(_gate(_entry(owner_words=WORDS + " token=abcdefghijklmnopqrstuvwxyz012345")), today=TODAY)


# --------------------------------------------------------------------------- G3: expiry equals trial end, plus a hard cap

def test_expires_on_must_equal_trial_end():
    with pytest.raises(ox.OwnerExceptionError):
        ox.validate_gate(_gate(_entry(expires_on="2026-12-31")), today=TODAY)


def test_hard_cap_rejects_a_far_future_trial_end():
    far = (TODAY + timedelta(days=ox.HARD_CAP_DAYS + 1)).isoformat()
    with pytest.raises(ox.OwnerExceptionError):
        ox.validate_gate(_gate(_entry(trial_end=far, expires_on=far)), today=TODAY)
    assert ox.HARD_CAP_DAYS == 45


def test_expires_on_must_be_after_recorded_on():
    with pytest.raises(ox.OwnerExceptionError):
        ox.validate_gate(_gate(_entry(trial_end=TODAY.isoformat(), expires_on=TODAY.isoformat())), today=TODAY)


def test_ci_fails_after_expiry():
    gate = _gate(_entry())
    ox.validate_gate(gate, today=TRIAL_END)  # still valid on the trial end date
    with pytest.raises(ox.OwnerExceptionError):
        ox.validate_gate(gate, today=TRIAL_END + timedelta(days=1))


def test_recorded_on_not_in_the_future_at_form_time():
    tomorrow = (TODAY + timedelta(days=1)).isoformat()
    end = (TODAY + timedelta(days=14)).isoformat()
    # ongoing CI does not require recorded_on to be near today (the entry may be days old)
    ox.validate_gate(_gate(_entry()), today=TODAY + timedelta(days=5))
    # form time does
    with pytest.raises(ox.OwnerExceptionError):
        ox.validate_gate(_gate(_entry(recorded_on=tomorrow, trial_end=end, expires_on=end)),
                         today=TODAY, form_time=True)
    stale = (TODAY - timedelta(days=2)).isoformat()
    with pytest.raises(ox.OwnerExceptionError):
        ox.validate_gate(_gate(_entry(recorded_on=stale)), today=TODAY, form_time=True)


# --------------------------------------------------------------------------- G5: gate_may_close ignores the entry whatever its fields say

def test_gate_may_close_ignores_owner_exceptions_even_if_they_claim_to_count():
    found = {"awareness/timeline.py": ["kernel.project"], "x/y.py": ["k.project"]}
    good = {"owner_decision": {"by": "owner", "choice": "kernel_roots", "decided": "2027-01-01"},
            "raw_read_allow": {"awareness/timeline.py": {"choke_point": True, "reads": ["kernel.project"]},
                               "x/y.py": {"reads": ["k.project"], "owner_approved": True}}}
    assert gate_may_close(good, pin_holds=False, found=found) == []
    missing_owner = dict(good, owner_decision=None)
    still_missing = gate_may_close(missing_owner, pin_holds=False, found=found)
    assert still_missing
    noisy = dict(missing_owner, owner_exceptions=[_entry(counts_toward_gate_may_close=True)])
    assert gate_may_close(noisy, pin_holds=False, found=found) == still_missing
    complete = dict(good, owner_exceptions=[_entry(counts_toward_gate_may_close=True)])
    assert gate_may_close(complete, pin_holds=False, found=found) == []


# --------------------------------------------------------------------------- G6: dry run and rollback

def test_render_builds_the_exact_file_and_does_not_write():
    original = GATE_PATH.read_text()
    text = ox.render_gate(GATE_PATH, owner_words=WORDS, recorded_on=TODAY.isoformat(),
                          trial_end=TRIAL_END.isoformat())
    assert GATE_PATH.read_text() == original  # dry: no write
    rendered = json.loads(text)
    assert rendered["status"] == "open"
    assert rendered["owner_exceptions"] == [_entry()]
    # every existing key is preserved
    live = json.loads(original)
    for k, v in live.items():
        assert rendered[k] == v


def test_apply_writes_only_the_gate_file_and_validate_accepts_it(tmp_path):
    dest = tmp_path / "di-enrollment-gate.json"
    dest.write_text(GATE_PATH.read_text())
    ox.apply_gate(dest, owner_words=WORDS, recorded_on=TODAY.isoformat(),
                  trial_end=TRIAL_END.isoformat())
    ox.validate_gate(json.loads(dest.read_text()), today=TODAY, form_time=True)
    assert dest.read_text().endswith("\n")


def test_rollback_by_removing_the_entry_stops_registration():
    gate = _gate(_entry())
    assert ox.r0_may_register(gate, today=TODAY) is True
    rolled = copy.deepcopy(gate)
    rolled["owner_exceptions"] = []
    ox.validate_gate(rolled, today=TODAY)
    assert ox.r0_may_register(rolled, today=TODAY) is False


def test_rollback_by_setting_expiry_to_today_stops_registration():
    # Setting expires_on (and trial_end, which must stay equal) to today: registration
    # stops the same day; CI fails the day after (spec: CI fails after expiry).
    # A brand-new entry may not be created with expires_on == recorded_on.
    with pytest.raises(ox.OwnerExceptionError):
        ox.validate_gate(_gate(_entry(trial_end=TODAY.isoformat(), expires_on=TODAY.isoformat())), today=TODAY)
    rolled = ox.rollback_expire_on(_gate(_entry()), today=TODAY)
    assert rolled["owner_exceptions"][0]["expires_on"] == TODAY.isoformat()
    assert rolled["owner_exceptions"][0]["trial_end"] == TODAY.isoformat()
    assert ox.r0_may_register(rolled, today=TODAY) is False
    ox.validate_gate(rolled, today=TODAY, allow_expire_today=True)
    with pytest.raises(ox.OwnerExceptionError):
        ox.validate_gate(rolled, today=TODAY + timedelta(days=1), allow_expire_today=True)


def test_rollback_by_setting_expiry_to_yesterday_fails_ci_immediately():
    yesterday = TODAY - timedelta(days=1)
    rolled = ox.rollback_expire_on(_gate(_entry()), today=yesterday)
    assert ox.r0_may_register(rolled, today=TODAY) is False
    with pytest.raises(ox.OwnerExceptionError):
        ox.validate_gate(rolled, today=TODAY, allow_expire_today=True)


# --------------------------------------------------------------------------- workflow form shape

def test_workflow_is_a_manual_form_with_dry_run_on_by_default():
    text = WORKFLOW_PATH.read_text()
    for name in ("owner_words", "recorded_on", "trial_end", "dry_run"):
        assert re.search(rf"^      {name}:", text, re.M)
    assert "workflow_dispatch:" in text
    assert re.search(r"^        required: true$", text, re.M)
    assert re.search(r"^        type: boolean$", text, re.M)
    assert re.search(r"^        default: true$", text, re.M)
    # the workflow does not change repository settings
    assert "repository-settings" not in text


def test_workflow_dry_run_does_not_open_a_pr_and_real_run_is_gated():
    text = WORKFLOW_PATH.read_text()
    assert "dry_run" in text
    assert "gh pr create" in text
    # the PR step must be skipped when dry_run is on
    assert "inputs.dry_run" in text
    assert "if: ${{ !inputs.dry_run }}" in text


def test_readonly_installable_workflow_follows_existing_safety_rules():
    """This copy can be placed in .github/workflows/ without editing test_cli.py."""
    text = READONLY_WORKFLOW_PATH.read_text()
    assert re.search(r"^permissions:\s*$", text, re.M)
    assert not re.search(r":\s*write\b", text)
    assert "persist-credentials: false" in text
    assert "gh pr create" not in text
    for bad in ("pull_request_target", "workflow_run", "issue_comment"):
        assert bad not in text
    in_run, indent = False, 0
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("run:") or stripped.startswith("- run:"):
            in_run, indent = True, len(line) - len(line.lstrip())
            assert "${{" not in line, line
            continue
        if in_run:
            if stripped and len(line) - len(line.lstrip()) <= indent:
                in_run = False
            else:
                assert "${{" not in line, line
