"""B-F2-3 changes nothing it must not (specification sections 11 and 12, C-5 and the regression falsifiers):

* B-F2-5 stays corroboration-blind and monotonic: it never imports B-F2-3, a B-F2-3 assessment handed to ``decide`` can only
  add a denial, and the eligibility of every target is identical with and without the meters' traffic;
* the meter's own target is never eligible (its meaning is marked ``requires_corroboration``);
* the kernel, the eligibility gate and the domain declarations are unchanged since main; the expectation layer changed only
  so that CORROBORATED requires the observation to be the subject (no outcome changes);
* B-F2-3 reads the kernel through its public interface only.
"""
from __future__ import annotations

import ast
import shutil
import subprocess
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest

import bf23_support as B
import bf23_world as W
import bf25_support as G
from guppi.eligibility import Denial, decide, gate_all
from guppi.expectations import Standing, observation_key, standing
from guppi.expectations.evidence import observations

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src" / "guppi"
MAIN = "21d815b"


def _imports(path: Path) -> set[str]:
    out = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            out |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            out.add(("." * node.level) + (node.module or ""))
    return out


def test_the_eligibility_gate_never_imports_b_f2_3():
    for path in (SRC / "eligibility").glob("*.py"):
        assert not any("corroboration" in m for m in _imports(path)), path


def test_b_f2_3_reads_the_kernel_through_its_public_interface():
    allowed = {"guppi.kernel", "guppi.kernel.contract", "guppi.kernel.interpret", "guppi.expectations", "guppi.expectations.evidence",
               "guppi.domains.electrical", "guppi.sources.compressor_monitor"}
    for path in (SRC / "corroboration").glob("*.py"):
        guppi = {m for m in _imports(path) if m.startswith("guppi.")}
        assert guppi <= allowed, (path.name, guppi - allowed)
        tree = ast.parse(path.read_text())
        private = [n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute) and n.attr.startswith("_")
                   and not n.attr.startswith("__") and not (isinstance(n.value, ast.Name) and n.value.id == "self")]
        assert private == [], (path.name, private)


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_the_kernel_gate_and_domains_are_unchanged_since_main():
    r = subprocess.run(["git", "cat-file", "-e", MAIN], cwd=ROOT, capture_output=True)
    if r.returncode != 0:
        pytest.skip("main's merge commit is not in this checkout")
    diff = subprocess.run(["git", "diff", "--stat", MAIN, "--", "src/guppi/kernel", "src/guppi/eligibility", "src/guppi/domains"],
                          cwd=ROOT, capture_output=True, text=True).stdout
    assert diff == ""
    changed = subprocess.run(["git", "diff", "--name-only", MAIN, "--", "src/guppi/expectations"], cwd=ROOT,
                             capture_output=True, text=True).stdout.split()
    assert changed in ([], ["src/guppi/expectations/contract.py"])


@pytest.fixture(scope="module")
def worlds():
    """The same delivered CW-3 traffic, with and without the meter's readings."""
    with_meter, without = W.scenario(), W.scenario(deliver_meter=False)
    for s in (with_meter, without):
        W.extend(s, 30)
    return with_meter, without


def test_eligibility_is_identical_with_and_without_the_meters(worlds):
    with_meter, without = worlds
    now = with_meter.delivered_to + timedelta(minutes=1)
    a = {(e.resource_id, e.property): (e.eligible, tuple(sorted(d.value for d in e.codes))) for e in gate_all(with_meter.kernel, now=now, plan=G.PLAN)}
    b = {(e.resource_id, e.property): (e.eligible, tuple(sorted(d.value for d in e.codes))) for e in gate_all(without.kernel, now=now, plan=G.PLAN)}
    meter_targets = {k for k in a if k[1] == "meter_power_w"}
    assert {k: v for k, v in a.items() if k not in meter_targets} == {k: v for k, v in b.items() if k not in meter_targets}
    assert meter_targets and not any(a[k][0] for k in meter_targets)


def test_a_cross_assessment_handed_to_the_gate_can_only_deny(worlds):
    s = worlds[0]
    instant = s.inst.sample_instants(W.END + timedelta(minutes=10), W.END + timedelta(minutes=14))[0]
    _, a = W.ask(s, instant)
    assert a.corroborates
    now = s.delivered_to + timedelta(minutes=1)
    for e in gate_all(s.kernel, now=now, plan=G.PLAN):
        projection = s.kernel.project(e.resource_id, e.property, now=now)
        evidence = {r.obs_id: r for r in observations(s.kernel, e.resource_id, e.property, now=now, upto_seq=s.kernel.last_seq)}
        if not projection.supporting:
            continue
        plain = decide(projection, evidence, [], G.PLAN)
        mixed = decide(projection, evidence, [a], G.PLAN)
        assert not mixed.eligible or plain.eligible
        if e.resource_id == s.resource and e.property in ("power_pct_of_nameplate", "line_voltage_v"):
            assert Denial.ASSESSMENT_INVALID in mixed.codes


def test_expectation_standing_corroborates_the_subject_only(worlds):
    s = worlds[0]
    from guppi.domains.electrical import REAL_POWER_PCT_OF_NAMEPLATE
    from guppi.expectations import ContextValue, evaluate
    from fractions import Fraction
    assessed = evaluate(s.kernel, REAL_POWER_PCT_OF_NAMEPLATE, resource_id=s.resource, now=s.delivered_to + timedelta(hours=1),
                        context={"nameplate_w": ContextValue(Fraction(2500), "W", "test")})
    one = next(x for x in assessed if x.outcome.value == "consistent")
    pretend = replace(one, corroborates=True)                       # unreachable in that slice; a probe of the rule itself
    voltage = next(r for r in one.inputs if r.property == "line_voltage_v")
    assert standing(observation_key(one.subject), [pretend]) is Standing.CORROBORATED
    assert standing(observation_key(voltage), [pretend]) is Standing.UNCORROBORATED
    assert standing(observation_key(one.subject), [one]) is Standing.UNCORROBORATED
    assert B.SUBJECT_SOURCE == "cw3-collector"
