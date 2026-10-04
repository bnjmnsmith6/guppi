"""B-F2-5 invariants as properties: G-1 monotonic, G-2 corroboration-blind, no feedback (read-only), and reproducibility.

G-1 and G-2 are the B-F2-3 proposal's binding invariants (docs/experiments/02-proposal-b-f2-3.md, Part B), property-tested
here as decision 10 asks.
"""
from __future__ import annotations

import ast
import copy
import json
import random
from collections import Counter
from dataclasses import replace
from datetime import datetime, timedelta
from fractions import Fraction
from pathlib import Path

import pytest

import bf25_support as B
import exp02_support as E
import guppi.eligibility.core as G
from guppi.eligibility import AssessmentPlan, Denial, Finding, PlanEntry, Requirement, decide, gate, gate_all
from guppi.expectations import Outcome, Sidedness, evaluate, observation_key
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
    duplicated, permuted, and mixed with foreign and corroborating ones.  Eligible implies actionable, always; perturbing any
    field outside the gate's reference changes no decision; a rejected assessment that bears on the answer always denies; one
    that does not bear on it changes nothing."""
    k = documented[0].kernel
    rng = random.Random(20261004)
    bases = [(prop, *triple(k, E.D1, prop, B.received(n))) for n in (17, 30, 32) for prop in (B.VOLTAGE, B.CURRENT, B.POWER_PCT)]
    stale = [a for n in (17, 32) for prop in (B.VOLTAGE, B.POWER_PCT) for a in triple(k, E.D1, prop, B.received(n), upto=k.last_seq - 1)[2]]
    foreign = [a for a in triple(k, E.D2, B.VOLTAGE, B.received(17))[2]]
    for trial in range(400):
        prop, projection, evidence, assessments = rng.choice(bases)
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
        assert decide(projection, evidence, [_perturb(a, rng) for a in chosen], B.PLAN).decision_id == e.decision_id   # G-2
        bearing = [a for a in stale if prop in B.PLAN.entry(a.expectation_id, a.resource_id).reads]
        forged = rng.choice(assessments)
        bad = rng.choice([rng.choice(bearing), replace(forged, tolerance=forged.tolerance + 1), replace(forged, expectation_version=7)])
        assert not decide(projection, evidence, chosen + [bad], B.PLAN).eligible  # rejected, never combined, never a pass
        unrelated = [a for a in stale + foreign if a.resource_id != E.D1 or prop not in B.PLAN.entry(a.expectation_id, a.resource_id).reads]
        if unrelated:
            assert decide(projection, evidence, chosen + [rng.choice(unrelated)], B.PLAN).decision_id == e.decision_id


# ------------------------------------------------------------------ G-2: corroboration never removes a denial

LAYER = ("internal_consistency_only", "one_sided", "context_assumed", "independent_source", "corroborated_by_meter")


def _perturb(a, rng):
    """Every field the gate's reference leaves out, changed: corroboration, the uncertainty codes (where independence would be
    claimed), the explanations, assumptions and kind, and a later evaluation time."""
    codes = tuple(sorted({c for c in a.uncertainties if rng.random() < 0.5} | {c for c in LAYER if rng.random() < 0.5}))
    return replace(a, corroborates=not a.corroborates, uncertainties=codes, not_distinguished=("claimed independent",),
                   assumptions=(), kind="corroboration", evaluated_at=a.evaluated_at + timedelta(days=rng.randint(1, 30)))


def test_B_F2_5_G2_perturbing_every_corroboration_field_changes_no_decision(documented, monkeypatch):
    k = documented[0].kernel
    asked = [(E.D1, prop, B.received(n)) for n in (17, 30, 32, 35) for prop in (B.VOLTAGE, B.CURRENT, B.POWER_PCT)]
    before = [gate(k, r, p, now=now, plan=B.PLAN).record() for r, p, now in asked]
    original = G.evaluate
    rng = random.Random(7)
    monkeypatch.setattr(G, "evaluate", lambda *args, **kw: tuple(_perturb(a, rng) for a in original(*args, **kw)))
    assert [gate(k, r, p, now=now, plan=B.PLAN).record() for r, p, now in asked] == before


def test_B_F2_5_G2_adding_corroboration_never_removes_a_denial(documented):
    """At the closed limit (frame-32 voltage): a two-sided relation wide enough to agree with the denied sample, applied by the
    plan and required for voltage, its assessments marked corroborating and claiming independence (no
    ``internal_consistency_only``).  It covers the sample, CONSISTENT; the contradiction and every other finding survive."""
    k = documented[0].kernel
    projection, evidence, current = triple(k, E.D1, B.VOLTAGE, B.received(32))
    original = decide(projection, evidence, current, B.PLAN)
    assert Denial.CONTRADICTED in original.codes
    wide = replace(B.PCT, expectation_id=B.PCT.expectation_id + ".wide_two_sided", sidedness=Sidedness.TWO_SIDED, tolerance=Fraction(10**9))
    agreeing = list(evaluate(k, wide, resource_id=E.D1, now=E.EVALUATED_AT, context=E.CONTEXT[E.D1]))
    basis = {tuple(observation_key(evidence[i])) for i in projection.supporting}
    covering = [a for a in agreeing if basis & {tuple(observation_key(i)) for i in a.inputs}]
    assert covering and all(a.outcome is Outcome.CONSISTENT for a in covering)
    claims = [replace(a, corroborates=True, uncertainties=("independent_source",)) for a in agreeing]
    plan = AssessmentPlan(B.PLAN.plan_id, 9, B.PLAN.entries + (PlanEntry(wide, E.D1, dict(E.CONTEXT[E.D1])),),
                          B.PLAN.requirements + (Requirement(E.D1, B.VOLTAGE, frozenset({wide.expectation_id})),))
    for supplied, p in ((current + claims, B.PLAN), (current + claims, plan), (claims + [replace(a, corroborates=True) for a in current], plan)):
        e = decide(projection, evidence, supplied, p)
        assert not e.eligible and Denial.CONTRADICTED in e.codes
        assert {(f.code, f.basis, f.implicated) for f in original.findings} <= {(f.code, f.basis, f.implicated) for f in e.findings}


def test_B_F2_5_G2_the_gate_names_no_corroboration_field():
    """It never names ``corroborates``, a Standing, an independence claim, ``can_corroborate`` or ``assessment_id`` (whose
    record includes ``corroborates``), not even as a string for ``getattr``; and it reads ``uncertainties`` only on the
    supporting observations (``b``), on the projection, and on an observation reference whose fields are type-checked
    (``obs``, in ``_ref_malformed``): the kernel's stored codes, never an assessment's."""
    forbidden = {"corroborates", "can_corroborate", "CORROBORATED", "Standing", "standing", "Independence", "independence",
                 "assessment_id"}
    for path in sorted(SRC.glob("*.py")):
        tree = ast.parse(path.read_text())
        names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)} \
            | {a.name for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
        assert not names & forbidden, (path.name, names & forbidden)
        dynamic = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("getattr", "vars")]
        assert all(isinstance(c, ast.Constant) and c.value in ("resource_id",) for n in dynamic for c in n.args[1:2]), path.name
        reads = {n.value.id if isinstance(n.value, ast.Name) else type(n.value).__name__
                 for n in ast.walk(tree) if isinstance(n, ast.Attribute) and n.attr == "uncertainties"}
        assert reads <= {"b", "obs", "projection"}, (path.name, reads)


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
    """Seeded: gate, gate_all and decide at random instants, horizons (stale ones too), targets and plans, in a fresh documented
    world and a fresh split world.  Nothing the kernel holds changes, and nothing handed to ``decide`` is changed."""
    rng = random.Random(41)
    plans = (B.PLAN, B.cw3_plan(required=frozenset()), B.cw3_plan(context={}), B.cw3_plan(version=3))
    targets = (B.VOLTAGE, B.CURRENT, B.POWER_PCT, B.POWER_W, "discharge_line_temp_c")
    for world in (E.documented_world()[0], B.split_world()[0]):
        k = world.kernel
        before = _state(k)
        for _ in range(12):
            now, upto, plan = B.received(rng.choice(B.FRAMES), rng.randint(0, 600)), rng.randint(k.last_seq - 20, k.last_seq), rng.choice(plans)
            resource, prop = rng.choice((E.D1, E.D2)), rng.choice(targets)
            supplied = triple(k, resource, prop, now, upto=upto, plan=plan)
            kept = copy.deepcopy(supplied)
            mixed = supplied[2] + rng.sample(supplied[2], k=min(2, len(supplied[2])))
            decide(supplied[0], supplied[1], mixed, plan)
            assert supplied == kept
            gate(k, resource, prop, now=now, plan=plan, upto_seq=upto)
            if rng.random() < 0.25:
                gate_all(k, now=now, plan=plan, upto_seq=upto)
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
