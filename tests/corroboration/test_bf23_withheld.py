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
