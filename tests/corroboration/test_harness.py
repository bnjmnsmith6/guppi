"""B-F2-3's fixed harness (tests/bf23_support.py): the standard world it builds is the one described to the withheld-case
author, and a step list replays as the format says (specification section 13).  Nothing here evaluates B-F2-3."""
from __future__ import annotations

import base64
import json
from datetime import timedelta

import pytest

import bf23_support as B
from guppi.kernel.contract import Quality


def test_the_standard_world_is_the_one_described_to_the_author():
    assert B.describe_standard_world() == json.loads(B.STANDARD_WORLD_JSON.read_text())


def test_the_standard_world_quarantines_nothing_and_serves_both_instruments():
    world = B.build_standard_world()
    assert world.kernel.quarantine_inspect() == []
    for resource, power in ((B.R1, "power_pct_of_nameplate"), (B.R2, "power_w")):
        for prop in (power, "meter_power_w", "state"):
            assert world.kernel.project(resource, prop, now=B.STANDARD_END).status.value == "known"
    assert len(world.context.cases) == 10 and len(world.context.declarations) == 2 and len(world.context.plans) == 2
    assert all(seq < min(e["seq"] for e in world.kernel.events("raw")) for _, seq in world.context.plans.values())


def _continuation(minutes: int = 30) -> list[dict]:
    inst = B.standard_installations()[B.R1]
    end = B.STANDARD_END + timedelta(minutes=minutes)
    subject = inst.cw3_traffic(B.STANDARD_END, end, grid_start=B.T_TRAFFIC)
    reference = inst.meter_traffic(B.STANDARD_END, end, first_seq=211)
    steps = []
    for p in sorted(subject + reference, key=lambda p: p["received_at"]):
        steps.append({"op": "ingest", "source_id": B.SUBJECT_SOURCE if p["role"] == "subject" else "rm1-7c41d9",
                      "received_at": B.iso(p["received_at"]), "payload_b64": base64.b64encode(p["payload"]).decode("ascii")})
    return steps


def test_a_genuine_continuation_replays_in_order():
    steps = _continuation()
    case = {"format": "guppi.bf23.withheld_case/1", "id": "EXAMPLE", "category": "genuine", "summary": "", "base": "standard",
            "steps": steps, "case_files": [], "declarations": [], "plans": [], "queries": []}
    world = B.replay(case)
    assert world.notes["refused"] == {} and len(world.seqs) == len(steps)
    assert world.seqs == sorted(world.seqs) and len(set(world.seqs)) == len(steps)
    row = world.kernel._conn.execute("SELECT quality FROM observation WHERE property = 'power_pct_of_nameplate' "
                                     "ORDER BY observed_at_us DESC LIMIT 1").fetchone()
    assert row[0] == Quality.VALID.value
    with pytest.raises(ValueError):
        B.replay(dict(case, format="something else"))


def test_a_refused_approval_is_recorded_and_the_replay_goes_on():
    bad = B.meter_bench_cases("RM-00419")
    case_entry = {"payload_b64": base64.b64encode(bad[0].payload).decode("ascii"), "received_at": B.iso(bad[0].received_at),
                  "provenance": "wrong on purpose", "expect": [{"device": "RM-00419", "property": "meter_power_w", "value": "1",
                                                                 "at": B.iso(bad[0].expect[0].observed_at)}]}
    case = {"format": "guppi.bf23.withheld_case/1", "id": "EXAMPLE-2", "category": "x", "summary": "", "base": "empty",
            "steps": [{"op": "register_source", "source_id": "rm1-spare", "description": "spare"},
                      {"op": "approve", "source_id": "rm1-spare", "template": "rm1", "devices": ["RM-00419"], "revision": 1,
                       "actor": "metrology-lab", "rationale": "r", "cases": [case_entry]},
                      {"op": "register_plan", "plan": 0}],
            "case_files": [], "declarations": [], "plans": [B.plan(B.R1, ["rm1-spare"])], "queries": []}
    world = B.replay(case)
    assert list(world.notes["refused"]) == [1] and "ConformanceFailure" in world.notes["refused"][1]
    assert len(world.context.plans) == 1 and len(world.seqs) == 3


@pytest.mark.parametrize("template", sorted(B.TEMPLATES))
def test_every_template_can_be_proposed(template):
    world = B.empty_world()
    source = f"src-{template}"
    world.kernel.register_source(source, template, actor="operator")
    devices = ["RM-00419"] if B.TEMPLATES[template].kind == "meter" else [B.D1]
    if template == "cw3_v1":
        devices = [B.D2]
    world.kernel.propose_mapping(B.template_mapping(template, source, devices), actor="operator")
