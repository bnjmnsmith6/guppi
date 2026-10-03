"""Authoring aid: replay every withheld case through the MILESTONE A kernel and check the hand-stated expectations.

Imports only Milestone A code (tests/s3_support.py, guppi.kernel, guppi.sources).  It does NOT use, and must never import,
any expectation implementation.  It does two things:

1. confirms what the kernel stores for each case (which PWR / IC / VL observations exist, valid or invalid, and their event
   times), i.e. the facts the hand labels rest on;
2. re-derives each expected outcome with the author's own literal reading of the declared contract (co_sampled alignment over
   the kernel's stored rows) and reports any disagreement with cases.json.

Delivery follows the harness rules stated to the author: fresh world per case; clock = T0 + received_offset_s; TB "auto" =
receipt - 2 s, "auto-N" = receipt - N s, "omit" = no TB item, else literal; frames built with s3_support.cw3_frame.

Run from the repository root:  python3 tests/fixtures/exp02_withheld/kernel_check.py
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

import s3_support as S                                   # noqa: E402  (Milestone A test support)
from guppi.kernel import contract as c                    # noqa: E402
from guppi.sources import compressor_monitor as cw3       # noqa: E402

HERE = Path(__file__).parent
T0 = datetime(2026, 10, 1, 22, 37, 54, tzinfo=timezone.utc)
CW_EPOCH = datetime(2016, 7, 1, tzinfo=timezone.utc)
POWER = ("power_w", "power_pct_of_nameplate")
INPUTS = ("current_a", "line_voltage_v")


def build_world(kind: str):
    world, receipts = S.onboarded_world()
    ids = S.release(world, receipts)
    if kind == "watts":                                   # Milestone A's operator split, as in test_unfamiliar_source.py (F2)
        k = world.kernel
        v2 = [n for n in sorted(receipts) if cw3.CompressorMonitorAdapter().declared_version(S.PAYLOAD[n]) == "2"]
        last_pct, first_watts = S.RECEIVED[19] + timedelta(microseconds=1), S.RECEIVED[31]
        non_power = tuple(sorted({e.property for e in S.expected_observations(19, "2")} - {"power_pct_of_nameplate"}))
        k.revoke_mapping(ids["2"], actor="operator", rationale="frame 31 measured independently: PWR is watts under FV 2.0.0")
        k.install_adapter("cw3@watts", cw3.CompressorMonitorAdapter(v2_power_property="power_w"))
        common = dict(omit=S.UNVALIDATED["2"], codes=S.EVIDENCED_STATE_CODES["2"])
        revisions = [
            (cw3.mapping("2", S.DEVICES_BY_VERSION["2"], revision=2, valid_until=last_pct, **common), [S.conformance_case(19, "2")]),
            (cw3.mapping("2", S.DEVICES_BY_VERSION["2"], pwr="unknown", revision=3, valid_from=last_pct, valid_until=first_watts, **common),
             [S.conformance_case(19, "2", only=non_power), S.conformance_case(31, "2", only=non_power)]),
            (cw3.mapping("2", S.DEVICES_BY_VERSION["2"], pwr="watts", adapter_ref="cw3@watts", revision=4, valid_from=first_watts, **common),
             [S.conformance_case(31, "2", pwr="watts")]),
        ]
        for mapping, cases in revisions:
            mid = k.propose_mapping(mapping, actor="operator")
            k.approve_mapping(mid, actor="operator", rationale=f"revision {mapping.revision}", cases=cases)
            k.reinterpret([receipts[n].raw_seq for n in v2 if mapping.valid_at(c.to_us(S.RECEIVED[n]))], actor="operator", mapping_id=mid)
    elif kind != "documented":
        raise ValueError(kind)
    return world


def encode(frame: dict) -> tuple[bytes, datetime]:
    receipt = T0 + timedelta(seconds=frame["received_offset_s"])
    header = []
    for key, value in frame["header"]:
        if key == "TB":
            if value == "omit":
                continue
            if value == "auto" or value.startswith("auto-"):
                back = 2 if value == "auto" else int(value[5:])
                value = f"{int((receipt - CW_EPOCH).total_seconds()) - back:08X}"
        header.append((key, value))
    samples = [(age, [tuple(p) for p in items]) for age, items in frame["samples"]]
    good = S.cw3_frame(frame["ftype"], header, samples)
    if frame["crc"] == "bad":
        body = good[:good.rfind(b"CK=") + 3]
        right = int(good[len(body):len(body) + 4], 16)
        return S.cw3_frame(frame["ftype"], header, samples, crc=right ^ 0x5A5A), receipt
    return good, receipt


def current_rows(kernel) -> list[dict]:
    keys = ["obs_id", "interp_id", "raw_seq", "resource_id", "property", "value", "observed_at_us", "observed_earliest_us",
            "observed_latest_us", "time_basis", "quality", "reasons"]
    cur = kernel._conn.execute(
        f"SELECT {', '.join('o.' + k for k in keys)} FROM observation o WHERE o.interp_id = "
        "(SELECT MAX(interp_id) FROM interpretation WHERE raw_seq = o.raw_seq) ORDER BY o.obs_id")
    return [dict(zip(keys, r)) for r in cur]


def interval(r):
    if r["observed_earliest_us"] is not None and r["observed_latest_us"] is not None:
        return r["observed_earliest_us"], r["observed_latest_us"]
    if r["observed_at_us"] is not None:
        return r["observed_at_us"], r["observed_at_us"]
    return None


def same_time(a, b):
    return all(a[k] == b[k] for k in ("observed_at_us", "observed_earliest_us", "observed_latest_us", "time_basis"))


def overlaps(a, b):
    ia, ib = interval(a), interval(b)
    return ia is not None and ib is not None and max(ia[0], ib[0]) <= min(ia[1], ib[1])


def evaluate(subject, rows, context):
    """The author's literal reading of the declaration (co_sampled, upper bound, tolerance 25 W, exact arithmetic)."""
    reasons, values = set(), {}
    pct = subject["property"] == "power_pct_of_nameplate"
    if pct and context is None:
        reasons.add("context_missing")
    if subject["quality"] != "valid":
        reasons.add("input_invalid")
    for prop in INPUTS:
        mine = [r for r in rows if r["resource_id"] == subject["resource_id"] and r["property"] == prop]
        cands = [r for r in mine if r["raw_seq"] == subject["raw_seq"] and r["interp_id"] == subject["interp_id"] and same_time(r, subject)]
        if len(cands) > 1:
            reasons.add("input_ambiguous")
        elif len(cands) == 1:
            if cands[0]["quality"] != "valid":
                reasons.add("input_invalid")
            else:
                values[prop] = c.dec_value(cands[0]["value"])
        elif any(r["raw_seq"] == subject["raw_seq"] or overlaps(r, subject) for r in mine):
            reasons.add("input_not_co_sampled")
        else:
            reasons.add("input_missing")
    if reasons:
        return "unevaluable", sorted(reasons), None, None
    p = c.dec_value(subject["value"])
    lhs = p * Fraction(context["nameplate_w"]) / 100 if pct else p
    rhs = values["line_voltage_v"] * values["current_a"]
    return ("contradicted" if lhs > rhs + 25 else "consistent"), [], lhs, rhs


def main() -> int:
    doc = json.loads((HERE / "cases.json").read_text())
    problems, stored = [], {"valid": 0, "invalid": 0}
    for case in doc["cases"]:
        world = build_world(case["world"])
        raw_of = {}
        for frame in case["frames"]:
            payload, receipt = encode(frame)
            world.clock.set(receipt)
            raw_of[frame["label"]] = world.kernel.ingest(cw3.SOURCE_ID, payload).raw_seq
        rows = current_rows(world.kernel)
        produced = {}                                       # (frame, item) -> evaluation
        for frame in case["frames"]:
            subjects = [r for r in rows if r["raw_seq"] == raw_of[frame["label"]] and r["property"] in POWER]
            items = [i for i, (_, fields) in enumerate(frame["samples"]) if any(k == "PWR" and v != "255" for k, v in fields)]
            if subjects and len(subjects) != len(items):
                problems.append(f"{case['id']} {frame['label']}: {len(subjects)} PWR observations for {len(items)} PWR items")
                continue
            for item, subject in zip(items, subjects):
                stored[subject["quality"]] += 1
                produced[(frame["label"], item)] = (subject["property"],) + evaluate(subject, rows, case.get("context"))
        for e in case["expected"]:
            key = (e["frame"], e["item"])
            got = produced.pop(key, None)
            if e["outcome"] == "no_assessment":
                if got is not None:
                    problems.append(f"{case['id']} {key}: expected no assessment, kernel stored a PWR observation")
                continue
            if got is None:
                problems.append(f"{case['id']} {key}: expected {e['outcome']}, but the kernel stored no PWR observation")
                continue
            prop, outcome, reasons, lhs, rhs = got
            mine = (prop, outcome, reasons, None if lhs is None else str(lhs), None if rhs is None else str(rhs))
            want = (e["binding"], e["outcome"], e["unevaluable_reasons"],
                    None if e["lhs_w"] is None else str(Fraction(e["lhs_w"])), None if e["rhs_w"] is None else str(Fraction(e["rhs_w"])))
            if mine != want:
                problems.append(f"{case['id']} {key}: cases.json {want} but independent evaluation {mine}")
        for key in produced:
            problems.append(f"{case['id']} {key}: a PWR observation exists that cases.json does not list")
        world.kernel.close()
    print(f"{len(doc['cases'])} cases replayed; PWR observations stored valid={stored['valid']} invalid={stored['invalid']}")
    for p in problems:
        print("PROBLEM:", p)
    print("OK: every hand-stated expectation agrees with the replay" if not problems else f"{len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
