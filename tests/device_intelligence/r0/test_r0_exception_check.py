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
        "owner_words_source": "Ben's words relayed by Fixture Agent, 2026-11-18 12:37 CT",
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


def test_src_validator_is_ast_equal_to_the_tools_copy_at_a92754d():
    """MF8, after #37 put the single-source module on main (landing reconciliation).

    tools/r0_gate_exception.py now delegates owner_words_source checking, the date parser, the ASCII check and the
    denied-id guard to guppi.r0_gate.owner_words_source; src/guppi/r0/exception_check.py (the rated R0 head, unchanged
    here) keeps its own copy.  So: every other shared function and constant must still be AST-equal; the delegated
    names must agree in value and in behaviour on accepted and refused inputs; and src's copied constants must equal
    the shared module's.  The test name is kept because the R0 mutation harness pins it (AST_PIN).
    """
    import ast
    import importlib.util

    from guppi.r0_gate import owner_words_source as ows

    repo = Path(__file__).resolve().parents[3]
    src = ast.parse((repo / "src" / "guppi" / "r0" / "exception_check.py").read_text())
    tools_path = repo / "tools" / "r0_gate_exception.py"
    tools = ast.parse(tools_path.read_text())

    def top(tree):
        out = {}
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                out[node.name] = ast.dump(node, include_attributes=False)
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        out[target.id] = ast.dump(node, include_attributes=False)
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                out[node.target.id] = ast.dump(node, include_attributes=False)
            elif isinstance(node, ast.ImportFrom) and node.module == "guppi.r0_gate.owner_words_source":
                for alias in node.names:
                    out[alias.asname or alias.name] = f"from-shared:{alias.name}"
        return out

    src_map, tools_map = top(src), top(tools)
    skip_src = {"load_gate", "valid_entry"}
    skip_tools = {"build_entry", "render_gate", "load_and_validate_repo", "_cli", "_SRC", "CLI_COMMANDS", "_REEXPORTED",
                  "_SHARED_DENIED_ID_HASHES", "check_owner_words_source", "check_plain_ascii", "holds_denied_id",
                  "parse_iso_date"}
    shared = (set(src_map) - skip_src) & (set(tools_map) - skip_tools)
    required = {"SOURCE_NAME_MIN", "SOURCE_NAME_MAX", "_check_entry", "validate_gate", "_check_source", "_check_words"}
    missing = required - shared
    assert not missing, f"shared validator surface missing: {sorted(missing)}"
    # tools takes these from the single-source module; src keeps an equal copy (checked by value and behaviour below)
    delegated = {"SOURCE_NAME_MIN", "SOURCE_NAME_MAX", "DENIED_ID_HASHES", "_check_plain_ascii", "_check_source", "_date",
                 "_holds_denied_id"}
    assert tools_map["SOURCE_NAME_MIN"] == "from-shared:SOURCE_NAME_MIN"
    assert tools_map["SOURCE_NAME_MAX"] == "from-shared:SOURCE_NAME_MAX"
    drifted = {name for name in sorted(shared - delegated) if src_map[name] != tools_map[name]}
    assert not drifted, "src validator drifted from tools/r0_gate_exception.py: " + ", ".join(sorted(drifted))

    # src's copied constants equal the single-source module's
    assert (ox.SOURCE_NAME_MIN, ox.SOURCE_NAME_MAX) == (ows.SOURCE_NAME_MIN, ows.SOURCE_NAME_MAX)
    assert ox.DENIED_ID_HASHES == ows.DENIED_ID_HASHES
    assert [f.pattern for f in ox._SOURCE_FORMS] == [f.pattern for f in ows.SOURCE_FORMS]
    assert [f.flags for f in ox._SOURCE_FORMS] == [f.flags for f in ows.SOURCE_FORMS]
    assert ox._SOURCE_BANNED_WORDS.pattern == ows._SOURCE_BANNED_WORDS.pattern
    assert ox._SOURCE_BANNED_WORDS.flags == ows._SOURCE_BANNED_WORDS.flags

    spec = importlib.util.spec_from_file_location("_r0_gate_exception_for_mf8", tools_path)
    tx = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tx)
    assert tx.DENIED_ID_HASHES == ox.DENIED_ID_HASHES

    def outcome(fn, *args):
        try:
            return ("ok", fn(*args))
        except (ox.OwnerExceptionError, tx.OwnerExceptionError) as exc:
            return ("refused", str(exc))

    sources = [
        "Ben, directly in GUPPI Lead's chat, 2026-11-18 12:37 CT",
        "Ben's words relayed by Grok Bot, 2026-11-18 12:37 CT",
        "Ben's words relayed by Grok Bot, 2026-11-17 23:59 CT",
        "Ben's words relayed by Grok Bot, 2026-11-16 12:37 CT",
        "Ben's words relayed by Grok Bot, 2026-11-19 00:00 CT",
        "Ben's words relayed by Grok Bot, 2026-11-18 24:00 CT",
        "Ben's words relayed by Grok Bot, 2026-02-30 12:00 CT",
        "Ben's words relayed by X, 2026-11-18 12:37 CT",
        "Ben's words relayed by " + "A" * 80 + ", 2026-11-18 12:37 CT",
        "Ben's words relayed by " + "A" * 81 + ", 2026-11-18 12:37 CT",
        "Ben, not directly in GUPPI Lead's chat, 2026-11-18 13:45 CT",
        "Ben's words relayed by Grok  Bot, 2026-11-18 12:37 CT",
        "Ben's words relayed by 10.0.0.1, 2026-11-18 12:37 CT",
        "Ben's words relayed by media_player.tv, 2026-11-18 12:37 CT",
        "Ben's words relayed by Gr\u043ek Bot, 2026-11-18 12:37 CT",
        "Ben's words relayed by Grok\u200bBot, 2026-11-18 12:37 CT",
        " Ben, directly in GUPPI Lead's chat, 2026-11-18 13:45 CT",
        None,
        42,
    ]
    for source in sources:
        assert outcome(ox._check_source, source, TODAY) == outcome(tx._check_source, source, TODAY), source
    for value in ("2026-11-18", "2026-02-30", "2026-1-18", "18-11-2026", "", None, 20261118):
        assert outcome(ox._date, value, "field") == outcome(tx._date, value, "field"), value
    for text in ("plain words", "caf\u00e9", "tab\there", "zero\u200bwidth", "line\nbreak"):
        assert outcome(ox._check_plain_ascii, text, "field") == outcome(tx._check_plain_ascii, text, "field"), text
    for text in ("nothing here", "media_player.living_room", "no id"):
        assert ox._holds_denied_id(text) == tx._holds_denied_id(text), text
