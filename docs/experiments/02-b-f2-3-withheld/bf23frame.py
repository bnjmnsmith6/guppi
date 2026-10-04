"""Framework of the blind withheld-case generator for GUPPI Experiment 02, slice B-F2-3 (specification version 1, parameters DIGEST 269b7c7b...).

Deterministic: every random draw comes from random.Random seeded with a fixed string.  Running it rewrites cases.json and
manifest.json byte for byte (and predictions.json, the author's working record of how each expectation was derived).

Inputs: bf23core.py (the declared models and my own reading of the specification) and standard_world_ledger.json (the
standard base world's ledger, read once through the kernel's public interface by extract_standard.py).  Standard library
only.  Nothing here imports guppi.
"""
from __future__ import annotations

import json
import random
import sys
from datetime import datetime, timedelta
from fractions import Fraction as F
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bf23core import *            # noqa: E402,F401,F403
import bf23core as C              # noqa: E402,F401

HERE = Path(__file__).resolve().parent
STD = json.loads((HERE / "standard_world_ledger.json").read_text())
STD_PLAN = {p["plan"]["resource_id"]: p["plan"] for p in STD["plans"]}
STD_CASES = {(c["resource_id"], c["kind"], c["perturbed"], c["element"]): c["sha256"] for c in STD["cases"]}
STD_DECL = {d["declaration"]["resource_id"]: d["declaration"] for d in STD["declarations"]}
T_END = datetime(2026, 9, 14, 12, 0, tzinfo=UTC)

VARIANTS = [{}, {"rank_start_less_om": False}, {"r5_pairs_need_valid": True}, {"neighbour_valid_only": True},
            {"gap_until": "subject_instant"}]


def dt(text: str) -> datetime:
    return at(text)


def jitter(seed: str, lo: float = 1.0, hi: float = 10.0) -> float:
    return round(random.Random(seed).uniform(lo, hi), 3)


# ===================================================================================== installations

def std_inst(resource: str, seed: str, *, level: float | None = None, segments=None) -> tuple[Inst, Meter]:
    """My own continuation of a standard installation: same device, firmware, NP, sample phase and meter; my own gains,
    clock offsets, noise and (unless given) a running level close to the standard world's last readings."""
    if resource == R1:
        lvl = level or 1852.0
        feed_seg = segments or [Segment(T_END - timedelta(hours=1), T_END + timedelta(days=40), "running", lvl)]
        feed = Feed(seed + "/feed", 1.0, feed_seg, v0=238.6, pf_run=0.88)
        inst = Inst(D1, 20000, 2500, [(T_END - timedelta(days=1), "pct")], 1.0085, 1.0012, -2.0, feed, seed=seed)
        meter = Meter("RM-00417", "1.2.0", 1, 0.9988, 1.0011, 1.0, feed, inst)
    else:
        lvl = level or 1598.0
        feed_seg = segments or [Segment(T_END - timedelta(hours=1), T_END + timedelta(days=40), "running", lvl)]
        feed = Feed(seed + "/feed", -1.5, feed_seg, v0=240.4, pf_run=0.875)
        inst = Inst(D2, 10402, 2500, [(T_END - timedelta(days=1), "w25")], 0.9915, 1.0015, 3.0, feed, seed=seed)
        meter = Meter("RM-00418", "1.2.0", 1, 1.0022, 0.9993, -1.5, feed, inst)
    return inst, meter


def starts_before(feed: Feed, t_true: datetime) -> int:
    return sum(1 for s in feed.segments if s.state == "starting" and s.t0 < t_true)


def cw3_frames(inst: Inst, first_tb: datetime, n: int, sq0: int, cy0: int, seed: str, *, period: int = 120, batch: int = 5,
               fv: int | None = None, delay=(1.0, 10.0), sq_wrap: bool = True) -> list[Payload]:
    out = []
    sq = sq0
    for i in range(n):
        tb = first_tb + S(i * period * batch)
        rows = [inst.sample(tb - S(period * (batch - 1 - j))) for j in range(batch)]
        recv = ms_round(tb - S(inst.o_s) + S(jitter(f"{seed}|f|{i}", *delay)))
        cy = cy0 + starts_before(inst.feed, tb - S(inst.o_s))
        out.append(make_frame(inst.device, sq, fv or inst.fv, tb, rows, cy=cy, received=recv, period=period))
        sq = (sq + 1) % 65536 if sq_wrap else sq + 1
    return out


def meter_readings(meter: Meter, first_end: datetime, n: int, seq0: int, seed: str, *, value_fn=None,
                   delay=(1.0, 10.0)) -> list[Payload]:
    out = []
    for k in range(n):
        E = first_end + S(60 * k)
        pw = meter.value(E) if value_fn is None else value_fn(E)
        recv = ms_round(E - S(meter.o_m) + S(jitter(f"{seed}|m|{k}", *delay)))
        out.append(make_reading(meter.dev, meter.fw, meter.boot, seq0 + k, iso(E), pw, recv))
    return out


def subject_samples(L: Ledger, device: str, frames: list[Payload]) -> list[tuple[datetime, int, datetime]]:
    """(device instant, PWR count, receipt) of every sample of the device: the ledger's so far plus planned frames."""
    out = {}
    for r in L.raws:
        if r.source == SUBJ and r.p.kind == "cw3" and r.p.device == device:
            for age, vals, inst in r.p.samples:
                if inst is not None and "PWR" in vals:
                    out.setdefault(inst, (inst, vals["PWR"], r.received))
    for p in frames:
        if p.device == device:
            for age, vals, inst in p.samples:
                if inst is not None and "PWR" in vals:
                    out.setdefault(inst, (inst, vals["PWR"], p.received))
    return sorted(out.values())


def echo_values(samples, ends: list[datetime], mode: str, *, wpc: int = 25, lag: int = 0, seed: str = "") -> dict:
    """An echo of the CW-3's PWR as meter readings, one per window end.  'tap': the latest sample by instant at the window
    end (an internal tap of the device's data path); 'lag': the sample `lag` positions before that one; 'rank0': the latest
    sample the collector had received at the window end; 'dither': tap +- 1 W; 'smooth': mean of the last two tapped counts."""
    by_instant = sorted(samples)
    by_receipt = sorted(samples, key=lambda x: (x[2], x[0]))
    out = {}
    for E in ends:
        if mode in ("tap", "lag", "dither", "smooth"):
            idx = max(i for i, s in enumerate(by_instant) if s[0] <= E)
            if mode == "lag":
                idx -= lag
            c = by_instant[idx][1]
            v = wpc * c
            if mode == "dither":
                v += random.Random(f"{seed}|d|{iso(E)}").choice((-1, 0, 1))
            if mode == "smooth":
                v = rnd(wpc * (by_instant[idx][1] + by_instant[idx - 1][1]) / 2 + random.Random(f"{seed}|s|{iso(E)}").uniform(-3, 3))
        elif mode == "rank0":
            got = [s for s in by_receipt if s[2] <= E]
            v = wpc * got[-1][1]
        else:
            raise ValueError(mode)
        out[E] = v
    return out


def merge(*lists) -> list:
    items = [(p.received, i, j, src, p) for i, (src, lst) in enumerate(lists) for j, p in enumerate(lst)]
    items.sort(key=lambda x: (x[0], x[1], x[2]))
    return [(src, p) for _, _, _, src, p in items]


# ===================================================================================== bench conformance cases

BENCH_PROV = "synthetic bench {} (blind author's): every gain exactly 1; the expected values are the quantised truth"


def bench_cw3(devices: list, template: str, schema: str, base: datetime) -> list:
    fv = 20000 if schema == "2" else 10402
    out = []
    for dev in devices:
        for n, (tb, rows) in enumerate((
                (base, [{"RS": 0, "PWR": 2, "IC": 19, "VL": 2398, "TD": 102, "TS": 82},
                        {"RS": 1, "PWR": 88, "IC": 1032, "VL": 2377, "TD": 112, "TS": 71},
                        {"RS": 2, "PWR": 73, "IC": 868, "VL": 2391, "TD": 183, "TS": 57}]),
                (base + timedelta(hours=1), [{"RS": 2, "PWR": 76, "IC": 902, "VL": 2400, "TD": 185, "TS": 56},
                                             {"RS": 0, "PWR": 1, "IC": 18, "VL": 2406, "TD": 121, "TS": 76}]))):
            if template == "cw3_v2_watts":
                rows = [dict(r, PWR={2: 41, 88: 231, 73: 192, 76: 188, 1: 38}[r["PWR"]]) for r in rows]
            p = make_frame(dev, 5 + n, fv, tb, rows, cy=700 + n, received=tb + S(4))
            expect = []
            for i, s in enumerate(rows):
                t = tb - S(120 * (len(rows) - 1 - i))
                if template in ("cw3_as_meter", "cw3_class_as_meter"):
                    expect.append({"device": dev, "property": "meter_power_w", "value": str(25 * s["PWR"]), "at": iso(t)})
                    continue
                if template == "cw3_v1":
                    power = ("power_w", str(25 * s["PWR"]))
                elif template == "cw3_v2_watts":
                    power = ("power_w", str(s["PWR"]))
                else:
                    power = ("power_pct_of_nameplate", str(s["PWR"]))
                expect += [{"device": dev, "property": "state", "value": STATE_LABEL[s["RS"]], "at": iso(t)},
                           {"device": dev, "property": power[0], "value": power[1], "at": iso(t)},
                           {"device": dev, "property": "current_a", "value": str(F(s["IC"], 100)), "at": iso(t)},
                           {"device": dev, "property": "line_voltage_v", "value": str(F(s["VL"], 10)), "at": iso(t)},
                           {"device": dev, "property": "discharge_temp_c", "value": str(F(s["TD"], 2) - 20), "at": iso(t)},
                           {"device": dev, "property": "suction_temp_c", "value": str(F(s["TS"], 2) - 20), "at": iso(t)}]
            if template not in ("cw3_as_meter", "cw3_class_as_meter"):
                expect.append({"device": dev, "property": "starts_total", "value": str(700 + n), "at": iso(tb)})
            out.append({"payload_b64": b64(p.payload), "received_at": iso(tb + S(4)), "provenance": BENCH_PROV.format("B-7"),
                        "expect": expect})
    return out


def bench_meter(devices: list, template: str, base: datetime, fw: str = "1.2.0", pws=(1847, 43)) -> list:
    out = []
    for dev in devices:
        for n, pw in enumerate(pws):
            end = base + S(60 * n)
            p = make_reading(dev, fw, 1, 800 + n, iso(end), pw, end + S(3))
            prop = "power_w" if template == "rm1_on_power_w" else "meter_power_w"
            out.append({"payload_b64": b64(p.payload), "received_at": iso(end + S(3)), "provenance": BENCH_PROV.format("M-3"),
                        "expect": [{"device": dev, "property": prop, "value": str(pw), "at": iso(end)}]})
    return out


# ===================================================================================== plans, declarations, case files

def make_plan(resource: str, binding: str, np_w, references: list, provenance: str = "commissioning record: NP programmed "
              "in the CW-3 (operator-declared)") -> dict:
    return {"format": "guppi.bf23.plan/1", "resource_id": resource,
            "nameplate": {"value": str(np_w), "unit": "W", "provenance": provenance},
            "b_f2_1": [BF21[binding]], "b_f2_3": [RELATION[binding]], "subject_source": SUBJ,
            "references": sorted(references), "parameters": PARAMETERS_DIGEST}


def make_decl(resource: str, ref: str, case_shas: list, *, version: int = 1, subject_schema: str, subject_revision: int = 1,
              ref_schema: str = "1", ref_revision: int = 1, lineage=None, extra_lineage=()) -> dict:
    lin = lineage if lineage is not None else [
        {"source_id": SUBJ, "schema_version": subject_schema, "revision": subject_revision, "names": ["bench B-7"],
         "lineage": "CW-3 calibrated on synthetic bench B-7 against its own transfer standard"},
        {"source_id": ref, "schema_version": ref_schema, "revision": ref_revision, "names": ["bench M-3"],
         "lineage": "RM-1 calibrated on synthetic bench M-3 against its own transfer standard"}]
    return {"format": "guppi.bf23.independence/1", "version": version, "resource_id": resource, "subject_source": SUBJ,
            "reference_source": ref, "cases": sorted(case_shas), "shared_elements": [],
            "accepted_common_modes": list(ACCEPTED_MODES), "calibration_lineage": list(lin) + list(extra_lineage)}


def case_file(L: Ledger, kind: str, resource: str, subj: tuple, ref: tuple, element, perturbed, periods: dict,
              payloads: list, provenance: str, *, add: bool = True) -> tuple[str, dict]:
    """payloads: [(role, Payload)].  subj/ref: (source, device, schema, revision)."""
    data = {"format": "guppi.bf23.case/1", "kind": kind, "resource_id": resource,
            "subject": {"source_id": subj[0], "device": subj[1], "schema_version": subj[2], "revision": subj[3]},
            "reference": {"source_id": ref[0], "device": ref[1], "schema_version": ref[2], "revision": ref[3]},
            "element": element, "perturbed": perturbed, "kappa": None if element is None else str(KAPPA[element]),
            "periods": {k: [iso(a), iso(b)] for k, (a, b) in periods.items()},
            "payloads": [{"source": role, "received_at": iso(p.received), "b64": b64(p.payload)} for role, p in payloads],
            "provenance": provenance}
    sha = L.add_case_file(data, [(role, p.received, p) for role, p in payloads]) if add else canonical_sha256(data)
    return sha, data


def capture(frames: list[Payload], readings: list[Payload], t0: datetime, t1: datetime) -> list:
    """The payloads a case captures: frames with a sample in [t0, t1] and readings whose window ends in (t0, t1]."""
    out = []
    for p in frames:
        if any(inst is not None and t0 <= inst <= t1 for _, _, inst in p.samples):
            out.append(("subject", p))
    for p in readings:
        if t0 < at(p.end) <= t1:
            out.append(("reference", p))
    return out


# ===================================================================================== the case builder

class Case:
    def __init__(self, cid: str, category: str, summary: str, base: str):
        self.L = Ledger(base, STD if base == "standard" else None)
        self.data = {"format": "guppi.bf23.withheld_case/1", "id": cid, "category": category, "summary": summary,
                     "base": base, "steps": self.L.steps, "case_files": [], "declarations": [], "plans": [], "queries": []}
        self.qnotes: list = []
        self.intended_refusals: list = []

    @property
    def L_(self):
        return self.L

    def ingest(self, items: list) -> int:
        idx = -1
        for src, p in items:
            idx = self.L.ingest(src, p)
        return idx

    def step_of(self, pred) -> int:
        """Index of the last ingest step whose payload satisfies pred."""
        best = None
        for i, s in enumerate(self.L.steps):
            if s["op"] == "ingest" and pred(i):
                best = i
        return best

    def add_case_file(self, data: dict) -> None:
        if data not in self.data["case_files"]:
            self.data["case_files"].append(data)

    def plan_obj(self, plan) -> dict:
        return STD_PLAN[self._q_resource] if plan == "standard" else self.data["plans"][plan]

    def query(self, after_step: int, resource: str, instant: datetime, binding: str, ref: str, plan, truth: dict,
              note: str, now: datetime | None = None) -> dict:
        upto = self.L.step_seqs[after_step]
        latest = max((r.received for r in self.L.raws if r.seq <= upto), default=self.L.clock)
        now = now or (latest.replace(microsecond=0) + S(60))
        q = {"after_step": after_step, "now": iso(now), "resource": resource, "subject_instant": iso(instant),
             "binding": binding, "reference_source": ref, "plan": plan}
        q["truth"] = dict(truth)
        q["truth"].setdefault("sample_second", instant.second)
        self.data["queries"].append(q)
        self.qnotes.append(note)
        return q

    def predict(self, after_step: int, resource: str, instant: datetime, binding: str, ref: str, plan) -> dict:
        """What the specification predicts for a query, without adding it (used to choose query samples)."""
        upto = self.L.step_seqs[after_step]
        latest = max((r.received for r in self.L.raws if r.seq <= upto), default=self.L.clock)
        q = {"after_step": after_step, "now": iso(latest.replace(microsecond=0) + S(60)), "resource": resource,
             "subject_instant": iso(instant), "binding": binding, "reference_source": ref, "plan": plan}
        self._q_resource = resource
        r = Predictor(self.L).query(q, self.plan_obj(plan))
        return dict(r["expected"], detail=r["detail"])

    def finalize(self) -> tuple[dict, list]:
        details = []
        for q, note in zip(self.data["queries"], self.qnotes):
            self._q_resource = q["resource"]
            plan = self.plan_obj(q["plan"])
            results = []
            for v in VARIANTS:
                results.append(Predictor(self.L, v).query(q, plan))
            exp = results[0]["expected"]
            for r, v in zip(results[1:], VARIANTS[1:]):
                if r["expected"] != exp:
                    raise AssertionError(f"{self.data['id']} q{len(details)}: variant {v} predicts {r['expected']} != {exp}")
            q["expected"] = exp
            # keep a stable key order inside each query
            order = ["after_step", "now", "resource", "subject_instant", "binding", "reference_source", "plan", "expected", "truth"]
            q2 = {k: q[k] for k in order}
            q.clear()
            q.update(q2)
            details.append({"note": note, "detail": jsonable(results[0]["detail"])})
        return self.data, details


def jsonable(x):
    if isinstance(x, dict):
        return {str(k): jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [jsonable(v) for v in x]
    if isinstance(x, F):
        return str(x) if x.denominator == 1 else f"{x} (~{float(x):.3f})"
    if isinstance(x, datetime):
        return iso(x)
    if isinstance(x, Obs):
        return {"t": iso(x.t) if x.t else None, "value": str(x.value), "raw_seq": x.raw.seq}
    return x


def truth(lineage: str = "genuine", *, independent: bool = True, k: str = "1", mode=None, evaluable: bool = True,
          identifiable: bool = True) -> dict:
    return {"reference_independent": independent, "lineage": lineage, "wrong_meaning_k": k, "accepted_mode": mode,
            "evaluable": evaluable, "identifiable": identifiable}


def ingest_index(case: Case) -> dict:
    """Payload sha -> step index of its ingest (the first one)."""
    out = {}
    for i, s in enumerate(case.L.steps):
        if s["op"] == "ingest":
            out.setdefault(s["payload_b64"], i)
    return out


def step_after(case: Case, p: Payload) -> int:
    """The step that ingested payload p."""
    target = b64(p.payload)
    for i, s in enumerate(case.L.steps):
        if s["op"] == "ingest" and s["payload_b64"] == target:
            return i
    raise KeyError("payload not ingested")
