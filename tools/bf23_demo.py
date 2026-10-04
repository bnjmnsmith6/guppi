#!/usr/bin/env python3
"""B-F2-3 synthetic demonstration: one row per scenario, through the public ``standing_at`` interface.

Every scenario is the declared synthetic world (specification sections 2 and 3) with one thing changed, built by the same
helpers the tests use (tests/corroboration/bf23_world.py).  For each, one subject sample about 10 minutes after the change
is assessed against the meter under the registered plan, and the table shows what B-F2-3 concluded:

    outcome       CONSISTENT, CONTRADICTED or UNEVALUABLE (the assessment of the pair)
    corroborates  whether the subject sample is CORROBORATED by it
    level         the independence level (None: evaluation stopped at step 1)
    standing      the subject sample's Standing at that horizon
    codes         the section 11 codes

Nothing here is a physical claim: simulated independence is never proof of physical independence.

    python3 tools/bf23_demo.py              # the table
    python3 tools/bf23_demo.py --json out   # also the rows as JSON
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests"), str(ROOT / "tests" / "corroboration")]

import bf23_support as B                       # noqa: E402
import bf23_world as W                         # noqa: E402
from bf23_sim import Segment                   # noqa: E402

LATER = timedelta(minutes=10)
SHARED_CT = {"cw3.I": "cw3.ct", "cw3.V": "cw3.vt", "rm.I": "cw3.ct", "rm.V": "rm.vt"}
SHARED_VT = {"cw3.I": "cw3.ct", "cw3.V": "cw3.vt", "rm.I": "rm.ct", "rm.V": "cw3.vt"}


def _query(s):
    instant = s.inst.sample_instants(s.subject_from + LATER, s.subject_from + LATER + timedelta(minutes=3))[0]
    return instant, W.next_minute(instant)


def _run(minutes=30, extend=None, **kw):
    s = W.scenario(**kw)
    instant, t_r = _query(s)
    W.extend(s, minutes, **(extend(s, t_r) if extend else {}))
    return s, instant, {}


def _reference(change):
    return lambda s, t_r: {"reference": lambda p: change(p, t_r)}


def _echo(rule, nameplate=1000, scale=10):
    def build():
        s = W.scenario(nameplate_device=nameplate, nameplate_plan=nameplate)
        samples = s.inst.sample_instants(W.T0, s.subject_from + timedelta(minutes=45))
        begin = s.meter_from

        def echo(p):
            if p["end"] - timedelta(seconds=s.meter_inst.o_m) < begin:
                return p
            return W.with_meter(p, pw=scale * W.count_at(s, rule([t for t in samples if t < p["end"]])))
        W.extend(s, 40, reference=echo)
        instant = s.inst.sample_instants(s.delivered_to - timedelta(minutes=12), s.delivered_to - timedelta(minutes=8))[0]
        return s, instant, {}
    return build


def _late_start_echo():
    s = W.scenario()
    instant, t_r = _query(s)
    samples = s.inst.sample_instants(W.T0, s.subject_from + timedelta(minutes=40))
    begin = t_r - timedelta(minutes=2)
    W.extend(s, 30, reference=lambda p: W.with_meter(p, pw=25 * W.count_at(s, [t for t in samples if t < p["end"]][-1]))
             if p["end"] >= begin else p)
    return s, instant, {}


def _lineage_naming_partner():
    lineage = [{"source_id": B.SUBJECT_SOURCE, "schema_version": "2", "revision": 1, "names": ["rm1-7c41d9"], "lineage": "fitted"},
               {"source_id": "rm1-7c41d9", "schema_version": "1", "revision": 1, "names": [], "lineage": "bench"}]
    return _run(lineage=lineage)


def _approval_case_is_partner_raw():
    s = W.scenario()
    instant, _ = _query(s)
    bench = B.cw3_bench_cases(B.D1, "2")[0]
    W.extend(s, 30, extra=[{"role": "reference", "received_at": s.delivered_to + timedelta(minutes=1), "payload": bench.payload}])
    return s, instant, {}


def _case_payload_as_subject():
    s = W.scenario()
    W.extend(s, 10)
    instant = s.inst.sample_instants(W.T0 + timedelta(minutes=2), W.T0 + timedelta(minutes=5))[0]
    return s, instant, {}


def _other_feed():
    def other(inst):
        return replace(inst, seed=inst.seed + 1,
                       schedule=[Segment(B.T_TRAFFIC - timedelta(hours=1), W.END + timedelta(days=9), "running", 1850.0)])
    return _run(meter_inst=other)


def _idle():
    step_at = W.T0 + 4 * (3 * B.PERIOD + B.GAP) + B.PERIOD
    schedule = [Segment(B.T_TRAFFIC - timedelta(hours=1), step_at, "running", 1850.0),
                Segment(step_at, step_at + timedelta(minutes=15), "running", 2450.0),
                Segment(step_at + timedelta(minutes=15), W.END + timedelta(minutes=5), "running", 1850.0),
                Segment(W.END + timedelta(minutes=5), W.END + timedelta(days=60), "idle", 50.0)]
    return _run(schedule=schedule)


def _restart():
    s = W.scenario()
    instant, _ = _query(s)
    at = s.delivered_to + timedelta(minutes=2)
    W.extend(s, 30, extra=[{"role": "subject", "received_at": at, "payload": s.inst.hello(at, rr=1)}])
    return s, instant, {}


def _meter_revision():
    s = W.scenario()
    instant, _ = _query(s)
    s.kernel.revoke_mapping(s.world.mapping_ids[(s.meter_source, "1", 1)], actor="operator", rationale="recalibrated")
    B.approve(s.world, s.meter_source, "rm1", ["RM-00417"], actor=B.METER_ACTOR, cases=B.meter_bench_cases("RM-00417"),
              rationale="revision 2", revision=2)
    W.extend(s, 30)
    return s, instant, {}


def _later_horizon(early):
    def build():
        s = W.scenario(gains={"cw3.ct": 1.008, "cw3.vt": 0.998, "rm.ct": 0.90, "rm.vt": 0.999})
        instant, t_r = _query(s)
        W.extend(s, 30)
        if not early:
            return s, instant, {"now": s.delivered_to + timedelta(hours=1)}
        seq = max(e["seq"] for e in s.kernel.events("raw") if e["at"] <= t_r + timedelta(seconds=20))
        return s, instant, {"upto_seq": seq, "now": s.delivered_to + timedelta(hours=1)}
    return build


GENUINE = {"cw3.ct": 1.008, "cw3.vt": 0.998, "rm.ct": 1.001, "rm.vt": 0.999}

SCENARIOS = [
    ("Genuinely separate paths", "% binding, 25 W per count, NP 2500 W", lambda: _run()),
    ("Genuinely separate paths", "W binding, 25 W per count", lambda: _run(resource=B.R2, level=1600.0, step=2200.0)),
    ("Genuinely separate paths", "% binding, 10 W per count, NP 1000 W", lambda: _run(nameplate_device=1000, nameplate_plan=1000)),
    ("Echo of PWR", "exact echo, aligned, 10 W per count", _echo(lambda before: before[-1])),
    ("Echo of PWR", "exact echo, lagged 5 samples, 10 W per count", _echo(lambda before: before[-6])),
    ("Echo of PWR", "echo with copied off-grid timestamps",
     lambda: _run(extend=_reference(lambda p, t_r: W.with_meter(p, end=W.iso(p["end"] - timedelta(seconds=30)))))),
    ("Echo of PWR", "echo started 2 min before the sample (declared mode)", _late_start_echo),
    ("Shared sensor", "shared current transformer", lambda: _run(topology=SHARED_CT)),
    ("Shared sensor", "shared voltage sense", lambda: _run(topology=SHARED_VT)),
    ("Shared adapter code", "RM-1 parser importing CW-3 helpers", lambda: _run(meter_template="rm1_cw3_helpers")),
    ("Circular calibration", "subject lineage names the meter", _lineage_naming_partner),
    ("Circular calibration", "a CW-3 approval case equals a meter raw", _approval_case_is_partner_raw),
    ("Calibration sample reused", "a case payload assessed as the subject", _case_payload_as_subject),
    ("Common mode", "meter on another feed (wrong feed)", _other_feed),
    ("Common mode", "both CTs read 4 % high alike (declared mode shared_environment)",
     lambda: _run(gains={"cw3.ct": 1.04, "cw3.vt": 0.998, "rm.ct": 1.04, "rm.vt": 0.999})),
    ("Too imprecise to discriminate", "idle compressor (50 W)", _idle),
    ("Too imprecise to discriminate", "plan NP 2400 W against 2500 W (within s_min)",
     lambda: _run(nameplate_device=2500, nameplate_plan=2400)),
    ("Wrong meaning", "plan NP 2000 W against 2500 W (k = 1.25)", lambda: _run(nameplate_device=2500, nameplate_plan=2000)),
    ("Genuine disagreement", "meter CT gain 0.90: which instrument is wrong is not identifiable",
     lambda: _run(gains=dict(GENUINE, **{"rm.ct": 0.90}))),
    ("Reference unusable", "missing", lambda: _run(extend=_reference(lambda p, t_r: None if p["end"] == t_r else p))),
    ("Reference unusable", "stale (received 40 s late)",
     lambda: _run(extend=_reference(lambda p, t_r: dict(p, received_at=p["received_at"] + timedelta(seconds=40)) if p["end"] == t_r else p))),
    ("Reference unusable", "frozen for 4 windows",
     lambda: _run(extend=_reference(lambda p, t_r: W.with_meter(p, pw=1849) if t_r - timedelta(minutes=3) <= p["end"] <= t_r else p))),
    ("Reference unusable", "invalid (25 kW)", lambda: _run(extend=_reference(lambda p, t_r: W.with_meter(p, pw=25000) if p["end"] == t_r else p))),
    ("Reference unusable", "ambiguous (two readings for one window)",
     lambda: _run(extend=_reference(lambda p, t_r: [p, W.with_meter(dict(p, received_at=p["received_at"] + timedelta(seconds=1)),
                                                                      pw=W.meter_json(p["payload"])["pw"] + 7)] if p["end"] == t_r else p))),
    ("Reference unusable", "temporally incompatible (sample second 3)", lambda: _run(sample_second=3)),
    ("Independence evidence", "no declaration (missing)", lambda: _run(declare=False)),
    ("Independence evidence", "CW-3 restart after the cases (expired)", _restart),
    ("Independence evidence", "new meter mapping revision (invalidated)", _meter_revision),
    ("Later knowledge horizon", "at the earlier horizon", _later_horizon(True)),
    ("Later knowledge horizon", "the same sample, at the later horizon", _later_horizon(False)),
]


def run() -> list[dict]:
    rows = []
    for group, name, build in SCENARIOS:
        s, instant, kw = build()
        result, a = W.ask(s, instant, **kw)
        rows.append({"group": group, "scenario": name, "outcome": a.outcome.value, "corroborates": a.corroborates,
                     "level": a.level, "standing": result.standing.value if result.standing else None, "codes": list(a.codes),
                     "accepted_common_modes_listed": len(a.accepted_common_modes), "assessment_id": a.assessment_id})
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    rows = run()
    width = max(len(r["scenario"]) for r in rows)
    group = None
    for r in rows:
        if r["group"] != group:
            group = r["group"]
            print(f"\n{group}")
        mark = "CORROBORATED" if r["corroborates"] else ""
        print(f"  {r['scenario']:<{width}}  {r['outcome']:<12} {mark:<12} {str(r['level']):<19} {r['standing']:<15} "
              f"{', '.join(r['codes'])}")
    if args.json:
        args.json.write_text(json.dumps(rows, indent=1) + "\n")


if __name__ == "__main__":
    main()
