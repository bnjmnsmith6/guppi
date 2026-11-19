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
SOURCE = "Ben, directly in GUPPI Lead's chat, 2026-11-18 13:45 CT"


def _entry(**overrides):
    base = {
        "exception_id": "R0-TV",
        "gate": "DI-ENROLL-GATE-1",
        "recorded_on": TODAY.isoformat(),
        "owner_words": WORDS,
        "owner_words_source": SOURCE,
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
    if "recorded_on" in overrides and "owner_words_source" not in overrides:
        base["owner_words_source"] = f"Ben, directly in GUPPI Lead's chat, {overrides['recorded_on']} 13:45 CT"
    base.update(overrides)
    return base


def _no_entry_gate():
    """The live gate file with any owner_exceptions entry removed (MF1: unit tests never depend on a live entry)."""
    raw = json.loads(GATE_PATH.read_text())
    raw.pop("owner_exceptions", None)
    return raw


def _gate(entry=None, **extra):
    raw = _no_entry_gate()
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


@pytest.mark.parametrize("words", [
    WORDS + " media_player\uff0eexample_tv",          # E15: fullwidth full stop instead of "."
    WORDS + " media_player.exam\u200bple_tv",         # E17: zero-width space inside an entity id
    WORDS + " media_\u200bplayer.example_tv",         # zero-width space inside the domain
    WORDS + " example_tv_pro",                        # E16: a bare object id (same shape as the real one)
    WORDS + " media_player",                          # the bare domain
    WORDS + " light.kitchen_lamp",                    # any other domain.object id
    WORDS + " caf\u00e9",                             # any non-ASCII character
    WORDS + "\u00ad",                                 # soft hyphen (textscan HIDDEN_CHARS)
    WORDS + "\ufeff",                                 # byte-order mark (textscan HIDDEN_CHARS)
    WORDS + "\tend",                                  # an ASCII control character
])
def test_owner_words_reject_hidden_lookalike_and_bare_id_characters(words):
    """MF2: hidden and look-alike characters, non-ASCII, and bare object ids are refused (Bedrock E15, E16, E17)."""
    with pytest.raises(ox.OwnerExceptionError):
        ox.validate_gate(_gate(_entry(owner_words=words)), today=TODAY)


def test_owner_words_keep_the_required_snake_case_terms():
    """The required mentions (source id, media_state, trial end words) still pass."""
    ox.validate_gate(_gate(_entry(owner_words=WORDS + " Ends on trial_end; property media_state.")), today=TODAY)


def test_hidden_chars_cover_every_textscan_hidden_char():
    """Every character textscan treats as hidden is refused in owner_words (ASCII-only also covers them)."""
    from guppi.device_intelligence.textscan import HIDDEN_CHARS
    assert ox.HIDDEN_CHARS is HIDDEN_CHARS
    for code in (0x00ad, 0x034f, 0x061c, 0x200b, 0x200d, 0x2060, 0x202e, 0xfe0f, 0xfeff, 0xe0041):
        with pytest.raises(ox.OwnerExceptionError):
            ox.validate_gate(_gate(_entry(owner_words=WORDS + chr(code))), today=TODAY)


# --------------------------------------------------------------------------- MF9: owner_words_source is required and durable

def test_owner_words_source_is_required():
    entry = _entry()
    del entry["owner_words_source"]
    with pytest.raises(ox.OwnerExceptionError):
        ox.validate_gate(_gate(entry), today=TODAY)
    assert "owner_words_source" in ox.REQUIRED_KEYS


@pytest.mark.parametrize("source", [
    "Ben's words relayed by Grok Bot, 2026-11-18 13:45 CT",
    "Ben, directly in GUPPI Lead's chat, 2026-11-17 09:05 CT",
])
def test_owner_words_source_accepts_who_channel_date_time(source):
    ox.validate_gate(_gate(_entry(owner_words_source=source)), today=TODAY)


@pytest.mark.parametrize("source", [
    "",                                                          # empty
    "Ben in chat",                                               # no date or time
    "Ben, directly in GUPPI Lead's chat, 2026-11-18",            # no time
    "Ben, directly in GUPPI Lead's chat, 2026-11-18 1:45 PM CT", # not the 24-hour HH:MM CT form
    "Ben, directly in GUPPI Lead's chat, 2026-11-18 13:45 UTC",  # not CT
    "Ben, directly in GUPPI Lead's chat, 2026-02-30 13:45 CT",   # not a real date
    "Ben, directly in GUPPI Lead's chat, 2026-11-18 24:10 CT",   # not a real time
    "Ben, directly in GUPPI Lead's chat, 2026-11-19 09:00 CT",   # after recorded_on
    "Ben in chat, 2026-11-18 13:45 CT",                          # says neither "directly" nor "relayed"
    "Ben, directly in chat\u200b, 2026-11-18 13:45 CT",          # hidden character
    "Ben, directly at 192.168.1.50, 2026-11-18 13:45 CT",         # an IP address
    "Ben, directly re media_player.example_tv, 2026-11-18 13:45 CT",
    "Ben, directly\nin chat, 2026-11-18 13:45 CT",               # two lines
    12345,
    # N2 (Bedrock run4 cases that passed before): only the two exact anchored forms are accepted
    "Ben, not directly in GUPPI Lead's chat, 2026-11-18 13:45 CT",
    "Ben's words never relayed by Grok Bot, 2026-11-18 13:45 CT",
    "Ben, directly in GUPPI Lead's chat relayed by Grok Bot, 2026-11-18 13:45 CT",
    "Ben's words relayed by Grok Bot directly, 2026-11-18 13:45 CT",
    "Grok Bot, directly in GUPPI Lead's chat, 2026-11-18 13:45 CT",
    "Someone's words relayed by Grok Bot, 2026-11-18 13:45 CT",
    "In chat, Ben, directly, 2026-11-18 13:45 CT",
    " Ben, directly in GUPPI Lead's chat, 2026-11-18 13:45 CT",
    "Ben, directly in GUPPI Lead's chat, 2026-11-18 13:45 CT ",
    "Ben, directly in GUPPI Lead's chat , 2026-11-18 13:45 CT",
    "Ben,  directly in GUPPI Lead's chat, 2026-11-18 13:45 CT",
    "ben, directly in GUPPI Lead's chat, 2026-11-18 13:45 CT",
    "Ben, directly in , 2026-11-18 13:45 CT",
    "Ben, directly in GUPPI Lead's chat, 2020-01-01 13:45 CT",     # an old quote
    "Ben, directly in GUPPI Lead's chat, 2026-11-16 23:59 CT",     # 2 days before recorded_on
])
def test_owner_words_source_rejects_vague_or_unsafe_sources(source):
    with pytest.raises(ox.OwnerExceptionError):
        ox.validate_gate(_gate(_entry(owner_words_source=source)), today=TODAY)


def test_owner_words_source_date_window_is_recorded_on_or_the_day_before():
    """N2: the quote is from recorded_on or the day before; never older, never later."""
    ox.validate_gate(_gate(_entry(owner_words_source="Ben, directly in GUPPI Lead's chat, 2026-11-17 00:00 CT")), today=TODAY)
    ox.validate_gate(_gate(_entry(owner_words_source="Ben's words relayed by Grok Bot, 2026-11-18 23:59 CT")), today=TODAY)
    for day in ("2026-11-16", "2026-11-19", "2025-11-18"):
        with pytest.raises(ox.OwnerExceptionError):
            ox.validate_gate(_gate(_entry(owner_words_source=f"Ben, directly in GUPPI Lead's chat, {day} 12:00 CT")),
                             today=TODAY)


# --------------------------------------------------------------------------- MF2 residual: the real id in any spelling

_SYNTH = "exampletvx"  # a synthetic id used to exercise the guard; the real id is never written in this repo


def _synthetic_denied(monkeypatch):
    import hashlib
    monkeypatch.setattr(ox, "DENIED_ID_HASHES",
                        ox.DENIED_ID_HASHES + ((len(_SYNTH), hashlib.sha256(_SYNTH.encode()).hexdigest()[:12]),))


@pytest.mark.parametrize("form", ["example_tv_x", "example-tv-x", "example tv x", "exampleTvX", "ExampleTVX", "exampletvx",
                                  "EXAMPLE_TV_X", "example_tv-x", "example.tv.x", "Example TV-X"])
def test_owner_words_refuse_a_denied_id_in_any_spelling(monkeypatch, form):
    """MF2 residual: underscore, hyphen, spaced, camelCase, squashed and mixed forms all fold to one hash."""
    _synthetic_denied(monkeypatch)
    with pytest.raises(ox.OwnerExceptionError):
        ox.validate_gate(_gate(_entry(owner_words=WORDS + " The box is " + form + ".")), today=TODAY)


def test_owner_words_source_refuses_a_denied_id_too(monkeypatch):
    _synthetic_denied(monkeypatch)
    with pytest.raises(ox.OwnerExceptionError):
        ox.validate_gate(_gate(_entry(owner_words_source="Ben, directly in Example TV X chat, 2026-11-18 13:45 CT")),
                         today=TODAY)


def test_denied_id_guard_keeps_plain_words_and_holds_the_real_id_hash():
    """Without the synthetic entry the same words pass; the shipped list holds only the real id's hash, never the id."""
    ox.validate_gate(_gate(_entry(owner_words=WORDS + " The box is exampleTvX.")), today=TODAY)
    assert (10, "2d5cca4c6870") in ox.DENIED_ID_HASHES          # squashed real object id: length and sha256 prefix only
    assert all(len(prefix) == 12 and re.fullmatch(r"[0-9a-f]{12}", prefix) for _, prefix in ox.DENIED_ID_HASHES)


def _filler(n):
    """Plain words of exactly n characters (a long single-letter run would look secret-shaped)."""
    return ("abcd " * 200)[:n - 1] + "z"


def test_owner_words_length_edges():
    """Re-check 4: the honest bounds, both edges (40 and 500 characters)."""
    for n in (ox.OWNER_WORDS_MIN, ox.OWNER_WORDS_MAX):
        assert len(_filler(n)) == n
        ox.validate_gate(_gate(_entry(owner_words=_filler(n))), today=TODAY)
    for n in (ox.OWNER_WORDS_MIN - 1, ox.OWNER_WORDS_MAX + 1):
        with pytest.raises(ox.OwnerExceptionError):
            ox.validate_gate(_gate(_entry(owner_words=_filler(n))), today=TODAY)


def test_owner_words_source_channel_length_edges():
    """Re-check 4 (PY:75): the channel or agent name is 2 to 80 characters, enforced, both edges."""
    assert (ox.SOURCE_NAME_MIN, ox.SOURCE_NAME_MAX) == (2, 80)
    for n in (2, 80):
        ox.validate_gate(_gate(_entry(owner_words_source=f"Ben, directly in {_filler(n)}, 2026-11-18 13:45 CT")), today=TODAY)
    for n in (1, 81, 108):
        with pytest.raises(ox.OwnerExceptionError):
            ox.validate_gate(_gate(_entry(owner_words_source=f"Ben, directly in {_filler(n)}, 2026-11-18 13:45 CT")),
                             today=TODAY)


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

def test_render_builds_the_exact_file_and_does_not_write(tmp_path):
    """Renders against a no-entry copy, so it still passes once a live entry is on main (MF1)."""
    live_before = GATE_PATH.read_text()
    base = _no_entry_gate()
    copy_path = tmp_path / "di-enrollment-gate.json"
    copy_path.write_text(json.dumps(base, indent=2) + "\n")
    original = copy_path.read_text()
    text = ox.render_gate(copy_path, owner_words=WORDS, owner_words_source=SOURCE, recorded_on=TODAY.isoformat(),
                          trial_end=TRIAL_END.isoformat(), today=TODAY)
    assert copy_path.read_text() == original
    assert GATE_PATH.read_text() == live_before
    rendered = json.loads(text)
    assert rendered["status"] == "open"
    assert rendered["owner_exceptions"] == [_entry()]
    for k, v in base.items():
        assert rendered[k] == v
    assert set(rendered) == set(base) | {"owner_exceptions"}


def test_render_refuses_a_file_that_already_has_an_entry(tmp_path):
    copy_path = tmp_path / "di-enrollment-gate.json"
    copy_path.write_text(json.dumps(_gate(_entry()), indent=2) + "\n")
    with pytest.raises(ox.OwnerExceptionError):
        ox.render_gate(copy_path, owner_words=WORDS, owner_words_source=SOURCE, recorded_on=TODAY.isoformat(),
                       trial_end=TRIAL_END.isoformat(), today=TODAY)


def test_apply_and_r0_may_register_are_not_shipped():
    assert not hasattr(ox, "apply_gate")
    assert not hasattr(ox, "r0_may_register")
    assert ox.CLI_COMMANDS == ("validate", "render")
    assert "apply" not in ox.CLI_COMMANDS
    with pytest.raises(SystemExit):
        ox._cli(["apply", "--gate", str(GATE_PATH)])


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


def test_readonly_workflow_passes_the_source_and_never_tells_the_owner_to_open_or_merge_himself():
    """MF3 / MF9 / MF11: preview only; the entry PR is Path A (an agent opens it), never the owner's own branch."""
    text = READONLY_WORKFLOW_PATH.read_text()
    assert "--owner-words-source" in text and "owner_words_source:" in text
    lowered = " ".join(text.lower().split())
    for bad in ("merge it yourself", "open a pull request and merge", "open the one-file pr:", "on a new branch"):
        assert bad not in lowered, bad
    assert "do not open the pull request yourself" in lowered


# A negation is removed only when it directly modifies a banned verb ("never tap ...", "do not push ..."),
# not the rest of the clause (so "Don't wait and tap Revert." still matches).
# The three-dot alternative is bounded to "the three-dot menu" in the negation strip, so
# "Do not use the three-dot menu, then tap Revert." still leaves "tap Revert".
# "Why not tap Revert?" and a double negation ("Don't not tap Revert.") are not treated as prohibitions.
_BANNED_VERB_CORE = r"""
    (?:tap|press|click|hit|select|use|choose)\s+(?:on\s+)?(?:the\s+)?[`"'*]*\s*
        (?:revert|update\s+branch|commit\s+suggestion|resolve\s+conflicts|pencil|edit(?:\s+on\s+the\s+file)?|edit\s+file)\b
  | the\s+[`"'*]*revert[`"'*]*\s+button\b
  | git\s+(?:push|revert|commit)\b
  | push\s+(?:a\s+commit|the\s+fix|to\s+(?:it|the\s+(?:entry|removal|revert)\s+branch))\b
  | (?:revert|merge)\s+(?:it|the\s+revert|the\s+entry)?\s*yourself\b
  | open\s+(?:the\s+|a\s+)?(?:one-file\s+)?(?:entry\s+|removal\s+|revert\s+)?(?:or\s+revert\s+)?pull\s+request\s+yourself\b
  | open\s+a\s+pull\s+request,\s+read\s+the\s+one-file\s+diff\b
"""
_THREE_DOT_TO_REVERT = r"use\s+the\s+three-dot\s+menu\b[^.;!?]*\brevert\b"
_THREE_DOT_MENU = r"use\s+the\s+three-dot\s+menu\b"
_BANNED_VERB = _BANNED_VERB_CORE + r"  | " + _THREE_DOT_TO_REVERT + "\n"
_NEGATED_VERB = _BANNED_VERB_CORE + r"  | " + _THREE_DOT_MENU + "\n"
_NEGATED_CLAUSE = re.compile(
    r"(?ix)\b(?:do\s+not|don't|never|(?<!why\s)(?<!n't\s)(?<!not\s)not)\s+(?:" + _NEGATED_VERB + r")"
)
_OWNER_PUSH_INSTRUCTION = re.compile(r"(?ix)\b(?:" + _BANNED_VERB + r")")


def _owner_push_instructions(text: str) -> list[str]:
    flat = " ".join(text.split())
    return [m.group(0) for m in _OWNER_PUSH_INSTRUCTION.finditer(_NEGATED_CLAUSE.sub(" ", flat))]


@pytest.mark.parametrize("line", [
    "Tap Revert on the merged pull request.", "press **Revert**", "Click revert.", "hit `Revert`", 'select "Revert"',
    "Then use the Revert button.", "On the PR, the Revert button undoes it.", "Run git push.", "git revert HEAD",
    "push a commit to fix it", "push to the entry branch", "revert it yourself", "merge the revert yourself",
    "open the removal pull request yourself", "Open the entry pull request yourself.", "tap Update branch",
    "press Commit suggestion", "click Resolve conflicts", "tap the pencil to edit", "Undo: tap Revert, then merge it.",
    "Don't wait and tap Revert.", "If test is not green tap Revert.", "Never mind the agent and tap Update branch.",
    "Tap Edit on the file.", "Use the three-dot menu, then Revert.",
    "Do not use the three-dot menu, then tap Revert.", "Never use the three-dot menu, just tap Revert.",
    "Why not tap Revert?", "Don't not tap Revert.",
])
def test_owner_push_instruction_regex_catches_paraphrases(line):
    assert _owner_push_instructions(line), line


@pytest.mark.parametrize("line", [
    "You do not use the Revert button and you do not push to it.", "Never push to the entry branch.",
    "never open the entry pull request yourself", "Never tap Update branch, Commit suggestion, Resolve conflicts or the pencil Edit.",
    "Do not tap Revert.", "An agent opens the removal pull request; you approve and merge it.",
])
def test_owner_push_instruction_regex_allows_prohibitions(line):
    assert _owner_push_instructions(line) == [], line


def test_gate_exception_guide_has_no_owner_opened_path():
    """MF3 / MF4 / MF11 / N1 / re-check 4: the phone guide offers Path A or nothing and never tells the owner to push."""
    guide = (ROOT / "docs" / "integration" / "R0-TV-GATE-EXCEPTION.md").read_text()
    assert _owner_push_instructions(guide) == []
    lowered = " ".join(guide.lower().split())
    for need in ("after codeowners is on main", "never push to the entry branch", "never open the entry pull request yourself",
                 "--owner-words-source", "owner_words_source", "goes red on main and on every pull request",
                 "not the setup yes", "printable ascii",
                 "ask an agent to open the removal or revert pull request", "you do not use the revert button",
                 "no owner-opened route, for the entry or for its removal",
                 "update branch, commit suggestion, resolve conflicts or the pencil edit",
                 "assumption: github behaviour, not tested", "since 42ec07b (pr #16 merge, 2026-11-14 12:04 pm ct)"):
        assert need in lowered, need


# --------------------------------------------------------------------------- MF1: the whole file passes with a valid live entry

_WHOLE_FILE_NESTED = False  # set True only on the fresh module object the nested run imports


class _RepointGate:
    """Nested-run plugin: repoint the fresh module's GATE_PATH at a copied gate file; record every report."""

    def __init__(self, gate_path, outer_module):
        self.gate_path = gate_path
        self.outer_module = outer_module
        self.items = []
        self.reports = []
        self.patched = []

    def pytest_collection_finish(self, session):
        self.items = list(session.items)
        for module in {item.module for item in session.items}:
            assert module is not self.outer_module, "nested run reused the outer module; refusing to patch it"
            module.GATE_PATH = self.gate_path
            module._WHOLE_FILE_NESTED = True
            self.patched.append(module)

    def pytest_runtest_logreport(self, report):
        self.reports.append(report)


def _run_this_file_against(gate_path):
    import di_offline_guard
    outer = sys.modules[__name__]
    plugin = _RepointGate(gate_path, outer)
    saved = dict(di_offline_guard._state)
    try:
        code = pytest.main([str(Path(__file__).resolve()), "-q", "-p", "no:cacheprovider", "--import-mode=importlib",
                            "-W", "ignore::pytest.PytestAssertRewriteWarning"], plugins=[plugin])
    finally:
        di_offline_guard._state.update(saved)
    assert outer.GATE_PATH == ROOT / "docs" / "integration" / "di-enrollment-gate.json"
    assert plugin.patched and all(m.GATE_PATH == gate_path for m in plugin.patched)
    calls = [r for r in plugin.reports if r.when == "call"]
    failed = sorted({r.nodeid.split("::", 1)[1] for r in plugin.reports if r.failed})
    skipped = [r.nodeid for r in plugin.reports if r.skipped]
    passed = [r.nodeid for r in calls if r.passed]
    return code, plugin.items, passed, failed, skipped


def _copied_gate_with_entry(tmp_path, recorded_on, trial_end):
    gate = _no_entry_gate()
    gate["owner_exceptions"] = [ox.build_entry(owner_words=WORDS, owner_words_source=(
        f"Ben, directly in GUPPI Lead's chat, {recorded_on.isoformat()} 09:00 CT"),
        recorded_on=recorded_on.isoformat(), trial_end=trial_end.isoformat())]
    path = tmp_path / "di-enrollment-gate.json"
    path.write_text(json.dumps(gate, indent=2) + "\n")
    return path


def test_whole_file_passes_against_a_copied_gate_with_a_valid_live_entry(tmp_path):
    """MF1 proof: copy the gate file, add a valid entry (real Chicago date), run this whole file against it: 0 failures."""
    if _WHOLE_FILE_NESTED:
        return  # this is the nested copy of this test; the outer run asserts on the nested results
    live_before = GATE_PATH.read_text()
    today = ox.today_chicago()
    gate_path = _copied_gate_with_entry(tmp_path, today, today + timedelta(days=14))
    ox.validate_gate(json.loads(gate_path.read_text()), today=today)
    assert json.loads(gate_path.read_text())["owner_exceptions"]
    code, items, passed, failed, skipped = _run_this_file_against(gate_path)
    assert GATE_PATH.read_text() == live_before
    assert failed == [] and skipped == []
    assert int(code) == 0
    assert len(items) >= 60 and len(passed) == len(items)


def test_whole_file_negative_control_an_expired_copied_entry_fails_only_the_live_test(tmp_path):
    """Control for the proof above: the repointing reaches the live-file test and nothing else depends on the live entry."""
    if _WHOLE_FILE_NESTED:
        return
    today = ox.today_chicago()
    gate_path = _copied_gate_with_entry(tmp_path, today - timedelta(days=20), today - timedelta(days=1))
    code, items, passed, failed, skipped = _run_this_file_against(gate_path)
    assert failed == ["test_live_gate_validates_against_the_real_chicago_date"]
    assert skipped == [] and int(code) != 0
    assert len(passed) == len(items) - 1


def test_fp2_guide_need_assert_is_not_duplicated():
    """The 'assert need in lowered' line in the guide test must not be repeated (spot-check 5)."""
    text = Path(__file__).read_text()
    assert "        assert need in lowered, need\n        assert need in lowered, need" not in text


def test_fp2_owner_words_source_validator_is_single_sourced():
    """src and tools both import one owner_words_source module."""
    from guppi.r0_gate.owner_words_source import check_owner_words_source
    assert ox.check_owner_words_source is check_owner_words_source
    # The tools wrapper must call that same function (not a second copy of the rules).
    import inspect
    src = inspect.getsource(ox._check_source)
    assert "check_owner_words_source" in src


def test_fp2_owner_words_source_rejects_minute_60():
    """HH:60 matches the stamp's two-digit minute but is not a real time."""
    with pytest.raises(ox.OwnerExceptionError, match="time"):
        ox.validate_gate(_gate(_entry(
            owner_words_source="Ben, directly in GUPPI Lead's chat, 2026-11-18 12:60 CT")), today=TODAY)


def test_fp2_parse_iso_date_and_plain_ascii_are_tested_directly():
    """Pins on the single-source helpers, not only on the gate wrapper."""
    from guppi.r0_gate.owner_words_source import check_plain_ascii, parse_iso_date
    assert parse_iso_date("2026-11-18", "d") == date(2026, 11, 18)
    for bad in (None, 20261118, "20261118", "2026/11/18", "11-18-2026"):
        with pytest.raises(ValueError, match="YYYY-MM-DD"):
            parse_iso_date(bad, "d")
    for bad in ("2026-02-30", "2026-13-01"):
        with pytest.raises(ValueError, match="real calendar"):
            parse_iso_date(bad, "d")
    check_plain_ascii("plain ASCII text", "f")
    with pytest.raises(ValueError, match="hidden"):
        check_plain_ascii("plain\u200btext", "f")
    with pytest.raises(ValueError, match="printable ASCII"):
        check_plain_ascii("café", "f")
    with pytest.raises(ValueError, match="printable ASCII"):
        check_plain_ascii("plain" + chr(127), "f")


def test_fp2_owner_words_bounds_are_exactly_40_and_500():
    assert (ox.OWNER_WORDS_MIN, ox.OWNER_WORDS_MAX) == (40, 500)
    ox.validate_gate(_gate(_entry(owner_words=_filler(40))), today=TODAY)
    ox.validate_gate(_gate(_entry(owner_words=_filler(500))), today=TODAY)
    with pytest.raises(ox.OwnerExceptionError):
        ox.validate_gate(_gate(_entry(owner_words=_filler(39))), today=TODAY)
    with pytest.raises(ox.OwnerExceptionError):
        ox.validate_gate(_gate(_entry(owner_words=_filler(501))), today=TODAY)


def test_fp2_gate_and_entry_must_be_objects():
    with pytest.raises(ox.OwnerExceptionError, match="JSON object"):
        ox.validate_gate(["not", "an", "object"], today=TODAY)
    with pytest.raises(ox.OwnerExceptionError, match="JSON object"):
        ox.validate_gate("nope", today=TODAY)
    with pytest.raises(ox.OwnerExceptionError, match="object"):
        ox.validate_gate({"status": "open", "owner_exceptions": ["not-an-object"]}, today=TODAY)


def test_render_refuses_a_stale_recorded_on(tmp_path):
    """render_gate is the only path that enforces form-time 'recorded_on within one day' (validate_gate(..., form_time=True))."""
    copy_path = tmp_path / "di-enrollment-gate.json"
    copy_path.write_text(json.dumps(_no_entry_gate(), indent=2) + "\n")
    stale = (TODAY - timedelta(days=2)).isoformat()
    with pytest.raises(ox.OwnerExceptionError, match="within one day"):
        ox.render_gate(copy_path, owner_words=WORDS,
                       owner_words_source=f"Ben, directly in GUPPI Lead's chat, {stale} 13:45 CT",
                       recorded_on=stale, trial_end=TRIAL_END.isoformat(), today=TODAY)


def test_cli_validate_checks_the_gate_before_printing_ok(tmp_path, capsys):
    """`_cli validate` must call validate_gate; printing ok without checking must fail this test."""
    path = tmp_path / "gate.json"
    path.write_text(json.dumps(_gate(_entry(owner_words="too short"))))
    rc = ox._cli(["validate", "--gate", str(path), "--today", TODAY.isoformat()])
    captured = capsys.readouterr()
    assert rc == 1
    assert "ok" not in captured.out
    assert "owner_exceptions:" in captured.err


def test_owner_words_source_rejects_an_ip_as_the_channel_name():
    """An IP in the channel (form 'directly in', so the name class can match) must be refused by _IP."""
    with pytest.raises(ox.OwnerExceptionError, match="IP address"):
        ox.validate_gate(_gate(_entry(
            owner_words_source="Ben, directly in 192.168.1.10, 2026-11-18 13:45 CT")), today=TODAY)


def test_owner_words_source_rejects_unicode_digits_in_the_time():
    """Arabic-Indic digits in the time must be refused (the ASCII check); a deleted ASCII check would accept them via Unicode \\d."""
    with pytest.raises(ox.OwnerExceptionError, match="printable ASCII"):
        ox.validate_gate(_gate(_entry(
            owner_words_source="Ben, directly in GUPPI Lead's chat, 2026-11-18 \u0662\u0660:00 CT")), today=TODAY)


def test_hard_cap_accepts_exactly_45_days():
    end = (TODAY + timedelta(days=ox.HARD_CAP_DAYS)).isoformat()
    ox.validate_gate(_gate(_entry(trial_end=end, expires_on=end)), today=TODAY)


def test_form_time_accepts_recorded_on_exactly_one_day_ago():
    yesterday = (TODAY - timedelta(days=1)).isoformat()
    ox.validate_gate(_gate(_entry(recorded_on=yesterday)), today=TODAY, form_time=True)


def test_owner_words_must_be_a_single_line():
    """Leading or trailing space, or a newline, is refused by the single-line rule alone."""
    with pytest.raises(ox.OwnerExceptionError, match="single line"):
        ox.validate_gate(_gate(_entry(owner_words=" " + WORDS)), today=TODAY)
    with pytest.raises(ox.OwnerExceptionError, match="single line"):
        ox.validate_gate(_gate(_entry(owner_words=WORDS + " ")), today=TODAY)
    with pytest.raises(ox.OwnerExceptionError, match="single line"):
        ox.validate_gate(_gate(_entry(owner_words=WORDS + "\nmore")), today=TODAY)
