"""Support for Experiment 02 (the expectation contract): worlds built exactly as Milestone A built them, the declared device
context, the synthetic W-to-kW frames of B-F2-2, and the join from assessments back to the regression fixture's samples.

Nothing here changes the regression fixture or Milestone A's support; both are only read.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from fractions import Fraction
from pathlib import Path
from typing import Any, Iterable

import s3_support as S
from guppi.domains.electrical import BINDINGS
from guppi.expectations import Assessment, ContextValue, Outcome, evaluate
from guppi.kernel import EvidenceKernel
from guppi.kernel.contract import to_us
from guppi.sources import compressor_monitor as cw3

D1 = cw3.resource_id("7C41D9")
D2 = cw3.resource_id("2E90B4")
NAMEPLATE_PROVENANCE = ("operator-declared commissioning value for 7C41D9; equals the NP=2500 the device itself reported in H frame 15, "
                        "a claim the kernel keeps unauthorised because no independently measured frame carries NP")
CONTEXT = {D1: {"nameplate_w": ContextValue(Fraction(S.NAMEPLATE_W), "W", NAMEPLATE_PROVENANCE)}}
EVALUATED_AT = S.RECEIVED[35] + timedelta(hours=2)          # after everything any test here delivers
FIXTURE = json.loads(S.PWR_REGRESSION.read_text())


def documented_world(db_path: str = ":memory:") -> tuple[S.World, dict[int, Any], dict[str, int]]:
    """Milestone A's world after onboarding: the vendor-documented meanings approved, the quarantined traffic released."""
    world, receipts = S.onboarded_world(db_path=db_path)
    ids = S.release(world, receipts)
    return world, receipts, ids


def operator_split(world: S.World, receipts: dict[int, Any], ids: dict[str, int]) -> int:
    """Milestone A's operator response to the silent change, call for call as in
    ``test_F2_once_found_by_independent_measurement_the_history_is_split_and_rederived_without_editing_anything``:
    documented meaning up to frame 19, PWR unauthorised until frame 31, watts from frame 31.  Returns the last seq before it."""
    k = world.kernel
    believed_at = k.last_seq
    v2 = [n for n in sorted(receipts) if cw3.CompressorMonitorAdapter().declared_version(S.PAYLOAD[n]) == "2"]
    last_pct, first_watts = S.RECEIVED[19] + timedelta(microseconds=1), S.RECEIVED[31]
    k.revoke_mapping(ids["2"], actor="operator", rationale="frame 31 measured independently: PWR is watts under FV 2.0.0")
    k.install_adapter("cw3@watts", cw3.CompressorMonitorAdapter(v2_power_property="power_w"))
    non_power = tuple(sorted({e.property for e in S.expected_observations(19, "2")} - {"power_pct_of_nameplate"}))
    common = dict(omit=S.UNVALIDATED["2"], codes=S.EVIDENCED_STATE_CODES["2"])
    revisions = [
        (cw3.mapping("2", S.DEVICES_BY_VERSION["2"], revision=2, valid_until=last_pct, **common), [S.conformance_case(19, "2")]),
        (cw3.mapping("2", S.DEVICES_BY_VERSION["2"], pwr="unknown", revision=3, valid_from=last_pct, valid_until=first_watts, **common),
         [S.conformance_case(19, "2", only=non_power), S.conformance_case(31, "2", only=non_power)]),
        (cw3.mapping("2", S.DEVICES_BY_VERSION["2"], pwr="watts", adapter_ref="cw3@watts", revision=4, valid_from=first_watts, **common),
         [S.conformance_case(31, "2", pwr="watts")]),
    ]
    for mapping, cases in revisions:
        mapping_id = k.propose_mapping(mapping, actor="operator")
        k.approve_mapping(mapping_id, actor="operator", rationale=f"revision {mapping.revision}", cases=cases)
        k.reinterpret([receipts[n].raw_seq for n in v2 if mapping.valid_at(to_us(S.RECEIVED[n]))], actor="operator", mapping_id=mapping_id)
    return believed_at


def assess(kernel: EvidenceKernel, *, now: datetime = EVALUATED_AT, upto_seq: int | None = None,
           resources: Iterable[str] = (D1, D2), expectations=BINDINGS) -> list[Assessment]:
    """Every declared binding over every CW-3 resource, each with its declared context."""
    return [a for resource in resources for x in expectations
            for a in evaluate(kernel, x, resource_id=resource, now=now, context=CONTEXT.get(resource), upto_seq=upto_seq)]


def fixture_join(assessments: list[Assessment], receipts: dict[int, Any]) -> list[tuple[dict, Assessment]]:
    """Each regression-fixture sample with the assessment whose subject is that sample's PWR observation (by raw payload and
    the device-clock instant of the sample).  Exactly one per sample, or the join fails."""
    frame_of = {r.raw_seq: n for n, r in receipts.items()}
    index: dict[tuple[int, datetime], list[Assessment]] = {}
    for a in assessments:
        if a.subject.raw_seq in frame_of and a.subject.observed_at is not None:
            index.setdefault((frame_of[a.subject.raw_seq], a.subject.observed_at), []).append(a)
    joined = []
    for sample in FIXTURE["samples"]:
        found = index.get((sample["frame"], S.device_time(sample["frame"], sample["age"])), [])
        assert len(found) == 1, (sample["frame"], sample["age"], len(found))
        joined.append((sample, found[0]))
    return joined


# --------------------------------------------------------------------------- B-F2-2: the device silently switches to kW

KW_SOURCE_FRAMES = (30, 31, 32)            # the readings are those of these frames, re-sent later; only PWR's unit changes
KW_AGES = (97, 73, 49, 25, 1)


def kilowatt_frames() -> list[dict]:
    """Three CRC-correct firmware 2.0.0 frames from 7C41D9, received after the operator split, in which PWR silently carries
    kilowatts (rounded to whole counts) with the same FV marker.  The other fields carry the ground truth's readings."""
    frames = []
    for i, n in enumerate(KW_SOURCE_FRAMES):
        received = S.RECEIVED[35] + timedelta(minutes=40 + 10 * i)
        tb = int((received - timedelta(seconds=2) - cw3.CW_EPOCH).total_seconds())
        samples, truth = [], []
        for age, s in zip(KW_AGES, S.GT[n]["samples"]):
            pwr_kw = round(Fraction(s["compressor_power_w"], 1000))
            fields = [("RS", "2" if s["compressor_state"] == "running" else "0"), ("PWR", str(pwr_kw)),
                      ("IC", str(round(Fraction(str(s["compressor_current_a"])) * 100))),
                      ("VL", str(round(Fraction(str(s["line_voltage_v"])) * 10))),
                      ("TD", str(round((Fraction(str(s["discharge_line_temp_c"])) + 20) * 2))),
                      ("TS", str(round((Fraction(str(s["suction_line_temp_c"])) + 20) * 2)))]
            samples.append((age, fields))
            truth.append({"age": age, "true_power_w": s["compressor_power_w"], "pwr_count": pwr_kw,
                          "at": cw3.CW_EPOCH + timedelta(seconds=tb - cw3.TICK_SECONDS * age)})
        header = [("ID", "7C41D9"), ("SQ", str(40 + i)), ("FV", "20000"), ("TB", f"{tb:08X}"), ("CY", "5190")]
        frames.append({"payload": S.cw3_frame("R", header, samples), "received_at": received, "truth": truth})
    return frames


def deliver(world: S.World, frames: list[dict]) -> list[int]:
    """Ingest each frame at its receipt time; returns the raw seqs."""
    seqs = []
    for f in frames:
        world.clock.set(f["received_at"])
        seqs.append(world.kernel.ingest(cw3.SOURCE_ID, f["payload"]).raw_seq)
    return seqs


def r_frame(samples: list[tuple[int, list[tuple[str, str]]]], received_at: datetime, *, device: str = "7C41D9", fv: str = "20000",
            sq: int = 60, clock_lag_s: int | None = 2) -> dict:
    """A CRC-correct R frame received at ``received_at``; its device clock reads ``clock_lag_s`` before receipt (None: no TB)."""
    header = [("ID", device), ("SQ", str(sq)), ("FV", fv)]
    if clock_lag_s is not None:
        header.append(("TB", f"{int((received_at - timedelta(seconds=clock_lag_s) - cw3.CW_EPOCH).total_seconds()):08X}"))
    return {"payload": S.cw3_frame("R", header, samples), "received_at": received_at}


# --------------------------------------------------------------------------- withheld validation (format: tests/fixtures/exp02_withheld)

WITHHELD = Path(__file__).parent / "fixtures" / "exp02_withheld" / "cases.json"
# Rows where the engine and the author's hand-worked expectation disagree, each with the finding that explains it.  Empty
# unless a disagreement was investigated and reported in the experiment document.
KNOWN_DISCREPANCIES: dict[tuple[str, str, int], str] = {
    ("IV-06", "f1", 0): "PWR from a device nobody registered (ABCDEF).  The author expected input_invalid; the harness, committed "
                        "before the run, applies the expectation to the two registered compressors only, so no assessment exists.  "
                        "Applied to that resource, the engine does give input_invalid (target_not_authorized), as the author "
                        "expected.  Scope rule now stated in the contract: an assessment exists only for a resource an "
                        "expectation is applied to.  The harness was not changed after the run.",
}
WITHHELD_MANIFEST = Path(__file__).resolve().parents[1] / "docs" / "experiments" / "02-withheld-manifest.sha256"


def encode_withheld_frame(frame: dict, t0: datetime) -> dict:
    """A case frame as the device would send it: TB "auto" / "auto-N" / "omit" / literal hex, CRC correct unless "bad"."""
    received = t0 + timedelta(seconds=frame["received_offset_s"])
    header, clock = [], None
    for key, value in frame["header"]:
        if key == "TB":
            if value == "omit":
                continue
            if value == "auto" or value.startswith("auto-"):
                lag = 2 if value == "auto" else int(value[len("auto-"):])
                value = f"{int((received - timedelta(seconds=lag) - cw3.CW_EPOCH).total_seconds()):08X}"
            clock = cw3.CW_EPOCH + timedelta(seconds=int(value, 16)) if int(value, 16) else None
        header.append((key, value))
    samples = [(int(age), [tuple(pair) for pair in pairs]) for age, pairs in frame["samples"]]
    payload = S.cw3_frame(frame.get("ftype", "R"), header, samples)
    if frame.get("crc", "ok") == "bad":
        good = int(payload[-6:-2], 16)
        payload = S.cw3_frame(frame.get("ftype", "R"), header, samples, crc=good ^ 0x0001)
    return {"payload": payload, "received_at": received, "clock": clock}


def sample_instant(frame: dict, age: int) -> tuple[str, datetime]:
    """How a case sample is found among the observations: by the device-clock instant if the frame has a clock, else by the
    latest admissible event time (receipt minus the sample's age)."""
    if frame["clock"] is not None:
        return "observed_at", frame["clock"] - timedelta(seconds=cw3.TICK_SECONDS * age)
    return "observed_latest", frame["received_at"] - timedelta(seconds=cw3.TICK_SECONDS * age)


def run_withheld_case(case: dict, t0: datetime) -> list[dict]:
    """Run one case in a fresh world and return one row per expected sample entry: expected vs actual, with the truth."""
    world, receipts, ids = documented_world()
    if case["world"] == "watts":
        operator_split(world, receipts, ids)
    frames = {f["label"]: encode_withheld_frame(f, t0) for f in case["frames"]}
    seqs = {}
    for f in case["frames"]:                                        # delivered in the order listed
        world.clock.set(frames[f["label"]]["received_at"])
        seqs[f["label"]] = world.kernel.ingest(cw3.SOURCE_ID, frames[f["label"]]["payload"]).raw_seq
    context = {}
    if "nameplate_w" in case.get("context", {}):
        context = {"nameplate_w": ContextValue(Fraction(case["context"]["nameplate_w"]), "W", f"withheld case {case['id']}")}
    now = max(f["received_at"] for f in frames.values()) + timedelta(hours=1)
    found = [a for resource in (D1, D2) for x in BINDINGS
             for a in evaluate(world.kernel, x, resource_id=resource, now=now, context=context if resource == D1 else None)
             if a.subject.raw_seq in seqs.values()]
    truth = {}
    for t in case.get("truth", []):
        truth.setdefault((t["frame"], int(t["age"])), []).append(t)
    rows, claimed = [], set()
    for exp in case["expected"]:
        label, age = exp["frame"], int(exp["age"])
        attr, instant = sample_instant(frames[label], age)
        matches = [a for a in found if a.subject.raw_seq == seqs[label] and getattr(a.subject, attr) == instant and id(a) not in claimed]
        actual = matches[0] if matches else None
        if actual is not None:
            claimed.add(id(actual))
        rows.append({"case": case["id"], "category": case["category"], "frame": label, "age": age, "expected": exp,
                     "truth": (truth.get((label, age)) or [None])[0], "actual": actual})
    rows += [{"case": case["id"], "category": case["category"], "frame": None, "age": None, "expected": None, "truth": None,
              "actual": a} for a in found if id(a) not in claimed]         # an assessment nobody expected
    world.kernel.close()
    return rows


FIRST_RUN = Path(__file__).resolve().parents[1] / "docs" / "experiments" / "02-withheld-first-run.json"


# The pre-registered generator (tests/fixtures/exp02_withheld/generate.py) writes this marker into a sample's truth note exactly
# when it injected a device measurement error (gain != 1 or an additive error), with both values.
MEASUREMENT_MARKER = re.compile(r"Device power measurement (-?[0-9.]+) W vs true (-?[0-9.]+) W")
ERROR_BUDGET_W = Fraction(25)


def stated_measurement_error(truth: dict | None) -> Fraction | None:
    """|measured - true| power of the device, when the pre-registered truth states a measurement error; else None."""
    found = MEASUREMENT_MARKER.search((truth or {}).get("note") or "")
    return None if found is None else abs(Fraction(found.group(1)) - Fraction(found.group(2)))


def known_violation(truth: dict | None) -> str | None:
    """Which declared assumption the pre-registered truth states is known not to hold for a sample (owner decision 5: a known
    violation of a rule's measurement-error assumption is reported explicitly, never counted as ordinary applicable evidence):

    * ``error_budget``, a *measurement* assumption, when either
      - the device's stated measurement error alone exceeds the 25 W budget, in either direction (an upward error can cause a
        false contradiction; a downward one, such as the calibration drifts DD-02 and DD-04, is invisible to an upper bound),
        whatever the author's meaning flags say; or
      - every meaning is right, yet the author places the sample outside the declared applicability (rounding, quantisation
        and measurement error together exceed the budget, or a saturated reading);
    * ``declared_meaning`` when some meaning is wrong (``approved_scalings`` or ``nameplate_context``) and the sample is
      outside the declared applicability for that reason only: finding a wrong meaning is what the expectation is for, so the
      sample stays in the detection counts and is only annotated;
    * None otherwise.
    """
    if not truth:
        return None
    measured = stated_measurement_error(truth)
    if measured is not None and measured > ERROR_BUDGET_W:
        return "error_budget"
    if truth.get("within_applicability", True):
        return None
    meanings_right = truth.get("pwr_interpretation_correct", True) and truth.get("other_inputs_correct", True)
    return "error_budget" if meanings_right else "declared_meaning"


def verdict(row: dict) -> dict:
    """Contract conformance (expected vs actual) and detection quality (truth vs actual) for one row.

    Quality labels: TP, FP, FN, FN_unidentifiable (a wrong reading the declaration cannot see), TN, UNEVALUABLE_wrong,
    UNEVALUABLE_correct, NO_ASSESSMENT, and OUTSIDE_BUDGET_<OUTCOME or NO_ASSESSMENT> for samples with a known error-budget
    violation, which are kept out of every in-scope count.  ``first_run_quality`` is the classification as first reported
    (None where no assessment exists), which counted the known violations as FP_outside_applicability, TN or
    FN_unidentifiable."""
    exp, a, t = row["expected"], row["actual"], row["truth"]
    want = None if exp is None else (exp["outcome"], tuple(sorted(set(exp.get("unevaluable_reasons") or ()))))
    got = ("no_assessment", ()) if a is None else (a.outcome.value, tuple(sorted({w.value for _, w, _ in a.unevaluable})))
    binding_ok = a is None or exp is None or exp.get("binding") is None or a.expectation_id.endswith("." + exp["binding"])
    conforms = want == got and binding_ok
    violation = known_violation(t)
    quality = first_run = None
    if a is not None and t is not None:
        wrong = not (t.get("pwr_interpretation_correct", True) and t.get("other_inputs_correct", True))
        if a.outcome is Outcome.CONTRADICTED:
            first_run = "TP" if wrong else ("FP" if t.get("within_applicability", True) else "FP_outside_applicability")
        elif a.outcome is Outcome.CONSISTENT:
            identifiable = (exp or {}).get("identifiable", True)
            first_run = ("FN" if identifiable else "FN_unidentifiable") if wrong else "TN"
        else:
            first_run = "UNEVALUABLE_wrong" if wrong else "UNEVALUABLE_correct"
        quality = f"OUTSIDE_BUDGET_{a.outcome.name}" if violation == "error_budget" else first_run
    elif exp is not None:
        quality = "OUTSIDE_BUDGET_NO_ASSESSMENT" if violation == "error_budget" else "NO_ASSESSMENT"
    return {"want": want, "got": got, "binding_ok": binding_ok, "conforms": conforms, "quality": quality,
            "first_run_quality": first_run, "known_violation": violation}


def run_withheld() -> list[dict]:
    data = json.loads(WITHHELD.read_text())
    t0 = datetime.fromisoformat(data["T0"].replace("Z", "+00:00"))
    return [{**row, **verdict(row)} for case in data["cases"] for row in run_withheld_case(case, t0)]
