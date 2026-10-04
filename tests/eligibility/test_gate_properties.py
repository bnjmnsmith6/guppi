"""B-F2-5 invariants as properties: G-1 monotonic, G-2 corroboration-blind, no feedback (read-only), and reproducibility.

G-1 and G-2 are the B-F2-3 proposal's binding invariants (docs/experiments/02-proposal-b-f2-3.md, Part B), property-tested
here as decision 10 asks.
"""
from __future__ import annotations

import ast
import json
import random
from collections import Counter
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import pytest

import bf25_support as B
import exp02_support as E
import guppi.eligibility.core as G
from guppi.eligibility import Denial, Finding, decide, gate, gate_all
from guppi.expectations import Sidedness, evaluate
from guppi.expectations.evidence import observations
from guppi.kernel import Reason, Status

SRC = Path(__file__).resolve().parents[2] / "src" / "guppi" / "eligibility"


def triple(k, resource, prop, now, upto=None, plan=B.PLAN):
    upto = k.last_seq if upto is None else upto
    projection = k.project(resource, prop, now=now, upto_seq=upto)
    evidence = {r.obs_id: r for r in observations(k, resource, prop, now=now, upto_seq=upto)}
    assessments = [a for e in plan.entries if e.resource_id == resource and prop in e.reads
                   for a in evaluate(k, e.expectation, resource_id=resource, now=E.EVALUATED_AT, context=dict(e.context), upto_seq=upto)]
    return projection, evidence, assessments


# ------------------------------------------------------------------ G-1: an answer the kernel does not authorise is never eligible

def _grid(documented, online, split):
    world, _, _ = documented
    for n in (15, 17, 28, 30, 32, 35):
        yield "documented", world.kernel, B.received(n), None, B.PLAN
    world, _, horizon = online
    for n in (9, 17, 28, 30, 32, 35):
        yield "online", world.kernel, B.received(n), horizon[n], B.PLAN
    world, _, _, believed_at = split
    for upto in (believed_at, None):
        for n in (17, 25, 30, 32, 35):
            yield "split", world.kernel, B.received(n), upto, B.PLAN


def test_B_F2_5_G1_no_real_answer_the_kernel_denies_is_ever_eligible(documented, online, split):
    seen: Counter = Counter()
    for label, k, now, upto, plan in _grid(documented, online, split):
        for e in gate_all(k, now=now, plan=plan, upto_seq=upto):
            p = k.project(e.resource_id, e.property, now=now, upto_seq=upto)     # the kernel's answer, asked independently
            assert (e.kernel_status, e.kernel_actionable, e.kernel_uncertainties, e.upto_seq, e.now) == \
                (p.status, p.actionable, p.uncertainties, p.upto_seq, p.now)
            assert not e.eligible or p.actionable                                 # G-1
            assert (Denial.KERNEL_NOT_ACTIONABLE in e.codes) == (not p.actionable)
            seen["eligible" if e.eligible else "denied, actionable" if p.actionable else "denied, not actionable"] += 1
            seen.update(c.value for c in e.codes)
    assert seen["eligible"] and seen["denied, actionable"] and seen["denied, not actionable"]          # not vacuous
    assert {"contradicted", "required_assessment_unevaluable", "meaning_uncorroborated", "kernel_not_actionable"} <= set(seen)


def test_B_F2_5_G1_holds_on_the_withheld_cases():
    """Every withheld case's world (authored blind for the first slice), asked at each of its frames' receipts."""
    data = json.loads(E.WITHHELD.read_text())
    t0 = datetime.fromisoformat(data["T0"].replace("Z", "+00:00"))
    denied_while_actionable = 0
    for case in data["cases"][::4]:                                               # every fourth case, across all categories
        world, receipts, plan = B.withheld_world(case, t0)
        for at in receipts:
            for e in gate_all(world.kernel, now=at + timedelta(seconds=1), plan=plan):
                assert not e.eligible or e.kernel_actionable, (case["id"], e.resource_id, e.property)
                denied_while_actionable += e.kernel_actionable and not e.eligible
        world.kernel.close()
    assert denied_while_actionable


def test_B_F2_5_G1_under_random_inputs_to_the_pure_core(documented):
    """Seeded: real projections with their actionability, status and uncertainties perturbed, and real assessments subset,
    duplicated, permuted, and mixed with stale, foreign, forged and corroborating ones.  Eligible implies actionable, always; a
    rejected assessment that bears on the answer always denies; flipping every corroboration flag changes no decision."""
    k = documented[0].kernel
    rng = random.Random(20261004)
    bases = [triple(k, E.D1, prop, B.received(n)) for n in (17, 30, 32) for prop in (B.VOLTAGE, B.CURRENT, B.POWER_PCT)]
    stale = [a for n in (17, 32) for a in triple(k, E.D1, B.VOLTAGE, B.received(n), upto=k.last_seq - 1)[2]]
    foreign = [a for a in triple(k, E.D2, B.VOLTAGE, B.received(17))[2]]
    for trial in range(300):
        projection, evidence, assessments = rng.choice(bases)
        projection = replace(projection, actionable=rng.random() < 0.5, status=rng.choice(list(Status)),
                             uncertainties=tuple(u for u in Reason if rng.random() < 0.1))
        chosen = [a for a in assessments if rng.random() < 0.8]
        chosen += rng.sample(chosen, k=min(len(chosen), rng.randint(0, 3)))
        chosen += [replace(a, corroborates=True) for a in rng.sample(assessments, k=min(len(assessments), rng.randint(0, 3)))]
        chosen += rng.sample(foreign, k=rng.randint(0, 2))
        rng.shuffle(chosen)
        e = decide(projection, evidence, chosen, B.PLAN)
        assert not e.eligible or projection.actionable, trial                     # G-1
        assert (Denial.KERNEL_NOT_ACTIONABLE in e.codes) == (not projection.actionable)
        flipped = decide(projection, evidence, [replace(a, corroborates=not a.corroborates) for a in chosen], B.PLAN)
        assert flipped.decision_id == e.decision_id                               # G-2
        forged = rng.choice(assessments)
        bad = rng.choice([rng.choice(stale), replace(forged, tolerance=forged.tolerance + 1), replace(forged, expectation_version=7)])
        assert not decide(projection, evidence, chosen + [bad], B.PLAN).eligible  # rejected, never combined, never a pass


# ------------------------------------------------------------------ G-2: corroboration never removes a denial

def _flip(results):
    return tuple(replace(a, corroborates=not a.corroborates) for a in results)


def test_B_F2_5_G2_flipping_every_corroboration_flag_changes_no_decision(documented, monkeypatch):
    k = documented[0].kernel
    asked = [(E.D1, prop, B.received(n)) for n in (17, 30, 32, 35) for prop in (B.VOLTAGE, B.CURRENT, B.POWER_PCT)]
    before = [gate(k, r, p, now=now, plan=B.PLAN).record() for r, p, now in asked]
    original = G.evaluate
    monkeypatch.setattr(G, "evaluate", lambda *args, **kw: _flip(original(*args, **kw)))
    assert [gate(k, r, p, now=now, plan=B.PLAN).record() for r, p, now in asked] == before


def test_B_F2_5_G2_adding_corroboration_never_removes_a_denial(documented):
    """At the closed limit (frame-32 voltage): corroborating copies of every assessment, and a two-sided relation that agrees,
    applied by the plan or not.  The contradiction and every other finding survive; at most findings are added."""
    k = documented[0].kernel
    projection, evidence, current = triple(k, E.D1, B.VOLTAGE, B.received(32))
    original = decide(projection, evidence, current, B.PLAN)
    assert Denial.CONTRADICTED in original.codes
    two_sided = replace(B.PCT, expectation_id=B.PCT.expectation_id + ".two_sided_claim", sidedness=Sidedness.TWO_SIDED)
    agreeing = list(evaluate(k, two_sided, resource_id=E.D1, now=E.EVALUATED_AT, context=E.CONTEXT[E.D1]))
    claims = [replace(a, corroborates=True) for a in current + agreeing]
    with_plan = B.cw3_plan()
    with_plan = replace(with_plan, entries=with_plan.entries + (B.PlanEntry(two_sided, E.D1, dict(E.CONTEXT[E.D1]), frozenset()),))
    for supplied, plan in ((current + claims, B.PLAN), (current + claims, with_plan), (claims, with_plan)):
        e = decide(projection, evidence, supplied, plan)
        assert not e.eligible and Denial.CONTRADICTED in e.codes
        assert {(f.code, f.basis, f.implicated) for f in original.findings} <= {(f.code, f.basis, f.implicated) for f in e.findings}


def test_B_F2_5_G2_the_gate_names_no_corroboration_field():
    """It never reads ``corroborates``, a Standing, an independence claim, ``can_corroborate`` or ``assessment_id`` (whose
    record includes ``corroborates``), and never an assessment's ``uncertainties``."""
    forbidden = {"corroborates", "can_corroborate", "CORROBORATED", "Standing", "standing", "Independence", "independence",
                 "assessment_id"}
    for path in sorted(SRC.glob("*.py")):
        tree = ast.parse(path.read_text())
        names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)} \
            | {a.name for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
        assert not names & forbidden, (path.name, names & forbidden)
    gate_tree = ast.parse((SRC / "core.py").read_text())
    reads = {(n.value.id, n.attr) for n in ast.walk(gate_tree) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)}
    assert ("a", "uncertainties") not in reads                                      # only observations' stored kernel codes are read


# ------------------------------------------------------------------ no feedback: gating changes nothing

def _state(k):
    tables = [r[0] for r in k._conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")]
    return {
        "last_seq": k.last_seq, "chain": k.verify_chain(), "events": k.events(), "mappings": [k.mapping_status(i) for i in range(1, k.last_seq + 1)],
        "rows": {t: k._conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables},
        "projections": [p for n in (17, 32) for p in k.project_all(now=B.received(n))],
        "assessments": [a.assessment_id for a in E.assess(k)],
    }


def test_B_F2_5_gating_writes_nothing_and_changes_no_projection_mapping_or_assessment():
    world, _, _ = E.documented_world()
    k = world.kernel
    before = _state(k)
    supplied = triple(k, E.D1, B.VOLTAGE, B.received(32))
    records = [a.record() for a in supplied[2]]
    for n in (17, 30, 32, 35):
        gate_all(k, now=B.received(n), plan=B.PLAN)
        gate_all(k, now=B.received(n), plan=B.PLAN, upto_seq=k.last_seq - 1)
    decide(*supplied, B.PLAN)
    assert [a.record() for a in supplied[2]] == records
    assert _state(k) == before


# ------------------------------------------------------------------ reproducible

def test_B_F2_5_decisions_reproduce_across_worlds_and_a_rebuild(tmp_path):
    first, _, _ = E.documented_world()
    second, _, _ = E.documented_world()
    ids = [e.decision_id for n in (17, 32) for e in gate_all(first.kernel, now=B.received(n), plan=B.PLAN)]
    assert ids == [e.decision_id for n in (17, 32) for e in gate_all(second.kernel, now=B.received(n), plan=B.PLAN)]
    rebuilt = first.kernel.rebuild_into(tmp_path / "rebuilt.db")
    try:
        assert ids == [e.decision_id for n in (17, 32) for e in gate_all(rebuilt, now=B.received(n), plan=B.PLAN)]
    finally:
        rebuilt.close()


def test_B_F2_5_the_decision_type_refuses_an_eligible_answer_the_kernel_does_not_authorise(documented):
    e = gate(documented[0].kernel, E.D1, B.VOLTAGE, now=B.received(17), plan=B.PLAN)
    assert e.eligible
    with pytest.raises(RuntimeError):
        replace(e, kernel_actionable=False)
    with pytest.raises(RuntimeError):
        replace(e, findings=(Finding(Denial.CONTRADICTED),))
