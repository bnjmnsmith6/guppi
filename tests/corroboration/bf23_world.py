"""Scenario worlds for B-F2-3's own (non-withheld) tests: the standard world's recipe, with one thing changed at a time.

``scenario(...)`` builds one compressor and one meter from the declared models (``bf23_sim``), runs the five separation and
common-response cases on that installation's own topology, registers the plan and declaration, and delivers traffic up to
``end``.  ``extend`` delivers more, optionally altered (an echo, a delay, a dropped reading, ...).  ``ask`` evaluates one
sample.  Nothing here is used by the blind withheld cases; they come from their own generator.
"""
from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from fractions import Fraction
from typing import Callable

import bf23_support as B
from bf23_sim import GENUINE_TOPOLOGY, Installation, Perturbation, Segment, iso, merge
from guppi.corroboration import EvaluationContext, SubjectRef, standing_at
from guppi.corroboration import parameters as P

UTC = B.UTC
T0 = B.T_CASES
PERIOD, GAP = B.PERIOD, B.GAP
CASE_SPAN = 4 * (3 * PERIOD + GAP) + 2 * PERIOD + timedelta(seconds=60)     # the five cases, as in the standard world
END = T0 + CASE_SPAN + timedelta(minutes=30)


def element_of(topology: dict, instrument: str, element: str) -> str:
    """The physical element a case perturbs when it perturbs ``instrument``'s ``element``: whatever that instrument is
    actually wired to (a shared CT is perturbed for both)."""
    key = ("cw3" if instrument == "subject" else "rm") + (".I" if element == "current_sensor" else ".V")
    return topology[key]


@dataclass
class Scenario:
    world: B.World
    inst: Installation
    resource: str
    meter_source: str
    plan: dict
    plan_digest: str
    cases: list[dict]
    declaration: dict
    subject_property: str
    meter_inst: Installation | None = None                 # the installation the meter actually measures (default: inst)
    sq: int = 0
    meter_seq: int = 0
    delivered_to: datetime = END
    subject_from: datetime = END            # true time just after the last sample sent
    meter_from: datetime = END              # true time just after the last meter window end sent
    notes: dict = field(default_factory=dict)

    @property
    def kernel(self):
        return self.world.kernel

    def context(self) -> EvaluationContext:
        c = self.world.context
        return EvaluationContext(plans=dict(c.plans), declarations=dict(c.declarations), cases=dict(c.cases), adapters=B.adapters())

    def sample_instants(self, start: datetime, end: datetime) -> list[datetime]:
        return self.inst.sample_instants(start, end)


def scenario(*, resource: str = B.R1, level: float = 1850.0, step: float = 2450.0, nameplate_device: int = 2500,
             nameplate_plan: int | str = 2500, topology: dict | None = None, gains: dict | None = None, seed: int = 9001,
             meter_inst: Callable[[Installation], Installation] | None = None, sample_second: int = 30,
             o_s: int = 2, o_m: int = -1, meter_source: str | None = None, cases: bool = True, declare: bool = True,
             lineage: list | None = None, same_actor: bool = False, end: datetime = END,
             meter_template: str = "rm1", meter_devices: list[str] | None = None, schedule: list | None = None,
             deliver_meter: bool = True, db_path: str = ":memory:", perturb: tuple = (True, True, True, True),
             extra_perturbations: list | None = None, meter_cases: list | None = None) -> Scenario:
    device = B.D1 if resource == B.R1 else B.D2
    meter = B.STANDARD_METER[resource]
    meter_source = meter_source or B.STANDARD_METER_SOURCE[resource]
    fv, meaning = (20000, "pct") if resource == B.R1 else (10402, "w25")
    topology = dict(topology or GENUINE_TOPOLOGY)
    step_at = T0 + 4 * (3 * PERIOD + GAP) + PERIOD
    schedule = schedule or [Segment(B.T_TRAFFIC - timedelta(hours=1), step_at, "running", level),
                            Segment(step_at, step_at + timedelta(minutes=15), "running", step),
                            Segment(step_at + timedelta(minutes=15), end + timedelta(days=60), "running", level)]
    perturbations = []
    for i, (element, instrument, _) in enumerate(B.CASE_PLAN):
        start = T0 + i * (3 * PERIOD + GAP)
        if perturb[i]:
            perturbations.append(Perturbation(element_of(topology, instrument, element), start + PERIOD, start + 2 * PERIOD,
                                              P.PERTURBATION[element]))
    perturbations += list(extra_perturbations or [])
    inst = Installation(device, meter, seed, fv=fv, nameplate_w=nameplate_device, pwr_meaning=meaning,
                        gains=gains or {"cw3.ct": 1.008, "cw3.vt": 0.998, "rm.ct": 1.001, "rm.vt": 0.999},
                        topology=topology, schedule=schedule, perturbations=perturbations, boot_at=B.T_TRAFFIC,
                        sample_second=sample_second, o_s=o_s, o_m=o_m)
    measured = meter_inst(inst) if meter_inst else inst
    world = B.empty_world(db_path)
    k, clock = world.kernel, world.clock
    clock.set(B.T_APPROVE)
    k.register_source(meter_source, f"meter {meter} on {resource}", actor=B.OPERATOR)
    template = "cw3_v2" if resource == B.R1 else "cw3_v1"
    version = "2" if resource == B.R1 else "1"
    B.approve(world, B.SUBJECT_SOURCE, template, [device], actor=B.CW3_ACTOR, cases=B.cw3_bench_cases(device, version),
              rationale="bench B-1")
    B.approve(world, meter_source, meter_template, meter_devices or [meter], actor=B.CW3_ACTOR if same_actor else B.METER_ACTOR,
              cases=meter_cases or B.meter_bench_cases(meter), rationale="bench M-1")
    clock.set(B.T_APPROVE + timedelta(minutes=5))
    the_plan = B.plan(resource, [meter_source], nameplate_w=nameplate_plan)
    digest = world.context.register_plan(the_plan, k.last_seq)
    subject = [{"role": "subject", "received_at": B.T_TRAFFIC + timedelta(seconds=3), "payload": inst.hello(B.T_TRAFFIC),
                "instants": [], "sq": 0}] + inst.cw3_traffic(B.T_TRAFFIC, end)
    reference = measured.meter_traffic(B.T_TRAFFIC, end)
    for p in merge(subject, reference if deliver_meter else []):
        B.ingest(world, B.SUBJECT_SOURCE if p["role"] == "subject" else meter_source, p["received_at"], p["payload"])
    case_files = []
    if cases:
        ident = {"subject": {"source_id": B.SUBJECT_SOURCE, "device": device, "schema_version": version, "revision": 1},
                 "reference": {"source_id": meter_source, "device": meter, "schema_version": "1", "revision": 1}}
        for c in B.standard_cases(resource, inst, [p for p in subject[1:]] + reference):
            c = dict(c, subject=ident["subject"], reference=ident["reference"])
            case_files.append(c)
    shas = [world.context.add_case(c) for c in case_files]
    decl = B.declaration(resource, meter_source, shas, lineage=lineage)
    if declare:
        world.context.register_declaration(decl, k.last_seq)
    clock.set(end)
    last_sample = subject[-1]["instants"][-1] - timedelta(seconds=inst.o_s)
    last_end = reference[-1]["end"] - timedelta(seconds=measured.o_m)
    return Scenario(world, inst, resource, meter_source, the_plan, digest, case_files, decl,
                    "power_pct_of_nameplate" if resource == B.R1 else "power_w", measured,
                    sq=subject[-1]["sq"], meter_seq=reference[-1]["seq"], delivered_to=end,
                    subject_from=last_sample + timedelta(seconds=1), meter_from=last_end + timedelta(seconds=1))


def extend(s: Scenario, minutes: int, *, subject: Callable[[dict], dict | None] | None = None,
           reference: Callable[[dict], list[dict] | dict | None] | None = None, extra: list[dict] | None = None) -> None:
    """Deliver ``minutes`` more of the installation's traffic.  ``subject``/``reference`` may rewrite or drop each payload
    entry ({received_at, payload, ...}); ``reference`` may also return several entries."""
    end = s.delivered_to + timedelta(minutes=minutes)
    subj = s.inst.cw3_traffic(s.subject_from, end, grid_start=B.T_TRAFFIC)
    ref = s.meter_inst.meter_traffic(s.meter_from, end, first_seq=s.meter_seq + 1)
    out = []
    for p in subj:
        q = subject(dict(p)) if subject else p
        if q is not None:
            out.append(dict(q, role="subject"))
    for p in ref:
        q = reference(dict(p)) if reference else p
        for r in (q if isinstance(q, list) else [q] if q is not None else []):
            out.append(dict(r, role="reference"))
    out += [dict(e) for e in (extra or [])]                  # {role, received_at, payload}: injected as is
    for p in sorted(out, key=lambda p: (p["received_at"], p["role"] != "subject")):
        B.ingest(s.world, B.SUBJECT_SOURCE if p["role"] == "subject" else s.meter_source, p["received_at"], p["payload"])
    if subj:
        s.sq = max(s.sq, max(p["sq"] for p in subj))
        s.subject_from = subj[-1]["instants"][-1] - timedelta(seconds=s.inst.o_s) + timedelta(seconds=1)
    if ref:
        s.meter_seq = max(s.meter_seq, max(p["seq"] for p in ref))
        s.meter_from = ref[-1]["end"] - timedelta(seconds=s.meter_inst.o_m) + timedelta(seconds=1)
    s.delivered_to = end
    s.world.clock.set(end)


def ask(s: Scenario, instant: datetime, *, upto_seq: int | None = None, now: datetime | None = None, plan: str | None = None,
        reference_source: str | None = None, prop: str | None = None):
    """standing_at for one subject sample; returns (StandingResult, the pair's CrossAssessment or None)."""
    upto = s.kernel.last_seq if upto_seq is None else upto_seq
    result = standing_at(s.kernel, s.resource, SubjectRef(B.SUBJECT_SOURCE, prop or s.subject_property, instant),
                         now=now or s.delivered_to + timedelta(hours=1), upto_seq=upto, plan=plan or s.plan_digest,
                         context=s.context(), reference_source=reference_source)
    pair = [a for a in result.cross_assessments if a.reference_source == (reference_source or s.meter_source)]
    return result, (pair[0] if pair else None)


def meter_json(payload: bytes) -> dict:
    return json.loads(payload)


def meter_bytes(body: dict) -> bytes:
    return json.dumps(body, separators=(",", ":")).encode("ascii")


def with_meter(p: dict, **changes) -> dict:
    """A meter payload entry with some JSON fields changed."""
    body = meter_json(p["payload"])
    body.update(changes)
    return dict(p, payload=meter_bytes(body))


def instants_after(s: Scenario, start: datetime, n: int) -> list[datetime]:
    return s.inst.sample_instants(start, start + timedelta(seconds=P.SUBJECT_PERIOD_S * (n + 1)))[:n]


def b64(payload: bytes) -> str:
    return base64.b64encode(payload).decode("ascii")


def next_minute(at: datetime) -> datetime:
    return at.replace(second=0, microsecond=0) + timedelta(minutes=1)


def rewrite_frame(payload: bytes, *, header: Callable[[dict], dict] | None = None,
                  sample: Callable[[int, dict], dict] | None = None) -> bytes:
    """A CW-3 frame with its header items or samples changed, re-encoded with a correct CRC."""
    from guppi.sources.compressor_monitor import parse_frame
    frame = parse_frame(payload)
    items = dict(frame.header)
    if header:
        items = header(items)
    samples = [(age, list((sample(age, dict(v)) if sample else v).items())) for age, v in frame.samples]
    return B.encode_frame(frame.ftype, list(items.items()), samples)


def frames(s: Scenario, start: datetime, end: datetime) -> list[dict]:
    """The installation's own frames for samples in [start, end) (true time), as ``extend`` would deliver them."""
    return s.inst.cw3_traffic(start, end, grid_start=B.T_TRAFFIC)


def count_at(s: Scenario, device_instant: datetime) -> int:
    return s.inst.cw3_sample(device_instant)["PWR"]


__all__ = ["Scenario", "scenario", "extend", "ask", "with_meter", "meter_json", "meter_bytes", "instants_after", "END", "T0",
           "replace", "Fraction", "iso", "datetime"]
