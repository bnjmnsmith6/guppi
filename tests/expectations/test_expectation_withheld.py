"""Withheld validation of the declared expectation (docs/experiments/02-expectation-contract.md, "Withheld validation protocol").

The cases in tests/fixtures/exp02_withheld/cases.json were authored blind to the implementation, from the declaration and the
vendor documents only, and their sha256 was committed (docs/experiments/02-withheld-manifest.sha256) before any was run.

Two separate comparisons per sample:
* contract conformance: the outcome and unevaluable reasons the declaration requires (worked out by hand by the author)
  against what the engine produced;
* detection quality: the ground truth (is any meaning wrong? is the sample inside the declared applicability?) against the
  outcome.  False negatives the declaration itself cannot see (``identifiable: false``) are reported, not failed.

``tools/exp02_report.py`` prints the full tables.
"""
from __future__ import annotations

import hashlib
from collections import Counter

import pytest

import exp02_support as E

REQUIRED_CATEGORIES = {"control", "near_limit_correct", "near_tolerance_violation", "missing", "stale", "delayed", "invalid",
                       "non_overlapping", "correlated_same_device", "downward_drift", "context"}


@pytest.fixture(scope="module")
def rows():
    return E.run_withheld()


def test_the_withheld_cases_are_exactly_the_pre_registered_ones():
    registered = E.WITHHELD_MANIFEST.read_text().split()[0]
    assert hashlib.sha256(E.WITHHELD.read_bytes()).hexdigest() == registered


def test_the_withheld_set_covers_every_required_category(rows):
    per = Counter(r["category"] for r in rows if r["expected"] is not None)
    assert REQUIRED_CATEGORIES <= set(per) and all(per[c] >= 3 for c in REQUIRED_CATEGORIES), per


def test_every_withheld_sample_gets_exactly_the_outcome_the_declared_contract_requires(rows):
    unexpected = [r for r in rows if r["expected"] is None]
    assert unexpected == [], [(r["case"], r["actual"].subject.raw_seq) for r in unexpected]      # nothing assessed that nobody expected
    disagreements = {(r["case"], r["frame"], r["age"]): (r["want"], r["got"], r["binding_ok"]) for r in rows if not r["conforms"]}
    assert set(disagreements) == set(E.KNOWN_DISCREPANCIES), disagreements


def test_no_unevaluable_input_is_ever_turned_into_a_pass(rows):
    fabricated = [(r["case"], r["frame"], r["age"]) for r in rows
                  if r["want"] is not None and r["want"][0] in ("unevaluable", "no_assessment") and r["got"][0] == "consistent"]
    assert fabricated == []


def test_no_false_positive_inside_the_declared_applicability_and_no_false_negative_it_could_see(rows):
    quality = Counter(r["quality"] for r in rows)
    assert quality["FP"] == 0 and quality["FN"] == 0, [(r["case"], r["frame"], r["age"], r["quality"]) for r in rows
                                                       if r["quality"] in ("FP", "FN")]


def test_the_one_known_discrepancy_is_a_scope_choice_not_an_engine_disagreement():
    """IV-06: applied to the unregistered device's resource, the engine gives exactly the outcome the author expected."""
    import json
    from datetime import datetime
    from guppi.domains.electrical import REAL_POWER_W
    from guppi.expectations import Outcome, evaluate
    data = json.loads(E.WITHHELD.read_text())
    case = next(c for c in data["cases"] if c["id"] == "IV-06")
    world, _, _ = E.documented_world()
    frame = E.encode_withheld_frame(case["frames"][0], datetime.fromisoformat(data["T0"].replace("Z", "+00:00")))
    world.clock.set(frame["received_at"])
    world.kernel.ingest("cw3-collector", frame["payload"])
    [a] = evaluate(world.kernel, REAL_POWER_W, resource_id="hvac.compressor.abcdef", now=E.EVALUATED_AT)
    assert a.outcome is Outcome.UNEVALUABLE and {w.value for _, w, _ in a.unevaluable} == set(case["expected"][0]["unevaluable_reasons"])
    assert a.subject.reasons == ("target_not_authorized",)
