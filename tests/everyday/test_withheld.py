"""O-10: the withheld cases are frozen, were run, and the record of what happened cannot drift.  Both runs (before and after the one recorded
simulator fix) are on file; a miss is a miss and stays a miss in the record."""
import hashlib
import json
from pathlib import Path

from withheld_runner import run_file

DIR = Path(__file__).parent / "withheld"
CASES = DIR / "cases.json"
SHA256_AT_FREEZE = "565778be27017540eb8c0717aa24bc201c89afe9b4899c78b928e261622c11e1"        # commit d438661, before any execution


def test_the_withheld_cases_are_exactly_what_the_author_delivered():
    assert hashlib.sha256(CASES.read_bytes()).hexdigest() == SHA256_AT_FREEZE
    assert (DIR / "cases.sha256").read_text().split()[0] == SHA256_AT_FREEZE
    doc = json.loads(CASES.read_text())
    assert [c["id"] for c in doc["cases"]] == [f"W{i:02d}" for i in range(1, 16)]
    assert all(isinstance(c["expected"], str) and " or " not in c["expected"] for c in doc["cases"])


def test_the_first_run_is_on_file_and_missed_exactly_w08_and_w12():
    first = json.loads((DIR / "first_run.json").read_text())
    assert len(first) == 15 and sorted(r["id"] for r in first if not r["ok"]) == ["W08", "W12"]
    assert {r["id"]: r["token"] for r in first}["W08"] == "unchanged"


def test_running_the_frozen_cases_again_reproduces_the_recorded_results():
    recorded = json.loads((DIR / "results.json").read_text())
    again = run_file(CASES)
    assert json.loads(json.dumps(again, sort_keys=True)) == recorded
    assert sorted(r["id"] for r in again if not r["ok"]) == ["W12"]            # 14 of 15 met; W12 is the recorded miss, judged an author error
