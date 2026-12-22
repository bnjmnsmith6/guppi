"""Wave 15 boundary tests for the R0 modules no open PR touches: ha_lint.load_package and exception_check.load_gate.

Reproduced on main f7d3ea7:
- ha_lint.load_package accepts the non-standard JSON constants NaN, Infinity and -Infinity, although it documents that
  floats are refused (YAML and JSON read floats differently). A package whose description, alias or id is NaN then
  lints clean (check_text == [] and lint == []).
- ha_lint.load_package and exception_check.load_gate raise RecursionError (not ValueError) on deeply nested JSON.
- exception_check.load_gate keeps the last of duplicate keys, so a gate file that says "status": "closed" and later
  "status": "open" (or an empty and then a valid owner_exceptions) loads as open with a valid entry.
- exception_check.load_gate blocks forever when the gate path is a FIFO.
Synthetic data only. Never reads or writes the live gate file.
"""
from __future__ import annotations

import json
import os
import signal
import sys
from datetime import date
from pathlib import Path

import pytest

from guppi.r0 import exception_check as ox
from guppi.r0 import ha_lint as L

REPO = Path(__file__).resolve().parents[3]
PACKAGE = REPO / "src" / "guppi" / "r0" / "ha" / "guppi_r0_package.yaml"
LIVE_GATE = REPO / "docs" / "integration" / "di-enrollment-gate.json"
TODAY = date(2026, 11, 18)
WORDS = (
    "I am recording a temporary read-only exception for one non-DI source, "
    "id r0.ha_tv_readonly, property media_state only, no consumer, a separate "
    "kernel database, ending on the trial end date."
)
ENTRY = {
    "exception_id": "R0-TV",
    "gate": "DI-ENROLL-GATE-1",
    "recorded_on": "2026-11-18",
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
    "trial_end": "2026-12-02",
    "expires_on": "2026-12-02",
}
CONSTANTS = ["NaN", "Infinity", "-Infinity"]
DEEP = '{"a":' + "[" * 100_000 + "]" * 100_000 + "}"


def _gate_text() -> str:
    gate = json.loads(LIVE_GATE.read_text())
    gate["status"] = "open"
    gate["owner_exceptions"] = [dict(ENTRY)]
    return json.dumps(gate)


def _after_open_brace(text: str, prefix: str) -> str:
    return prefix + text[text.index("{") + 1:]


class _Timeout(Exception):
    pass


def _within(seconds: int, fn):
    def handler(signum, frame):
        raise _Timeout()

    old = signal.signal(signal.SIGALRM, handler)
    signal.alarm(seconds)
    try:
        return fn()
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)


# ---- ha_lint ---------------------------------------------------------------------------------------------------------

def test_the_shipped_package_still_loads_and_lints_clean():
    text = PACKAGE.read_text()
    doc = L.load_package(text)
    assert L.check_text(text) == []
    assert L.lint(doc) == []


@pytest.mark.parametrize("constant", CONSTANTS)
def test_load_package_refuses_non_standard_json_constants(constant):
    with pytest.raises(ValueError):
        L.load_package('{"a": ' + constant + "}")


@pytest.mark.parametrize("constant", CONSTANTS)
@pytest.mark.parametrize("field", ["description", "alias", "id"])
def test_a_package_with_a_constant_in_place_of_a_text_field_is_refused(field, constant):
    text = PACKAGE.read_text()
    original = json.dumps(json.loads(text)["automation"][0][field])
    assert original in text
    with pytest.raises(ValueError):
        L.load_package(text.replace(original, constant, 1))


def test_load_package_refuses_deep_nesting_with_value_error():
    with pytest.raises(ValueError):
        L.load_package(DEEP)


def test_load_package_still_refuses_floats_duplicates_and_unicode_escapes():
    for text in ['{"a": 1.0}', '{"a": 1, "a": 2}', '{"a": "\\u0041"}', "[]", "{"]:
        with pytest.raises(ValueError):
            L.load_package(text)


# ---- exception_check.load_gate ---------------------------------------------------------------------------------------

def test_load_gate_reads_a_valid_fixture_gate_unchanged(tmp_path):
    path = tmp_path / "gate.json"
    path.write_text(_gate_text())
    gate = ox.load_gate(path)
    assert gate == json.loads(_gate_text())
    assert ox.valid_entry(gate, TODAY)["source_id"] == "r0.ha_tv_readonly"


def test_load_gate_still_reads_a_gate_reached_through_a_symlink(tmp_path):
    real = tmp_path / "real.json"
    real.write_text(_gate_text())
    link = tmp_path / "link.json"
    link.symlink_to(real)
    assert ox.load_gate(link) == json.loads(_gate_text())


def test_duplicate_status_closed_then_open_is_refused(tmp_path):
    path = tmp_path / "gate.json"
    text = _after_open_brace(_gate_text(), '{"status": "closed", ')
    assert '"status": "open"' in text
    path.write_text(text)
    # main f7d3ea7: last key wins, the gate loads as open and the entry is valid.
    with pytest.raises(ValueError):
        ox.load_gate(path)


def test_duplicate_owner_exceptions_empty_then_valid_is_refused(tmp_path):
    path = tmp_path / "gate.json"
    path.write_text(_after_open_brace(_gate_text(), '{"owner_exceptions": [], '))
    with pytest.raises(ValueError):
        ox.load_gate(path)


def test_duplicate_key_inside_the_entry_is_refused(tmp_path):
    path = tmp_path / "gate.json"
    text = _gate_text().replace('"mode": "read-only"', '"mode": "control", "mode": "read-only"', 1)
    assert text.count('"mode"') == 2
    path.write_text(text)
    with pytest.raises(ValueError):
        ox.load_gate(path)


def test_escaped_spelling_of_a_duplicate_key_is_refused(tmp_path):
    path = tmp_path / "gate.json"
    path.write_text(_after_open_brace(_gate_text(), '{"\\\\u0073tatus": "closed", '))
    with pytest.raises(ValueError):
        ox.load_gate(path)


@pytest.mark.parametrize("constant", CONSTANTS)
def test_load_gate_refuses_non_standard_json_constants(tmp_path, constant):
    path = tmp_path / "gate.json"
    path.write_text(_after_open_brace(_gate_text(), '{"x_note": ' + constant + ", "))
    with pytest.raises(ValueError):
        ox.load_gate(path)


def test_load_gate_refuses_deep_nesting_with_value_error(tmp_path):
    path = tmp_path / "gate.json"
    path.write_text(DEEP)
    with pytest.raises(ValueError):
        ox.load_gate(path)


def test_load_gate_refuses_a_fifo_instead_of_blocking(tmp_path):
    path = tmp_path / "gate.json"
    os.mkfifo(path)
    with pytest.raises(ValueError):
        _within(3, lambda: ox.load_gate(path))


def test_load_gate_refuses_a_directory(tmp_path):
    path = tmp_path / "gate.json"
    path.mkdir()
    with pytest.raises((OSError, ValueError)):
        ox.load_gate(path)


def test_load_gate_keeps_raising_on_truncated_and_non_utf8_files(tmp_path):
    path = tmp_path / "gate.json"
    path.write_bytes(b'{"status": "open"')
    with pytest.raises(ValueError):
        ox.load_gate(path)
    path.write_bytes(b'{"a": "\xff"}')
    with pytest.raises(ValueError):
        ox.load_gate(path)
    with pytest.raises(OSError):
        ox.load_gate(tmp_path / "missing.json")


def test_recursion_limit_is_the_default():
    assert sys.getrecursionlimit() >= 1000
