"""DI-AC3: the withheld cases are exactly what the separate author delivered (hash committed in 585504f, before any implementation),
they were run once (``first_run.json``, frozen by its own hash), and the current implementation still produces the recorded results
(``results.json``).  A miss is recorded as a miss; no expectation is ever edited here."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from di_withheld_runner import run_document

DIR = Path(__file__).parent / "withheld"
CASES_SHA256_AT_FREEZE = "9294ca4e297ab48cfe348c0c7446030dd98c90de8e03bc923bc7b16cd512e309"


def _doc():
    return json.loads((DIR / "cases.json").read_text())


def test_cases_are_exactly_what_the_author_delivered():
    assert hashlib.sha256((DIR / "cases.json").read_bytes()).hexdigest() == CASES_SHA256_AT_FREEZE
    assert (DIR / "cases.sha256").read_text().split()[0] == CASES_SHA256_AT_FREEZE
    assert [c["id"] for c in _doc()["cases"]] == [f"X{i:02d}" for i in range(1, 21)]


def test_first_run_record_is_frozen():
    recorded = (DIR / "first_run.sha256").read_text().split()[0]
    assert hashlib.sha256((DIR / "first_run.json").read_bytes()).hexdigest() == recorded


def test_current_results_match_the_recorded_results():
    current = run_document(_doc())
    recorded = json.loads((DIR / "results.json").read_text())["rows"]
    assert current == recorded
