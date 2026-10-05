"""The blind withheld cases (specification section 13) are exactly the ones pinned before any run.

docs/experiments/02-b-f2-3-withheld-manifest.sha256 was committed before tools/bf23_withheld.py ran a single case; this test
fails if any file of the bundle changes afterwards.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUNDLE = ROOT / "docs" / "experiments" / "02-b-f2-3-withheld"
PINNED = ROOT / "docs" / "experiments" / "02-b-f2-3-withheld-manifest.sha256"


def test_every_pinned_file_of_the_withheld_bundle_is_unchanged():
    lines = PINNED.read_text().splitlines()
    assert len(lines) == 13
    for line in lines:
        digest, name = line.split()
        assert hashlib.sha256((BUNDLE / name).read_bytes()).hexdigest() == digest, name


def test_the_manifest_describes_the_pinned_cases():
    manifest = json.loads((BUNDLE / "manifest.json").read_text())
    cases = json.loads((BUNDLE / "cases.json").read_text())
    assert manifest["cases_sha256"] == hashlib.sha256((BUNDLE / "cases.json").read_bytes()).hexdigest()
    assert manifest["count"] == len(cases) == 47 and manifest["queries"] == sum(len(c["queries"]) for c in cases) == 150
    assert set(manifest["per_case"]) == {c["id"] for c in cases}


FIRST_RUN = ROOT / "docs" / "experiments" / "02-b-f2-3-withheld-first-run.json"


def test_the_first_run_is_recorded_for_exactly_the_pinned_cases():
    record = json.loads(FIRST_RUN.read_text())
    assert record["cases_sha256"] == hashlib.sha256((BUNDLE / "cases.json").read_bytes()).hexdigest()
    s = record["summary"]
    assert (s["queries"], s["errors"], s["conforming"], s["corroborated"]) == (150, [], 150, 52)
    assert s["falsifiers"] == {"WC-12/0": ["headline_2"], "WC-12/1": ["headline_2"],
                               "WC-29/1": ["known_violation"], "WC-30/0": ["known_violation"]}
    assert s["positive_criterion"] == {"corroborated": 35, "pre_registered_code": 30} and s["positive_missed"] == []


def test_the_first_run_reproduces_exactly_on_a_sample_of_cases():
    """Three cases are replayed and every row is compared with the record (the whole run takes about 40 minutes)."""
    import sys
    sys.path.insert(0, str(ROOT / "tools"))
    import bf23_withheld as R
    record = {r["query"]: r for r in json.loads(FIRST_RUN.read_text())["rows"]}
    cases, manifest = R.load()
    for case in (c for c in cases if c["id"] in ("WC-03", "WC-12", "WC-44")):
        for row in R._jsonable(R.run_case(case, manifest)):
            assert row == record[row["query"]], row["query"]
