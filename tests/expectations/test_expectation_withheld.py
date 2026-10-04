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
import json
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


def test_the_first_run_results_are_preserved_and_reproduced_exactly(rows):
    """Owner decision 5: the first-run withheld results are preserved (docs/experiments/02-withheld-first-run.json) and the
    current code reproduces every outcome and every first-run label exactly."""
    first = json.loads(E.FIRST_RUN.read_text())
    assert first["cases_sha256"] == E.WITHHELD_MANIFEST.read_text().split()[0]
    assert [(f["case"], f["frame"], f["age"], f["got"][0], tuple(f["got"][1]), f["quality"]) for f in first["rows"]] == \
           [(r["case"], r["frame"], r["age"], r["got"][0], r["got"][1], r["first_run_quality"]) for r in rows]


def test_known_error_budget_violations_are_reported_separately_never_as_ordinary_evidence(rows):
    """Owner decision 5: a sample whose author states the measurement-error budget is violated (right meanings, outside the
    declared applicability) is reported as such, not counted as a true negative or an in-scope false positive."""
    budget = [r for r in rows if r["known_violation"] == "error_budget"]
    assert {(r["case"], r["frame"], r["age"]) for r in budget if r["actual"] is not None} == {
        ("NL-04", "f1", 24), ("NL-04", "f1", 0), ("NL-05", "f1", 0), ("NT-04", "f1", 48), ("NT-04", "f1", 24),
        ("NT-05", "f1", 0), ("NT-07", "f1", 0)}
    assert all(r["quality"].startswith("OUTSIDE_BUDGET_") for r in budget if r["actual"] is not None)
    assert Counter(r["quality"] for r in budget if r["actual"] is not None) == {"OUTSIDE_BUDGET_CONTRADICTED": 3,
                                                                                "OUTSIDE_BUDGET_CONSISTENT": 4}
    changed = [r for r in rows if r["quality"] != r["first_run_quality"]]
    assert {(r["case"], r["frame"], r["age"]) for r in changed} == {(r["case"], r["frame"], r["age"]) for r in budget
                                                                    if r["actual"] is not None}
    in_scope = Counter(r["quality"] for r in rows if r["known_violation"] != "error_budget")
    assert (in_scope["TP"], in_scope["FP"], in_scope["FN"], in_scope["FN_unidentifiable"], in_scope["TN"]) == (11, 0, 0, 30, 65)
