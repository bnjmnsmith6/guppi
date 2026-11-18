"""R0-PR3a: owner_exceptions checker (spec 4.3 / Bedrock G1–G6, re-check must-fixes).

The checker runs in CI against the live gate file and the real America/Chicago date.
It does not write an entry, and it does not close the gate.  Unit tests inject the
clock; they do not read the wall clock.  A proposal or a passing test is not authorization.
"""
from __future__ import annotations

import ast
import copy
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

from test_m1_blockers import gate_may_close

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
sys.path.insert(0, str(ROOT / "tools"))
import r0_gate_exception as ox  # noqa: E402

GATE_PATH = ROOT / "docs" / "integration" / "di-enrollment-gate.json"
READONLY_WORKFLOW_PATH = ROOT / "docs" / "integration" / "r0-gate-exception-readonly.workflow.yml"
WRITE_WORKFLOW_PATHS = (
    ROOT / "docs" / "integration" / "r0-gate-exception.workflow.yml",
    ROOT / ".github" / "workflows" / "r0-gate-exception.yml",
)

# Injected clock for unit tests only.  The live-gate CI test uses today_chicago().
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


# --------------------------------------------------------------------------- G1: CI is wired to the live file and the real date

def test_live_gate_validates_against_the_real_chicago_date():
    """A valid entry (or no entry) passes; an expired entry fails.  Uses the real date."""
    gate = json.loads(GATE_PATH.read_text())
    ox.validate_gate(gate, today=ox.today_chicago())


def test_a_valid_entry_on_the_live_file_shape_passes_with_an_injected_clock():
    ox.validate_gate(_gate(_entry()), today=TODAY)


def test_empty_owner_exceptions_array_is_also_ok():
    gate = _gate()
    gate["owner_exceptions"] = []
    ox.validate_gate(gate, today=TODAY)


def test_an_expired_entry_fails_ci_on_the_injected_clock():
    gate = _gate(_entry())
    ox.validate_gate(gate, today=TRIAL_END)  # still valid on the trial end date
    with pytest.raises(ox.OwnerExceptionError):
        ox.validate_gate(gate, today=TRIAL_END + timedelta(days=1))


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
    ("kernel_db", "r0-kernel.sqlite"),
    ("kernel_db", "/tmp/r0-kernel.sqlite"),
    ("kernel_db", "~/guppi-r0/r0-kernel.sqlite"),
])
def test_wrong_scope_or_path_fails(field, value):
    with pytest.raises(ox.OwnerExceptionError):
        ox.validate_gate(_gate(_entry(**{field: value})), today=TODAY)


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


# --------------------------------------------------------------------------- G3: expiry equals trial end, typo-guard cap, recorded_on

def test_expires_on_must_equal_trial_end():
    with pytest.raises(ox.OwnerExceptionError):
        ox.validate_gate(_gate(_entry(expires_on="2026-12-31")), today=TODAY)


def test_hard_cap_rejects_a_far_future_trial_end():
    """45 days is an unsourced typo guard; the lead time is an owner choice, not decided here."""
    far = (TODAY + timedelta(days=ox.HARD_CAP_DAYS + 1)).isoformat()
    with pytest.raises(ox.OwnerExceptionError):
        ox.validate_gate(_gate(_entry(trial_end=far, expires_on=far)), today=TODAY)
    assert ox.HARD_CAP_DAYS == 45


def test_expires_on_must_be_after_recorded_on():
    with pytest.raises(ox.OwnerExceptionError):
        ox.validate_gate(_gate(_entry(trial_end=TODAY.isoformat(), expires_on=TODAY.isoformat())), today=TODAY)


def test_recorded_on_no_later_than_today_in_ci_mode():
    tomorrow = (TODAY + timedelta(days=1)).isoformat()
    end = (TODAY + timedelta(days=14)).isoformat()
    with pytest.raises(ox.OwnerExceptionError):
        ox.validate_gate(_gate(_entry(recorded_on=tomorrow, trial_end=end, expires_on=end)), today=TODAY)
    # a days-old recorded_on is fine in CI (the entry may already be on main)
    past = (TODAY - timedelta(days=5)).isoformat()
    ox.validate_gate(_gate(_entry(recorded_on=past)), today=TODAY)


def test_form_time_still_requires_recorded_on_within_one_day():
    stale = (TODAY - timedelta(days=2)).isoformat()
    with pytest.raises(ox.OwnerExceptionError):
        ox.validate_gate(_gate(_entry(recorded_on=stale)), today=TODAY, form_time=True)


# --------------------------------------------------------------------------- G3/G5 extras: booleans, open status

@pytest.mark.parametrize("field,value", [
    ("di_enrolled", 0),
    ("di_enrolled", 1),
    ("consumer", 0),
    ("never_actionable", 1),
    ("never_actionable", 1.0),
])
def test_int_or_float_stand_ins_are_rejected_for_booleans(field, value):
    with pytest.raises(ox.OwnerExceptionError):
        ox.validate_gate(_gate(_entry(**{field: value})), today=TODAY)


def test_an_entry_requires_the_gate_status_to_be_open():
    with pytest.raises(ox.OwnerExceptionError):
        ox.validate_gate(_gate(_entry(), status="closed"), today=TODAY)
    ox.validate_gate(_gate(_entry(), status="open"), today=TODAY)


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


# --------------------------------------------------------------------------- render (dry only); no apply; no r0_may_register

def test_render_builds_the_exact_file_and_does_not_write():
    original = GATE_PATH.read_text()
    text = ox.render_gate(GATE_PATH, owner_words=WORDS, recorded_on=TODAY.isoformat(),
                          trial_end=TRIAL_END.isoformat(), today=TODAY)
    assert GATE_PATH.read_text() == original
    rendered = json.loads(text)
    assert rendered["status"] == "open"
    assert rendered["owner_exceptions"] == [_entry()]
    live = json.loads(original)
    for k, v in live.items():
        assert rendered[k] == v


def test_apply_and_r0_may_register_are_not_shipped():
    assert not hasattr(ox, "apply_gate")
    assert not hasattr(ox, "r0_may_register")
    assert "apply" not in getattr(ox, "_cli_commands", {"validate", "render"})


def test_no_src_module_imports_tools():
    hits = []
    for path in sorted(SRC.rglob("*.py")):
        tree = ast.parse(path.read_text(), filename=str(path))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            for name in names:
                top = name.split(".")[0]
                if top in {"tools", "r0_gate_exception"} or name.startswith("tools."):
                    hits.append(f"{path.relative_to(ROOT)}: {name}")
    assert hits == []


# --------------------------------------------------------------------------- rollback wording: two fields; same-day undo is red

def test_rollback_by_removing_the_entry_validates():
    rolled = copy.deepcopy(_gate(_entry()))
    rolled["owner_exceptions"] = []
    ox.validate_gate(rolled, today=TODAY)


def test_same_day_undo_on_the_recording_day_turns_ci_red():
    """Setting both trial_end and expires_on to the recording day fails CI (they must stay equal, and expiry must be after recorded_on)."""
    with pytest.raises(ox.OwnerExceptionError):
        ox.validate_gate(_gate(_entry(trial_end=TODAY.isoformat(), expires_on=TODAY.isoformat())), today=TODAY)


def test_undo_by_setting_only_expires_on_is_rejected():
    entry = _entry()
    entry["expires_on"] = TODAY.isoformat()  # trial_end left in the future
    with pytest.raises(ox.OwnerExceptionError, match="trial_end"):
        ox.validate_gate(_gate(entry), today=TODAY)


def test_undo_by_setting_both_fields_to_yesterday_fails_ci_immediately():
    yesterday = (TODAY - timedelta(days=1)).isoformat()
    with pytest.raises(ox.OwnerExceptionError):
        ox.validate_gate(_gate(_entry(trial_end=yesterday, expires_on=yesterday)), today=TODAY)


def test_undo_after_recorded_on_by_setting_both_fields_to_today_fails_the_next_day():
    recorded = (TODAY - timedelta(days=5)).isoformat()
    gate = _gate(_entry(recorded_on=recorded, trial_end=TODAY.isoformat(), expires_on=TODAY.isoformat()))
    ox.validate_gate(gate, today=TODAY)  # still valid on the new end date
    with pytest.raises(ox.OwnerExceptionError):
        ox.validate_gate(gate, today=TODAY + timedelta(days=1))


# --------------------------------------------------------------------------- optional read-only form; write form not installed

def test_write_form_yaml_is_not_installed():
    for path in WRITE_WORKFLOW_PATHS:
        assert not path.exists(), f"{path} should not be shipped (path A; no write form)"


def test_readonly_installable_workflow_follows_existing_safety_rules():
    """Docs-only optional copy.  This PR does not install it under .github/."""
    if not READONLY_WORKFLOW_PATH.exists():
        pytest.fail("the optional read-only workflow should remain in docs/")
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
