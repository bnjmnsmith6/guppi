"""Support for the unfamiliar-source (S3) experiment: the blind vendor's fixtures, expectations derived from the vendor's
*ground truth* (never from this repo's adapter), and the onboarding sequence an operator would follow."""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any

from guppi.kernel import ConformanceCase, EvidenceKernel, ExpectedObservation
from guppi.kernel.contract import dec_value, to_us
from guppi.sources import compressor_monitor as cw3
from synthetic import FakeClock, World, build_world

FIX = Path(__file__).parent / "fixtures" / "s3"
TIMELINE = [json.loads(line) for line in (FIX / "timeline.jsonl").read_text().splitlines() if line.strip()]
GT = {e["n"]: e for e in json.loads((FIX / "ground_truth.json").read_text())}
PAYLOAD = {e["n"]: (FIX / e["payload_file"]).read_bytes() for e in TIMELINE}
RECEIVED = {e["n"]: datetime.fromisoformat(e["received_at"].replace("Z", "+00:00")) for e in TIMELINE}
DEVICES = ("7C41D9", "2E90B4")
NAMEPLATE_W = 2500                                                                  # from the vendor's own H frame (n=15) and ground truth

# how the traffic divides, by what each frame *is* (decided from the vendor materials, not from kernel output)
GOOD_V1 = (1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12, 14, 16, 18, 21, 27, 29)
GOOD_V2 = (17, 19, 20, 26, 28)
H_V2 = (15,)
CLOCK_FAR_AHEAD = (22, 25)
NO_CLOCK = (23, 24)
UNREADABLE = (10, 13)
SILENT_CHANGE = (30, 31, 32, 33, 34, 35)
MEASURED_INDEPENDENTLY = (6, 7, 8, 12, 19, 27, 31)

# the vendor's ground truth uses different words from its own spec for two enumeration values
STATE_LABEL = {"idle": "idle", "starting": "starting", "running": "running", "fault": "alarm", "lockout": "call_without_current"}


def text(n: int) -> str:
    return PAYLOAD[n].decode("ascii", "replace")


def device_time(n: int, age: int) -> datetime:
    """The vendor's documented formula, restated independently of the adapter: sample time = TB - 5 s * age, TB counted from 2016-07-01."""
    tb = re.search(r"\|TB=([0-9A-F]{8})\|", text(n)).group(1)
    return datetime(2016, 7, 1, tzinfo=timezone.utc) + timedelta(seconds=int(tb, 16) - 5 * age)


def ages(n: int) -> list[int]:
    return [int(a) for a in re.findall(r"@(\d+):", text(n))]


def quantise(value: Any, steps_per_unit: int, offset: int = 0) -> Fraction:
    """What a device with this resolution would report for a true value (round to the nearest step)."""
    v = Fraction(str(value))
    return Fraction(round((v - offset) * steps_per_unit), steps_per_unit) + offset


def expected_observations(n: int, version: str, pwr: str = "as_documented") -> list[ExpectedObservation]:
    """Everything the ground truth says frame n should yield, in the property vocabulary of the mapping."""
    entry, dev, out = GT[n], cw3.resource_id(GT[n]["device_id"]), []
    for age, s in zip(ages(n), entry["samples"]):
        when = device_time(n, age)
        out += [ExpectedObservation(dev, "current_a", quantise(s["compressor_current_a"], 100), when),
                ExpectedObservation(dev, "line_voltage_v", quantise(s["line_voltage_v"], 10), when),
                ExpectedObservation(dev, "discharge_temp_c", quantise(s["discharge_line_temp_c"], 2, -20), when),
                ExpectedObservation(dev, "suction_temp_c", quantise(s["suction_line_temp_c"], 2, -20), when),
                ExpectedObservation(dev, "state", STATE_LABEL[s["compressor_state"]], when)]
        if version == "1":
            out.append(ExpectedObservation(dev, "power_w", quantise(s["compressor_power_w"], Fraction(1, 25)), when))
        elif pwr == "watts":
            out.append(ExpectedObservation(dev, "power_w", Fraction(s["compressor_power_w"]), when))
        else:
            out.append(ExpectedObservation(dev, "power_pct_of_nameplate", Fraction(round(Fraction(s["compressor_power_w"] * 100, NAMEPLATE_W))), when))
        if s.get("alarm"):
            out.append(ExpectedObservation(dev, "alarm_cause", s["alarm"], when))
    if entry.get("compressor_starts_total") is not None and "|CY=" in text(n):
        out.append(ExpectedObservation(dev, "starts_total", Fraction(entry["compressor_starts_total"]), device_time(n, 0)))
    return out


def conformance_case(n: int, version: str, *, only: tuple[str, ...] | None = None, pwr: str = "as_documented") -> ConformanceCase:
    expect = [e for e in expected_observations(n, version, pwr) if only is None or e.property in only]
    return ConformanceCase(PAYLOAD[n], RECEIVED[n], tuple(expect), provenance="vendor ground truth, independently measured frame (tests/fixtures/s3/ground_truth.json)")


# --------------------------------------------------------------------------- the operator's sequence

def new_kernel(clock: FakeClock, db_path: str = ":memory:") -> EvidenceKernel:
    return EvidenceKernel(db_path, clock, {cw3.ADAPTER_REF: cw3.CompressorMonitorAdapter()})


def replay_traffic(kernel: EvidenceKernel, clock: FakeClock, numbers=None) -> dict[int, Any]:
    """Deliver the vendor's traffic in order, each frame at the instant the collector received it."""
    receipts = {}
    for entry in TIMELINE:
        if numbers is not None and entry["n"] not in numbers:
            continue
        clock.set(RECEIVED[entry["n"]])
        receipts[entry["n"]] = kernel.ingest(cw3.SOURCE_ID, PAYLOAD[entry["n"]])
    return receipts


def register_everything(kernel: EvidenceKernel) -> None:
    kernel.register_source(cw3.SOURCE_ID, "CompWatch CW-3 collector stream (vendor doc TS-DOC-0412 Rev. E)", actor="operator")
    for device in DEVICES:
        kernel.register_resource(cw3.resource_spec(device), actor="operator")


# Approval needs every target exercised by independently measured values.  No measured frame (6, 7, 8, 12, 19, 27, 31) contains
# an alarm or a reset reason, and the only measured firmware-2 frame (19) carries no nameplate, so those meanings cannot be
# approved yet: their claims are kept, as unauthorised.  Only 7C41D9 ever ran firmware 2, so that meaning is approved for it alone.
UNVALIDATED = {"1": ("alarm_cause", "reset_reason"), "2": ("alarm_cause", "reset_reason", "nameplate_input_w")}
DEVICES_BY_VERSION = {"1": DEVICES, "2": ("7C41D9",)}
# Every compressor state can influence a consequential decision, so each decoded state code needs independent evidence, for
# each compressor.  The measured frames show 2E90B4 idle (0) and running (2) under firmware 1, and 7C41D9 only running (2),
# under either firmware.  Starting (1), lockout (3) and fault (7) are documented but never measured, so they are not decoded:
# frames carrying them keep the code, stored as invalid.
EVIDENCED_STATE_CODES = {"1": {"7C41D9": {"state": (2,)}, "2E90B4": {"state": (0, 2)}}, "2": {"7C41D9": {"state": (2,)}}}
CODE_OF = {prop: {label: code for code, label in table.items()}
           for prop, table in (("state", cw3.STATE_CODES), ("alarm_cause", cw3.ALARM_CODES), ("reset_reason", cw3.RESET_CODES))}


def as_reported(prop: str, value: Any) -> Any:
    """What the frame carries for a value: the device's code for an enumerated property (stored as reported when not decoded)."""
    return Fraction(CODE_OF[prop][value]) if prop in CODE_OF else value


def decodes(n: int, version: str, prop: str, label: Any) -> bool:
    """Whether the approved mapping decodes this value for frame n's device: only state codes with measured evidence are."""
    if prop != "state":
        return True
    return CODE_OF["state"][label] in EVIDENCED_STATE_CODES[version].get(GT[n]["device_id"], {}).get("state", ())


def undecoded_codes(n: int, version: str) -> set[Fraction]:
    """The state codes frame n carries that its device's code table does not decode."""
    labels = {STATE_LABEL[s["compressor_state"]] for s in GT[n]["samples"]}
    return {as_reported("state", label) for label in labels if not decodes(n, version, "state", label)}


def kept_undecoded(row: dict, n: int, version: str) -> bool:
    """A state claim whose code has no measured evidence for this device: kept as reported, invalid, reason code_not_in_table."""
    return row["property"] == "state" and json.loads(row["reasons"])[-1:] == ["code_not_in_table"] and \
        dec_value(row["value"]) in undecoded_codes(n, version)


def approve_both_versions(kernel: EvidenceKernel, **mapping_options: Any) -> dict[str, int]:
    ids = {}
    for version, cases in (("1", (6, 8, 12, 27)), ("2", (19,))):
        mapping_id = kernel.propose_mapping(cw3.mapping(version, DEVICES_BY_VERSION[version], omit=UNVALIDATED[version],
                                                        codes=EVIDENCED_STATE_CODES[version], **mapping_options), actor="operator")
        kernel.approve_mapping(mapping_id, actor="operator",
                               rationale=f"firmware generation {version} reproduces independently measured values (frames {list(cases)})",
                               cases=[conformance_case(n, version) for n in cases])
        ids[version] = mapping_id
    return ids


def rows_for(kernel: EvidenceKernel, n_raw_seq: int) -> list[dict]:
    """Typed observations from the *latest* interpretation of one raw, as dicts."""
    cur = kernel._conn.execute(
        "SELECT o.obs_id, o.resource_id, o.property, o.value, o.observed_at_us, o.quality, o.reasons FROM observation o "
        "WHERE o.raw_seq = ? AND o.interp_id = (SELECT MAX(interp_id) FROM interpretation WHERE raw_seq = o.raw_seq) ORDER BY o.obs_id", (n_raw_seq,))
    keys = ["obs_id", "resource_id", "property", "value", "observed_at_us", "quality", "reasons"]
    return [dict(zip(keys, r)) for r in cur]


def onboarded_world(prelude=None, db_path: str = ":memory:") -> tuple[World, dict[int, Any]]:
    """The two known sources plus the *unfamiliar* traffic, delivered before anyone understands it.

    ``prelude(world)`` runs first (e.g. to give the known sources some state to protect).  Nothing about S3 is registered yet.
    """
    clock = FakeClock()
    world = build_world(db_path, clock)
    world.kernel.install_adapter(cw3.ADAPTER_REF, cw3.CompressorMonitorAdapter())
    if prelude is not None:
        prelude(world)
    return world, replay_traffic(world.kernel, world.clock)


def release(world: World, receipts: dict[int, Any], **mapping_options: Any) -> dict[str, int]:
    """Establish meaning explicitly, then release the quarantined traffic with a recorded reinterpret."""
    kernel = world.kernel
    register_everything(kernel)
    world.clock.set(RECEIVED[35] + timedelta(minutes=30))
    mapping_ids = approve_both_versions(kernel, **mapping_options)
    kernel.reinterpret(sorted(r.raw_seq for r in receipts.values()), actor="operator")
    return mapping_ids


# --------------------------------------------------------------------------- hand-built, CRC-correct frames for edge cases

def cw3_frame(ftype: str = "R", header: list[tuple[str, str]] | None = None, samples: list[tuple[int, list[Any]]] | None = None,
              *, terminator: bytes = b"\r\n", crc: int | None = None) -> bytes:
    """Build a frame the way the device would, with a correct CRC unless one is forced."""
    header = header if header is not None else [("ID", "7C41D9"), ("SQ", "1"), ("FV", "10302"), ("TB", "1349145B"), ("CY", "5000")]
    items = ["CW3", ftype] + [f"{k}={v}" for k, v in header]
    for age, pairs in samples or []:
        items.append(f"@{age}:" + ",".join(item if isinstance(item, str) else f"{item[0]}={item[1]}" for item in pairs))
    covered = ("|".join(items) + "|").encode("utf-8")
    check = cw3.crc16_ccitt_false(covered) if crc is None else crc
    return covered + f"CK={check:04X}".encode() + terminator


# --------------------------------------------------------------------------- F2 regression fixture: the silent PWR change

PWR_REGRESSION = Path(__file__).parent / "fixtures" / "regression" / "cw3_pwr_silent_change.json"


def pwr_regression(kernel: EvidenceKernel, raw: dict[int, int]) -> dict:
    """Every firmware-2.x PWR sample, read from the frame text and the ground truth, beside what the kernel made of it under
    the vendor-documented mapping.  Kernel-independent columns let Milestone B check its cross-signal rules against it."""
    samples = []
    for n in sorted(raw):
        found = re.search(r"\|FV=(\d+)\|", text(n))
        if not found or int(found.group(1)) // 10000 != 2 or not ages(n):
            continue
        items = re.findall(r"@(\d+):([^|]*)", text(n))
        for (age, body), truth in zip(items, GT[n]["samples"]):
            fields = dict(pair.split("=") for pair in body.split(","))
            count, ic, vl = int(fields["PWR"]), int(fields["IC"]), int(fields["VL"])
            obs = kernel._conn.execute(
                "SELECT quality, reasons, uncertainties, reported_value FROM observation o WHERE o.raw_seq = ? AND o.property = 'power_pct_of_nameplate' "
                "AND o.observed_at_us = ? AND o.interp_id = (SELECT MAX(interp_id) FROM interpretation WHERE raw_seq = o.raw_seq)",
                (raw[n], to_us(device_time(n, int(age))))).fetchone()
            samples.append({
                "frame": n, "age": int(age), "segment": "silent_change" if n in SILENT_CHANGE else "control",
                "pwr_count": count, "true_state": truth["compressor_state"], "true_power_w": truth["compressor_power_w"],
                "documented_meaning_w": count * NAMEPLATE_W // 100,                 # 1 % of the 2500 W nameplate per count
                "documented_meaning_correct": count == round(Fraction(truth["compressor_power_w"] * 100, NAMEPLATE_W)),
                "ic_count": ic, "vl_count": vl, "apparent_power_va": str(Decimal(ic * vl) / 1000),     # V x I from the same frame
                "kernel": {"quality": obs[0], "reasons": json.loads(obs[1]), "uncertainties": json.loads(obs[2]),
                           "reported_value": obs[3]},
            })
    return {"_about": "Firmware 2.x PWR samples of CW-3 device 7C41D9: control (documented meaning holds) and the silent change "
                      "(same FV marker, PWR now in watts). Regenerate only deliberately: see docs/experiments/01-evidence-contract.md.",
            "nameplate_w": NAMEPLATE_W, "samples": samples}
