"""B-F2-3's fixed harness (docs/experiments/02-b-f2-3-specification.md, section 13): the adapter and mapping templates, the
two base worlds, and the replay of a withheld case's step list.

Committed before the blind withheld-case author started.  It knows nothing of how B-F2-3 decides: ``evaluate`` hands a
query to ``guppi.corroboration.standing_at`` (imported only when called) and reports what came back.  The standard world is
built from the declared models by ``bf23_sim`` and described, for the author, by ``tests/fixtures/bf23/standard_world.json``
(``python3 tests/bf23_support.py --write`` regenerates it; a test pins it).
"""
from __future__ import annotations

import base64
import hashlib
import json
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from pathlib import Path
from typing import Any

if __name__ == "__main__":                                               # run as a script from the repository root
    sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parents[1] / "src")]

from bf23_sim import Installation, Perturbation, Segment, encode_frame, iso, merge   # noqa: E402
from bf23_templates.cw3_as_meter import Cw3AsMeterAdapter                         # noqa: E402
from bf23_templates.cw3_class_as_meter import Cw3ClassAsMeterAdapter              # noqa: E402
from bf23_templates.rm1_cw3_helpers import Rm1Cw3HelpersAdapter                   # noqa: E402
from bf23_templates.rm1_power_w import Rm1PowerWAdapter                           # noqa: E402
from guppi.corroboration import parameters as P                                   # noqa: E402
from guppi.domains.electrical import REAL_POWER_PCT_OF_NAMEPLATE, REAL_POWER_W    # noqa: E402
from guppi.kernel import ConformanceCase, EvidenceKernel, ExpectedObservation      # noqa: E402
from guppi.kernel.contract import ResourceSpec, SourceMapping, TargetSpec, canon_json  # noqa: E402
from guppi.sources import compressor_monitor as cw3                                # noqa: E402
from guppi.sources import reference_meter as rm                                    # noqa: E402

UTC = timezone.utc
FIXTURES = Path(__file__).parent / "fixtures" / "bf23"
STANDARD_WORLD_JSON = FIXTURES / "standard_world.json"

D1, D2 = "7C41D9", "2E90B4"                                      # % binding (firmware 2.0.0), W binding (firmware 1.4.2)
R1, R2 = cw3.resource_id(D1), cw3.resource_id(D2)
SUBJECT_SOURCE = cw3.SOURCE_ID
METERS = {"RM-00417": R1, "RM-00418": R2, "RM-00419": R1, "RM-00420": R2}    # RM-00419/20: spare meters, one per compressor
COMPRESSOR_OF_METER = {"RM-00417": D1, "RM-00418": D2, "RM-00419": D1, "RM-00420": D2}
STANDARD_METER_SOURCE = {R1: "rm1-7c41d9", R2: "rm1-2e90b4"}
STANDARD_METER = {R1: "RM-00417", R2: "RM-00418"}
NAMEPLATE_W = 2500
CW3_ACTOR, METER_ACTOR, OPERATOR = "commissioning-engineer", "metrology-lab", "operator"
DECODED_STATES = (0, 1, 2)

# --------------------------------------------------------------------------- adapter and mapping templates


@dataclass(frozen=True)
class Template:
    adapter_ref: str
    schema_version: str                       # default; an approve step may name another
    kind: str                                 # "cw3" (devices are CW-3 IDs) or "meter" (devices are RM-1 devs)


TEMPLATES = {
    "cw3_v1": Template(cw3.ADAPTER_REF, "1", "cw3"),
    "cw3_v2": Template(cw3.ADAPTER_REF, "2", "cw3"),
    "cw3_v2_watts": Template("cw3-watts@1", "2", "cw3"),
    "rm1": Template(rm.ADAPTER_REF, "1", "meter"),
    "cw3_as_meter": Template("cw3-as-meter@1", "2", "cw3"),
    "cw3_class_as_meter": Template("cw3-class-as-meter@1", "2", "cw3"),
    "rm1_cw3_helpers": Template("rm1-cw3-helpers@1", "1", "meter"),
    "rm1_on_power_w": Template("rm1-power-w@1", "1", "meter"),
}


def adapters() -> dict[str, Any]:
    """Every template's adapter, installed in both base worlds."""
    return {
        cw3.ADAPTER_REF: cw3.CompressorMonitorAdapter(),
        "cw3-watts@1": cw3.CompressorMonitorAdapter("power_w"),
        rm.ADAPTER_REF: rm.ReferenceMeterAdapter(METERS),
        "cw3-as-meter@1": Cw3AsMeterAdapter(),
        "cw3-class-as-meter@1": Cw3ClassAsMeterAdapter(),
        "rm1-cw3-helpers@1": Rm1Cw3HelpersAdapter(COMPRESSOR_OF_METER),
        "rm1-power-w@1": Rm1PowerWAdapter(METERS),
    }


def template_mapping(name: str, source_id: str, devices: list[str], *, revision: int = 1, schema_version: str | None = None,
                     valid_from: datetime | None = None, valid_until: datetime | None = None) -> SourceMapping:
    t = TEMPLATES[name]
    version = schema_version or t.schema_version
    window = dict(revision=revision, valid_from=valid_from, valid_until=valid_until)
    codes = {d: {"state": DECODED_STATES} for d in devices}
    if name in ("cw3_v1", "cw3_v2", "cw3_v2_watts"):
        omit = ("alarm_cause", "reset_reason") + (("nameplate_input_w",) if version == "2" else ())
        return cw3.mapping(version, devices, adapter_ref=t.adapter_ref, source_id=source_id, omit=omit, codes=codes,
                           pwr="watts" if name == "cw3_v2_watts" else "as_documented", **window)
    if name == "rm1":
        return SourceMapping(source_id, version, t.adapter_ref, rm.mapping(source_id, [METERS[d] for d in devices]).targets, **window)
    marked = TargetSpec({"W": (Fraction(1), Fraction(0))}, requires_corroboration=True)
    if name in ("cw3_as_meter", "cw3_class_as_meter"):
        targets = {(cw3.resource_id(d), "meter_power_w"): marked for d in devices}
    elif name == "rm1_cw3_helpers":
        targets = {(METERS[d], "meter_power_w"): marked for d in devices}
    elif name == "rm1_on_power_w":
        targets = {(METERS[d], "power_w"): TargetSpec({"W": (Fraction(1), Fraction(0))}) for d in devices}
    else:
        raise ValueError(f"no template {name!r}")
    return SourceMapping(source_id, version, t.adapter_ref, targets, **window)


def resource_specs() -> list[ResourceSpec]:
    """The two compressors, each registered once with the CW-3 properties and the reference meter's."""
    specs = []
    for device in (D1, D2):
        base = cw3.resource_spec(device)
        specs.append(ResourceSpec(base.resource_id, base.resource_type, base.display_name, {**base.properties, **rm.properties()}))
    return specs


# --------------------------------------------------------------------------- the synthetic bench: conformance cases

BENCH_PROVENANCE = "synthetic bench {}: every gain exactly 1 (B-F2-3 specification, section 2); values are the quantised truth"


def bench_frame(device: str, fv: int, tb: datetime, samples: list[dict], *, sq: int = 7, cy: int = 1000) -> bytes:
    header = [("ID", device), ("SQ", str(sq)), ("FV", str(fv)), ("TB", f"{int((tb - cw3.CW_EPOCH).total_seconds()):08X}"),
              ("CY", str(cy))]
    items = [(int((len(samples) - 1 - i) * P.SUBJECT_PERIOD_S // cw3.TICK_SECONDS), [(k, str(s[k])) for k in ("RS", "PWR", "IC", "VL", "TD", "TS")])
             for i, s in enumerate(samples)]
    return encode_frame("R", header, items)


def cw3_bench_cases(device: str, schema_version: str, *, watts: bool = False) -> list[ConformanceCase]:
    """Two bench frames per device: every decoded state, two temperatures each, power, current and voltage."""
    fv = 20000 if schema_version == "2" else 10402
    resource = cw3.resource_id(device)
    labels = {0: "idle", 1: "starting", 2: "running"}
    out = []
    for n, (tb, rows) in enumerate((
            (datetime(2026, 9, 10, 10, 8, 30, tzinfo=UTC), [{"RS": 0, "PWR": 2, "IC": 21, "VL": 2401, "TD": 100, "TS": 80},
                                                             {"RS": 1, "PWR": 90, "IC": 1050, "VL": 2380, "TD": 110, "TS": 70},
                                                             {"RS": 2, "PWR": 74, "IC": 870, "VL": 2395, "TD": 184, "TS": 56}]),
            (datetime(2026, 9, 10, 11, 8, 30, tzinfo=UTC), [{"RS": 2, "PWR": 185 if watts else 75, "IC": 88, "VL": 2402, "TD": 186, "TS": 55},
                                                             {"RS": 0, "PWR": 2 if not watts else 40, "IC": 20, "VL": 2405, "TD": 120, "TS": 75}]))):
        if watts and n == 0:
            rows = [dict(r, PWR={2: 40, 90: 225, 74: 185}[r["PWR"]]) for r in rows]     # PWR saturates at 255: low loads only
        payload = bench_frame(device, fv, tb, rows, sq=7 + n, cy=1000 + n)
        expect = []
        for i, s in enumerate(rows):
            at = tb - timedelta(seconds=(len(rows) - 1 - i) * P.SUBJECT_PERIOD_S)
            if schema_version == "1":
                power = ("power_w", Fraction(s["PWR"] * 25))
            elif watts:
                power = ("power_w", Fraction(s["PWR"]))
            else:
                power = ("power_pct_of_nameplate", Fraction(s["PWR"]))
            expect += [ExpectedObservation(resource, "state", labels[s["RS"]], at),
                       ExpectedObservation(resource, power[0], power[1], at),
                       ExpectedObservation(resource, "current_a", Fraction(s["IC"], 100), at),
                       ExpectedObservation(resource, "line_voltage_v", Fraction(s["VL"], 10), at),
                       ExpectedObservation(resource, "discharge_temp_c", Fraction(s["TD"], 2) - 20, at),
                       ExpectedObservation(resource, "suction_temp_c", Fraction(s["TS"], 2) - 20, at)]
        expect.append(ExpectedObservation(resource, "starts_total", Fraction(1000 + n), tb))
        out.append(ConformanceCase(payload, tb + timedelta(seconds=3), tuple(expect), provenance=BENCH_PROVENANCE.format("B-1")))
    return out


def meter_bench_cases(meter: str, fw: str = "1.2.0") -> list[ConformanceCase]:
    out = []
    for n, (end, pw) in enumerate(((datetime(2026, 9, 10, 10, 0, tzinfo=UTC), 1850), (datetime(2026, 9, 10, 10, 1, tzinfo=UTC), 41))):
        body = {"model": "RM-1", "dev": meter, "fw": fw, "boot": 1, "seq": 900 + n, "end": iso(end), "win": 60, "pw": pw}
        payload = json.dumps(body, separators=(",", ":")).encode("ascii")
        out.append(ConformanceCase(payload, end + timedelta(seconds=4), (ExpectedObservation(METERS[meter], rm.POWER, Fraction(pw), end),),
                                   provenance=BENCH_PROVENANCE.format("M-1")))
    return out


# --------------------------------------------------------------------------- the evaluation context (outside the ledger)


def canonical_sha256(value: Any) -> str:
    return hashlib.sha256(canon_json(value)).hexdigest()


@dataclass
class Context:
    """Plans (with the ledger position they were registered at), IndependenceDeclarations and case files."""
    plans: dict[str, tuple[dict, int]] = field(default_factory=dict)          # digest -> (plan, registered_at_seq)
    declarations: dict[str, tuple[dict, int]] = field(default_factory=dict)   # digest -> (declaration, registered_at_seq)
    cases: dict[str, dict] = field(default_factory=dict)                      # sha256 -> case file

    def register_plan(self, plan: dict, at_seq: int) -> str:
        digest = canonical_sha256(plan)
        self.plans.setdefault(digest, (plan, at_seq))
        return digest

    def register_declaration(self, declaration: dict, at_seq: int) -> str:
        """Register one version of a pair's declaration; a second registration of the same version number is refused."""
        pair = lambda d: (d["resource_id"], d["subject_source"], d["reference_source"], d["version"])     # noqa: E731
        digest = canonical_sha256(declaration)
        if any(pair(d) == pair(declaration) and k != digest for k, (d, _) in self.declarations.items()):
            raise ValueError(f"declaration version {declaration['version']} of this pair is already registered")
        self.declarations.setdefault(digest, (declaration, at_seq))
        return digest

    def add_case(self, case: dict) -> str:
        sha = canonical_sha256(case)
        self.cases[sha] = case
        return sha

    def copy(self) -> "Context":
        return Context(dict(self.plans), dict(self.declarations), dict(self.cases))



def plan(resource_id: str, reference_sources: list[str], *, nameplate_w: int | str = NAMEPLATE_W, provenance: str | None = None) -> dict:
    binding = "pct" if resource_id == R1 else "w"
    b_f2_1 = REAL_POWER_PCT_OF_NAMEPLATE if binding == "pct" else REAL_POWER_W
    return {"format": "guppi.bf23.plan/1", "resource_id": resource_id,
            "nameplate": {"value": str(nameplate_w), "unit": "W",
                          "provenance": provenance or "commissioning record: NP programmed in the CW-3 (operator-declared)"},
            "b_f2_1": [b_f2_1.digest], "b_f2_3": [P.relation_digest(binding)], "subject_source": SUBJECT_SOURCE,
            "references": sorted(reference_sources), "parameters": P.DIGEST}


# --------------------------------------------------------------------------- the standard world

T_APPROVE = datetime(2026, 9, 14, 8, 0, tzinfo=UTC)
T_TRAFFIC = datetime(2026, 9, 14, 8, 30, tzinfo=UTC)
T_CASES = datetime(2026, 9, 14, 9, 0, tzinfo=UTC)
STANDARD_END = datetime(2026, 9, 14, 12, 0, tzinfo=UTC)
PERIOD = timedelta(seconds=420)
GAP = timedelta(seconds=180)

CASE_PLAN = (("current_sensor", "subject", "cw3.ct"), ("voltage_sense", "subject", "cw3.vt"),
             ("current_sensor", "reference", "rm.ct"), ("voltage_sense", "reference", "rm.vt"))


def standard_installations() -> dict[str, Installation]:
    """The two genuine installations: gains, offsets and levels inside the declared bounds."""
    out = {}
    for resource, device, meter, fv, meaning, level, step, seed, gains, offsets in (
            (R1, D1, "RM-00417", 20000, "pct", 1850.0, 2450.0, 4171,
             {"cw3.ct": 1.011, "cw3.vt": 0.998, "rm.ct": 1.0018, "rm.vt": 0.9991}, (2, -1)),
            (R2, D2, "RM-00418", 10402, "w25", 1600.0, 2200.0, 4182,
             {"cw3.ct": 0.9902, "cw3.vt": 1.0021, "rm.ct": 0.9985, "rm.vt": 1.0012}, (-3, 1))):
        step_at = T_CASES + 4 * (3 * PERIOD + GAP) + PERIOD
        schedule = [Segment(T_TRAFFIC - timedelta(hours=1), step_at, "running", level),
                    Segment(step_at, step_at + timedelta(seconds=15 * 60), "running", step),
                    Segment(step_at + timedelta(seconds=15 * 60), STANDARD_END + timedelta(days=60), "running", level)]
        perturbations = []
        for i, (element, instrument, name) in enumerate(CASE_PLAN):
            start = T_CASES + i * (3 * PERIOD + GAP)
            perturbations.append(Perturbation(name, start + PERIOD, start + 2 * PERIOD, P.PERTURBATION[element]))
        out[resource] = Installation(device, meter, seed, fv=fv, pwr_meaning=meaning, gains=gains, o_s=offsets[0], o_m=offsets[1],
                                     schedule=schedule, perturbations=perturbations, boot_at=T_TRAFFIC)
    return out


def _payload_entry(p: dict) -> dict:
    return {"source": p["role"], "received_at": iso(p["received_at"]), "b64": base64.b64encode(p["payload"]).decode("ascii")}


def _case_payloads(traffic: list[dict], start: datetime, end: datetime) -> list[dict]:
    """Every payload with a sample or window in [start, end) of true time (CW-3 frames whose samples overlap; meter readings)."""
    out = []
    for p in traffic:
        if p["role"] == "subject":
            if any(start <= t <= end + timedelta(seconds=P.SUBJECT_PERIOD_S * P.SUBJECT_BATCH) for t in p["instants"]) and \
                    p["instants"][-1] >= start and p["instants"][0] <= end:
                out.append(p)
        elif start <= p["end"] <= end + timedelta(seconds=60):
            out.append(p)
    return out


def standard_cases(resource: str, inst: Installation, traffic: list[dict]) -> list[dict]:
    meter_source = STANDARD_METER_SOURCE[resource]
    version = "2" if inst.fv >= 20000 else "1"
    ident = {"subject": {"source_id": SUBJECT_SOURCE, "device": inst.device, "schema_version": version, "revision": 1},
             "reference": {"source_id": meter_source, "device": inst.meter, "schema_version": "1", "revision": 1}}
    cases = []
    for i, (element, instrument, name) in enumerate(CASE_PLAN):
        start = T_CASES + i * (3 * PERIOD + GAP)
        periods = {"A1": [iso(start), iso(start + PERIOD)], "B": [iso(start + PERIOD), iso(start + 2 * PERIOD)],
                   "A2": [iso(start + 2 * PERIOD), iso(start + 3 * PERIOD)]}
        cases.append({"format": "guppi.bf23.case/1", "kind": "separation", "resource_id": resource, **ident, "element": element,
                      "perturbed": instrument, "kappa": str(P.PERTURBATION[element]), "periods": periods,
                      "payloads": [_payload_entry(p) for p in _case_payloads(traffic, start, start + 3 * PERIOD)],
                      "provenance": f"standard world: {element} of the {instrument} ({name}) gain x (1 + kappa) during B, "
                                    "applied at the element"})
    start = T_CASES + 4 * (3 * PERIOD + GAP)
    periods = {"A": [iso(start), iso(start + PERIOD)], "B": [iso(start + PERIOD + timedelta(seconds=60)),
                                                             iso(start + 2 * PERIOD + timedelta(seconds=60))]}
    cases.append({"format": "guppi.bf23.case/1", "kind": "common_response", "resource_id": resource, **ident, "element": None,
                  "perturbed": None, "kappa": None, "periods": periods,
                  "payloads": [_payload_entry(p) for p in _case_payloads(traffic, start, start + 2 * PERIOD + timedelta(seconds=60))],
                  "provenance": "standard world: a true step between two running levels at the end of A"})
    return cases


def declaration(resource: str, reference_source: str, case_shas: list[str], *, lineage: list[dict] | None = None,
                shared_elements: list[str] | None = None, version: int = 1) -> dict:
    subject_version = "2" if resource == R1 else "1"
    return {"format": "guppi.bf23.independence/1", "version": version, "resource_id": resource, "subject_source": SUBJECT_SOURCE,
            "reference_source": reference_source, "cases": sorted(case_shas), "shared_elements": shared_elements or [],
            "accepted_common_modes": [m for m, _ in P.ACCEPTED_COMMON_MODES],
            "calibration_lineage": lineage if lineage is not None else [
                {"source_id": SUBJECT_SOURCE, "schema_version": subject_version, "revision": 1, "names": ["bench B-1"],
                 "lineage": "CW-3 calibrated on synthetic bench B-1 against its own reference standard"},
                {"source_id": reference_source, "schema_version": "1", "revision": 1, "names": ["bench M-1"],
                 "lineage": "RM-1 calibrated on synthetic bench M-1 against its own reference standard"}]}


@dataclass
class World:
    kernel: EvidenceKernel
    clock: Any
    context: Context
    mapping_ids: dict[tuple[str, str, int], int] = field(default_factory=dict)   # (source, schema version, revision) -> id
    seqs: list[int] = field(default_factory=list)                                 # last_seq after each replayed step
    notes: dict = field(default_factory=dict)


class Clock:
    def __init__(self, start: datetime):
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def set(self, when: datetime) -> None:
        self.now = when


def empty_world(db_path: str = ":memory:") -> World:
    clock = Clock(T_APPROVE - timedelta(hours=1))
    kernel = EvidenceKernel(db_path, clock, adapters())
    for spec in resource_specs():
        kernel.register_resource(spec, actor=OPERATOR)
    kernel.register_source(SUBJECT_SOURCE, "CW-3 collector stream (synthetic B-F2-3 installation)", actor=OPERATOR)
    return World(kernel, clock, Context())


def approve(world: World, source_id: str, template: str, devices: list[str], *, actor: str, rationale: str,
            cases: list[ConformanceCase], revision: int = 1, schema_version: str | None = None,
            valid_from: datetime | None = None, valid_until: datetime | None = None, proposer: str | None = None) -> int:
    mapping = template_mapping(template, source_id, devices, revision=revision, schema_version=schema_version,
                               valid_from=valid_from, valid_until=valid_until)
    mapping_id = world.kernel.propose_mapping(mapping, actor=proposer or actor)
    world.kernel.approve_mapping(mapping_id, actor=actor, rationale=rationale, cases=cases)
    world.mapping_ids[(source_id, mapping.schema_version, revision)] = mapping_id
    return mapping_id


def ingest(world: World, source_id: str, received_at: datetime, payload: bytes):
    world.clock.set(received_at)
    return world.kernel.ingest(source_id, payload)


def build_standard_world(db_path: str = ":memory:") -> World:
    world = empty_world(db_path)
    kernel, clock = world.kernel, world.clock
    clock.set(T_APPROVE)
    for resource, source in STANDARD_METER_SOURCE.items():
        kernel.register_source(source, f"RM-1 reference meter {STANDARD_METER[resource]} on {resource}", actor=OPERATOR)
    approve(world, SUBJECT_SOURCE, "cw3_v2", [D1], actor=CW3_ACTOR, cases=cw3_bench_cases(D1, "2"),
            rationale="firmware 2 reproduces the synthetic bench B-1 values")
    approve(world, SUBJECT_SOURCE, "cw3_v1", [D2], actor=CW3_ACTOR, cases=cw3_bench_cases(D2, "1"),
            rationale="firmware 1 reproduces the synthetic bench B-1 values")
    for resource, source in STANDARD_METER_SOURCE.items():
        approve(world, source, "rm1", [STANDARD_METER[resource]], actor=METER_ACTOR, cases=meter_bench_cases(STANDARD_METER[resource]),
                rationale="RM-1 reproduces the synthetic bench M-1 values")
    clock.set(T_APPROVE + timedelta(minutes=5))
    for resource, source in STANDARD_METER_SOURCE.items():
        world.context.register_plan(plan(resource, [source]), kernel.last_seq)
    installations = standard_installations()
    traffic, cases = [], {}
    for resource, inst in installations.items():
        subject = [{"role": "subject", "received_at": T_TRAFFIC + timedelta(seconds=3), "payload": inst.hello(T_TRAFFIC),
                    "instants": [], "sq": 0}] + inst.cw3_traffic(T_TRAFFIC, STANDARD_END)
        reference = inst.meter_traffic(T_TRAFFIC, STANDARD_END)
        for p in subject + reference:
            p["resource"] = resource
        traffic += subject + reference
        cases[resource] = standard_cases(resource, inst, [p for p in subject + reference if p["sq" if p["role"] == "subject" else "seq"] != 0])
    for p in merge(traffic):
        source = SUBJECT_SOURCE if p["role"] == "subject" else STANDARD_METER_SOURCE[p["resource"]]
        ingest(world, source, p["received_at"], p["payload"])
    for resource, source in STANDARD_METER_SOURCE.items():
        shas = [world.context.add_case(c) for c in cases[resource]]
        world.context.register_declaration(declaration(resource, source, shas), kernel.last_seq)
    clock.set(STANDARD_END)
    world.notes = {"installations": installations, "traffic": merge(traffic), "cases": cases}
    return world


def standard_world(db_path: str = ":memory:") -> World:
    """A fresh standard world (building it is quicker than copying and reopening one)."""
    return build_standard_world(db_path)


def standard_mapping_ids(kernel: EvidenceKernel) -> dict[tuple[str, str, int], int]:
    out = {}
    for e in kernel.events("mapping_proposed"):
        m = e["body"]["mapping"]
        out[(e["source_id"] or m["source_id"], m["schema_version"], m.get("revision", 1))] = e["seq"]
    return out


# --------------------------------------------------------------------------- the withheld-case harness (specification section 13)

PROPERTY_OF_BINDING = {"pct": "power_pct_of_nameplate", "w": "power_w"}


def _at(text: str | None) -> datetime | None:
    if text is None:
        return None
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(UTC)


def _expected_value(resource: str, prop: str, text: str) -> Any:
    spec = next(s for s in resource_specs() if s.resource_id == resource).properties[prop]
    return Fraction(text) if spec.value_type.value == "number" else text


def conformance_cases(step: dict) -> list[ConformanceCase]:
    kind = TEMPLATES[step["template"]].kind
    out = []
    for c in step.get("cases", []):
        expect = []
        for e in c["expect"]:
            resource = cw3.resource_id(e["device"]) if kind == "cw3" else METERS[e["device"]]
            expect.append(ExpectedObservation(resource, e["property"], _expected_value(resource, e["property"], e["value"]), _at(e.get("at"))))
        out.append(ConformanceCase(base64.b64decode(c["payload_b64"]), _at(c["received_at"]), tuple(expect), provenance=c["provenance"]))
    return out


def replay(case: dict, db_path: str = ":memory:") -> World:
    """Build the case's base world, then apply its steps in order.  ``world.seqs[i]`` is the ledger's last_seq after step i.
    A governance step the kernel refuses (e.g. an approval whose cases fail) is recorded in ``world.notes['refused']`` and
    the replay goes on, as an operator's refused attempt would."""
    if case.get("format") != "guppi.bf23.withheld_case/1":
        raise ValueError("not a guppi.bf23.withheld_case/1")
    world = standard_world(db_path) if case["base"] == "standard" else empty_world(db_path)
    ctx = world.context
    for c in case.get("case_files", []):
        ctx.add_case(c)
    world.notes = {"refused": {}, "plans": [canonical_sha256(p) for p in case.get("plans", [])]}
    kernel = world.kernel
    for index, step in enumerate(case["steps"]):
        if step.get("at"):
            world.clock.set(_at(step["at"]))
        op = step["op"]
        try:
            if op == "register_source":
                kernel.register_source(step["source_id"], step.get("description", step["source_id"]), actor=step.get("actor", OPERATOR))
            elif op == "approve":
                approve(world, step["source_id"], step["template"], list(step["devices"]), actor=step["actor"], rationale=step["rationale"],
                        cases=conformance_cases(step), revision=step.get("revision", 1), schema_version=step.get("schema_version"),
                        valid_from=_at(step.get("valid_from")), valid_until=_at(step.get("valid_until")),
                        proposer=step.get("proposer"))
            elif op == "revoke":
                key = (step["source_id"], step["schema_version"], step.get("revision", 1))
                kernel.revoke_mapping(world.mapping_ids[key], actor=step["actor"], rationale=step["rationale"])
            elif op == "ingest":
                ingest(world, step["source_id"], _at(step["received_at"]), base64.b64decode(step["payload_b64"]))
            elif op == "register_plan":
                ctx.register_plan(case["plans"][step["plan"]], kernel.last_seq)
            elif op == "register_declaration":
                ctx.register_declaration(case["declarations"][step["declaration"]], kernel.last_seq)
            else:
                raise ValueError(f"unknown op {op!r}")
        except (ValueError, KeyError) as exc:
            if op not in ("approve", "revoke", "register_source", "register_declaration"):
                raise
            world.notes["refused"][index] = f"{type(exc).__name__}: {exc}"
        except Exception as exc:                                      # GovernanceError, ConformanceFailure
            if op not in ("approve", "revoke", "register_source"):
                raise
            world.notes["refused"][index] = f"{type(exc).__name__}: {exc}"
        world.seqs.append(kernel.last_seq)
    return world


def query_plan_digest(world: World, case: dict, query: dict) -> str:
    if query["plan"] == "standard":
        return canonical_sha256(plan(query["resource"], [STANDARD_METER_SOURCE[query["resource"]]]))
    return canonical_sha256(case["plans"][query["plan"]])


def evaluate(world: World, case: dict, query: dict) -> dict:
    """One query, as B-F2-3 answers it: the outcome, corroborates, level and codes of the assessment of (subject sample,
    reference source), and the subject sample's Standing; or ``refused`` with the reason."""
    from guppi.corroboration import EvaluationContext, SubjectRef, standing_at
    ctx = world.context
    context = EvaluationContext(plans=dict(ctx.plans), declarations=dict(ctx.declarations), cases=dict(ctx.cases), adapters=adapters())
    subject = SubjectRef(SUBJECT_SOURCE, PROPERTY_OF_BINDING[query["binding"]], _at(query["subject_instant"]))
    result = standing_at(world.kernel, query["resource"], subject, now=_at(query["now"]), upto_seq=world.seqs[query["after_step"]],
                         plan=query_plan_digest(world, case, query), context=context, reference_source=query["reference_source"])
    if result.refused is not None:
        return {"outcome": "refused", "corroborates": False, "level": None, "codes": [result.refused], "standing": None}
    pair = [a for a in result.cross_assessments if a.reference_source == query["reference_source"]]
    if len(pair) != 1:
        raise AssertionError(f"expected one assessment for {query['reference_source']}, got {len(pair)}")
    a = pair[0]
    return {"outcome": a.outcome.value, "corroborates": a.corroborates, "level": a.level, "codes": sorted(a.codes),
            "standing": result.standing.value}


# --------------------------------------------------------------------------- the standard world's description, for the author


def describe_standard_world() -> dict:
    world = build_standard_world()
    k = world.kernel
    last = {}
    for p in world.notes["traffic"]:
        last[(p["resource"], p["role"])] = p
    installations = {}
    for resource, inst in world.notes["installations"].items():
        s, r = last[(resource, "subject")], last[(resource, "reference")]
        installations[resource] = {
            "cw3": {"device": inst.device, "fv": inst.fv, "pwr_meaning": {"pct": "1 % of NP per count", "w25": "25 W per count"}[inst.pwr_meaning],
                    "nameplate_w_programmed": inst.nameplate_w, "sample_second_device_clock": inst.sample_second,
                    "period_s": P.SUBJECT_PERIOD_S, "batch": P.SUBJECT_BATCH, "booted_with_h_frame_at": iso(inst.boot_at),
                    "last_frame": {"sq": s["sq"], "tb_device": iso(s["instants"][-1]), "received_at": iso(s["received_at"]),
                                   "cy": inst.starts_total(STANDARD_END)},
                    "next_sq": s["sq"] + 1},
            "meter": {"source_id": STANDARD_METER_SOURCE[resource], "dev": inst.meter, "fw": inst.meter_fw, "boot": inst.meter_boot,
                      "last_reading": {"seq": r["seq"], "end_meter_clock": iso(r["end"]), "received_at": iso(r["received_at"])},
                      "next_seq": r["seq"] + 1},
            "load_at_end": {"state": "running", "level_w_nominal": inst.segment(STANDARD_END).level_w},
        }
    approvals = []
    for e in k.events("mapping_approved"):
        proposed = next(x for x in k.events("mapping_proposed") if x["seq"] == e["body"]["mapping_id"])
        m = proposed["body"]["mapping"]
        approvals.append({"seq": e["seq"], "mapping_id": e["body"]["mapping_id"], "source_id": e["source_id"],
                          "schema_version": m["schema_version"], "revision": e["body"]["revision"], "actor": e["body"]["actor"],
                          "adapter_ref": m["adapter_ref"],
                          "targets": sorted(f"{t['resource_id']}.{t['property']}" + (" (requires_corroboration)" if t["requires_corroboration"] else "")
                                            for t in m["targets"])})
    ctx = world.context
    return {
        "_about": "The B-F2-3 standard base world (docs/experiments/02-b-f2-3-specification.md, section 13), generated by "
                  "tests/bf23_support.py from the declared models. Read-only description for withheld-case authors.",
        "parameters_digest": P.DIGEST, "relations": {b: P.relation_digest(b) for b in P.RELATIONS},
        "times": {"approvals": iso(T_APPROVE), "plans_registered": iso(T_APPROVE + timedelta(minutes=5)),
                  "traffic_from": iso(T_TRAFFIC), "cases_from": iso(T_CASES), "end": iso(STANDARD_END)},
        "last_seq": k.last_seq,
        "resources": {spec.resource_id: sorted(spec.properties) for spec in resource_specs()},
        "sources": [SUBJECT_SOURCE, *STANDARD_METER_SOURCE.values()],
        "meters_configured": METERS,
        "templates": {name: {"adapter_ref": t.adapter_ref, "default_schema_version": t.schema_version, "devices_are": t.kind}
                      for name, t in TEMPLATES.items()},
        "approvals": approvals,
        "decoded_state_codes": list(DECODED_STATES),
        "installations": installations,
        "plans": [{"digest": d, "registered_at_seq": s, "plan": p} for d, (p, s) in sorted(ctx.plans.items())],
        "declarations": [{"digest": k, "registered_at_seq": s, "declaration": d} for k, (d, s) in sorted(ctx.declarations.items())],
        "cases": [{"sha256": sha, "kind": c["kind"], "resource_id": c["resource_id"], "element": c["element"], "perturbed": c["perturbed"],
                   "kappa": c["kappa"], "periods": c["periods"], "payload_count": len(c["payloads"])} for sha, c in sorted(ctx.cases.items())],
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["--write"]:
        FIXTURES.mkdir(parents=True, exist_ok=True)
        STANDARD_WORLD_JSON.write_text(json.dumps(describe_standard_world(), indent=1, sort_keys=True) + "\n")
        print(f"wrote {STANDARD_WORLD_JSON}")
    else:
        print(json.dumps(describe_standard_world(), indent=1, sort_keys=True))
