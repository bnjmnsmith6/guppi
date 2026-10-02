"""Support for the unfamiliar-source (S3) experiment: the blind vendor's fixtures, expectations derived from the vendor's
*ground truth* (never from this repo's adapter), and the onboarding sequence an operator would follow."""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from pathlib import Path
from typing import Any

from guppi.kernel import ConformanceCase, EvidenceKernel, ExpectedObservation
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


def expected_observations(n: int, version: str) -> list[ExpectedObservation]:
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
        else:
            out.append(ExpectedObservation(dev, "power_pct_of_nameplate", Fraction(round(Fraction(s["compressor_power_w"] * 100, NAMEPLATE_W))), when))
        if s.get("alarm"):
            out.append(ExpectedObservation(dev, "alarm_cause", s["alarm"], when))
    if entry.get("compressor_starts_total") is not None and "|CY=" in text(n):
        out.append(ExpectedObservation(dev, "starts_total", Fraction(entry["compressor_starts_total"]), device_time(n, 0)))
    return out


def conformance_case(n: int, version: str, *, only: tuple[str, ...] | None = None) -> ConformanceCase:
    expect = [e for e in expected_observations(n, version) if only is None or e.property in only]
    return ConformanceCase(PAYLOAD[n], RECEIVED[n], tuple(expect))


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


def approve_both_versions(kernel: EvidenceKernel, **mapping_options: Any) -> dict[str, int]:
    ids = {}
    for version, cases in (("1", (6, 8, 12, 27)), ("2", (19,))):
        mapping_id = kernel.propose_mapping(cw3.mapping(version, DEVICES, **mapping_options), actor="operator")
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
