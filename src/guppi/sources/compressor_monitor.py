"""Unfamiliar source S3: the CompWatch CW-3 compressor monitor (vendor document TS-DOC-0412 Rev. E).

Written *after* the kernel was frozen, from the vendor spec alone.  Everything here is domain-owned:

* the wire format: ``CW3|R|ID=..|SQ=..|FV=..|TB=..|CY=..|@age:RS=..,PWR=..,..|CK=XXXX`` (7-bit ASCII, CRC-16/CCITT-FALSE);
* the device clock: seconds since 2016-07-01 UTC in hex, with sample time = TB - 5 s * age;
* that frames carry **no unit tags**: the adapter therefore emits raw integer *counts* labelled with a wire unit
  (``IC_count``, ``TD_count`` ...), and the *approved mapping* declares what each count means
  (``TD: count/2 - 20 degC``, ``PWR: 25 W per count`` for firmware 1.x and ``1 % of nameplate per count`` for 2.x).
  Scaling is therefore reviewable, versioned data in the ledger, not buried in code;
* the firmware version: ``FV = major*10000 + minor*100 + patch``; the vendor guarantees minor/patch releases do not
  change encodings, so the adapter reports the *major* number as the schema version;
* enumerations (``RS`` state, ``FC`` alarm cause, ``RR`` reset reason) are finite, documented device codes.  The adapter
  reports the code as sent; the mapping's versioned code table says what each code means, so each code's meaning is reviewed
  and validated on its own, and a code the table does not define is kept, never guessed.

Frames without a device clock (``TB`` omitted, or ``TB=00000000`` from firmware before 1.2.0): the vendor says to anchor
them to the receiver's time of receipt.  The adapter states only what the frame establishes - each sample is ``5 s * age``
older than the frame's assembly, and assembly was no later than receipt - via ``Claim.before_receipt``.  The kernel bounds
the event time with its own receipt clock; nobody turns it into an instant.  How much earlier than receipt assembly may have
been is bounded by the vendor's retransmission rules (section 9), declared in the mapping as ``max_delivery_delay_seconds``.

PWR (finding F2): its meaning has already changed once across firmware generations, and once more *without* any change to the
firmware marker.  Nothing in a frame can show which meaning applies, so the power targets are declared
``requires_corroboration``: their values are kept exactly as reported and never authorise an action on their own.  Once a
change has been found by independent measurement, ``mapping(pwr=...)`` with a validity period expresses the corrected
meaning for a stretch of receipt time ("watts", or "unknown": map everything else and leave PWR unauthorised).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from typing import Any, Iterable, Mapping

from guppi.kernel.contract import Claim, ParsedPayload, PropertySpec, ResourceSpec, SourceMapping, TargetSpec

SOURCE_ID = "cw3-collector"
ADAPTER_REF = "cw3@1"
RESOURCE_PREFIX = "hvac.compressor."
CW_EPOCH = datetime(2016, 7, 1, tzinfo=timezone.utc)
TICK_SECONDS = 5
PWR_SATURATED = 255
# Vendor section 9: a frame is retransmitted at most 3 times, 30 s apart, then discarded, so the last transmission leaves the
# device no later than 90 s after assembly.  30 s is added for transit.  This is an operator assumption recorded in the mapping.
MAX_DELIVERY_DELAY_SECONDS = 120

STATES = ("idle", "starting", "running", "call_without_current", "alarm")
ALARMS = ("sensor_fault", "overcurrent", "locked_rotor", "low_line_voltage", "high_line_voltage")
RESETS = ("power_on", "watchdog", "firmware_update", "brown_out")
# The vendor's code tables (TS-DOC-0412 Rev. E).  They go into the mapping as data; see ``mapping(codes=...)``.
STATE_CODES = {0: STATES[0], 1: STATES[1], 2: STATES[2], 3: STATES[3], 7: STATES[4]}
ALARM_CODES = {1: ALARMS[0], 2: ALARMS[1], 3: ALARMS[2], 4: ALARMS[3], 5: ALARMS[4]}
RESET_CODES = {0: RESETS[0], 1: RESETS[1], 2: RESETS[2], 3: RESETS[3]}
_TABLES = {"state": STATE_CODES, "alarm_cause": ALARM_CODES, "reset_reason": RESET_CODES}


# --------------------------------------------------------------------------- wire format

def crc16_ccitt_false(data: bytes) -> int:
    """Polynomial 0x1021, initial value 0xFFFF, no reflection, no final XOR."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


@dataclass(frozen=True)
class Frame:
    ftype: str
    header: dict[str, str]
    samples: tuple[tuple[int, dict[str, str]], ...]      # (age in ticks, items) in frame order


def parse_frame(payload: bytes) -> Frame:
    """Strict: a frame that is truncated, damaged, non-ASCII or malformed is refused outright (vendor section 9)."""
    if not payload.endswith((b"\r\n", b"\n")):
        raise ValueError("frame lacks its CR LF terminator (truncated?)")
    body = payload[:-2] if payload.endswith(b"\r\n") else payload[:-1]
    cut = body.rfind(b"|CK=")
    if cut < 0:
        raise ValueError("frame has no CK item")
    check_text = body[cut + 4:]
    if not re.fullmatch(rb"[0-9A-F]{4}", check_text):
        raise ValueError("CK is not four upper-case hex digits")
    covered = body[:cut + 1]                              # up to and including the '|' that precedes CK=
    if crc16_ccitt_false(covered) != int(check_text, 16):
        raise ValueError("CRC mismatch: frame damaged in transit")
    items = covered.decode("ascii").split("|")[:-1]      # 7-bit only; the covered text ends with '|'
    if len(items) < 2 or items[0] != "CW3":
        raise ValueError("not a CW3 frame")
    ftype = items[1]
    if ftype not in ("R", "H"):
        raise ValueError(f"reserved frame type {ftype!r}")
    header: dict[str, str] = {}
    samples: list[tuple[int, dict[str, str]]] = []
    for item in items[2:]:
        if item.startswith("@"):
            age_text, colon, rest = item[1:].partition(":")
            if not colon or not age_text.isdigit():
                raise ValueError(f"malformed sample item {item!r}")
            sample: dict[str, str] = {}
            for pair in rest.split(","):
                key, eq, value = pair.partition("=")
                if not eq or not key or key in sample:
                    raise ValueError(f"malformed or duplicate sample key in {item!r}")
                sample[key] = value
            samples.append((int(age_text), sample))
        else:
            key, eq, value = item.partition("=")
            if not eq or not key or key in header:
                raise ValueError(f"malformed or duplicate header item {item!r}")
            header[key] = value
    return Frame(ftype, header, tuple(samples))


def _count(text: str) -> Any:
    """An exact integer count, or the original text so the kernel can flag it instead of the adapter hiding it."""
    return Fraction(int(text)) if text.isdigit() else text


def _code(text: str) -> int | str:
    """A device code as sent: its number, or the text itself if it is not one (the mapping's code table decides what it means)."""
    return int(text) if text.isdigit() else text


# --------------------------------------------------------------------------- the adapter

class CompressorMonitorAdapter:
    """Pure function of the frame bytes.  No state between frames, no knowledge of the receiver's clock."""

    _SAMPLE_KEYS = {"RS", "PWR", "IC", "VL", "TD", "TS", "FC"}
    _HEADER_KEYS = {"ID", "SQ", "FV", "TB", "CY", "HW", "RR", "NP"}

    def __init__(self, v2_power_property: str = "power_pct_of_nameplate"):
        # Which property firmware 2.x's PWR field is reported as: what the vendor documents, or "power_w" for an
        # operator-installed variant after the silent change was found (see ``mapping(pwr="watts")``).
        if v2_power_property not in ("power_pct_of_nameplate", "power_w"):
            raise ValueError("v2_power_property must be power_pct_of_nameplate or power_w")
        self.v2_power_property = v2_power_property

    def declared_version(self, payload: bytes) -> str | None:
        found = re.search(rb"\|FV=(\d{1,6})\|", payload)
        return str(int(found.group(1)) // 10000) if found else None

    def parse(self, payload: bytes) -> ParsedPayload:
        frame = parse_frame(payload)
        header = frame.header
        device = header.get("ID", "")
        if not re.fullmatch(r"[0-9A-F]{6}", device):
            raise ValueError("ID must be six upper-case hex digits")
        resource = RESOURCE_PREFIX + device.lower()
        major = int(header["FV"]) // 10000 if header.get("FV", "").isdigit() else None
        if major is None:
            raise ValueError("FV missing or malformed")

        frame_time: datetime | None = None                # TB absent, or TB=00000000 (clock not set, firmware < 1.2.0)
        tb_text = header.get("TB")
        if tb_text is not None:
            if not re.fullmatch(r"[0-9A-F]{8}", tb_text):
                raise ValueError("TB must be eight upper-case hex digits")
            if int(tb_text, 16) != 0:
                frame_time = CW_EPOCH + timedelta(seconds=int(tb_text, 16))

        def stamp(age: int = 0) -> tuple[datetime | None, timedelta | None, str]:
            try:
                offset = timedelta(seconds=TICK_SECONDS * age)
                if frame_time is None:        # no device clock: only "this long before assembly", and assembly <= receipt
                    return None, offset, f"no TB; {TICK_SECONDS}*{age} s before frame assembly; assembly not after receipt"
                return frame_time - offset, None, f"TB={tb_text}-{TICK_SECONDS}*{age}"
            except OverflowError:
                raise ValueError("sample age puts the sample time outside the representable range") from None

        claims: list[Claim] = []
        unmapped: dict[str, Any] = {k: v for k, v in header.items() if k not in self._HEADER_KEYS}
        if "HW" in header:
            unmapped["HW"] = header["HW"]                 # documented, but there is nothing in the household model for it

        def add(prop: str, value: Any, unit: str | None, age: int = 0) -> None:
            when, before_receipt, raw = stamp(age)
            claims.append(Claim(resource, prop, value, unit, when, raw, before_receipt=before_receipt))

        if "CY" in header:
            add("starts_total", _count(header["CY"]), "count")
        if "NP" in header:
            add("nameplate_input_w", _count(header["NP"]), "W")
        if "RR" in header:
            add("reset_reason", _code(header["RR"]), None)

        power_prop = "power_w" if major == 1 else self.v2_power_property
        for age, sample in frame.samples:
            for key, text in sample.items():
                if key == "RS":
                    add("state", _code(text), None, age)
                elif key == "FC":
                    add("alarm_cause", _code(text), None, age)
                elif key == "PWR":
                    if text == str(PWR_SATURATED):        # "255 = saturated": a lower bound, not a reading. Say so; do not guess.
                        unmapped.setdefault("PWR_saturated_at_age", []).append(age)
                    else:
                        add(power_prop, _count(text), "PWR_count", age)
                elif key == "IC":
                    add("current_a", _count(text), "IC_count", age)
                elif key == "VL":
                    add("line_voltage_v", _count(text), "VL_count", age)
                elif key == "TD":
                    add("discharge_temp_c", _count(text), "TD_count", age)
                elif key == "TS":
                    add("suction_temp_c", _count(text), "TS_count", age)
                else:
                    unmapped.setdefault(key, []).append(text)      # e.g. X7: undocumented, ignored per the vendor, but kept
        return ParsedPayload(claims, unmapped)


# --------------------------------------------------------------------------- declarations: data, not code, as far as the contract allows

def resource_id(device_id: str) -> str:
    return RESOURCE_PREFIX + device_id.lower()


def resource_spec(device_id: str) -> ResourceSpec:
    telemetry, slow = 1800, 7200
    temperature = dict(canonical_unit="Cel", lo=-20, hi=150, max_ttl_seconds=telemetry)
    return ResourceSpec(resource_id(device_id), "hvac.compressor", f"Compressor monitor {device_id}", {
        "state": PropertySpec("enum", enum_values=STATES, max_ttl_seconds=telemetry),
        "alarm_cause": PropertySpec("enum", enum_values=ALARMS, max_ttl_seconds=telemetry),
        "power_w": PropertySpec("number", "W", lo=0, hi=255 * 25, max_ttl_seconds=telemetry),
        "power_pct_of_nameplate": PropertySpec("number", "%", lo=0, hi=255, max_ttl_seconds=telemetry),
        "current_a": PropertySpec("number", "A", lo=0, hi=100, max_ttl_seconds=telemetry),
        "line_voltage_v": PropertySpec("number", "V", lo=0, hi=300, max_ttl_seconds=telemetry),
        "discharge_temp_c": PropertySpec("number", **temperature),
        "suction_temp_c": PropertySpec("number", **temperature),
        "starts_total": PropertySpec("number", None, lo=0, max_ttl_seconds=slow),
        "nameplate_input_w": PropertySpec("number", "W", lo=0, hi=100_000, max_ttl_seconds=slow),
        "reset_reason": PropertySpec("enum", enum_values=RESETS, max_ttl_seconds=86_400),
    })


def mapping(schema_version: str, device_ids: Iterable[str], *, adapter_ref: str = ADAPTER_REF, source_id: str = SOURCE_ID,
            power_w_per_count: Fraction | int = 25, max_delivery_delay_seconds: int | None = MAX_DELIVERY_DELAY_SECONDS,
            pwr: str = "as_documented", revision: int = 1, valid_from: datetime | None = None,
            valid_until: datetime | None = None, omit: Iterable[str] = (),
            codes: Mapping[str, Mapping[str, Iterable[int]]] | None = None) -> SourceMapping:
    """What the fields of one firmware generation mean, for the named devices only (the allow-list).

    ``pwr``: "as_documented" (25 W per count for 1.x, 1 % of nameplate per count for 2.x), "watts" (2.x only: 1 W per count,
    the meaning found after the silent change; pair it with an adapter built with ``v2_power_property="power_w"``), or
    "unknown" (PWR is left out of the allow-list, so its claims are kept but authorise nothing).
    ``omit``: properties left out of the allow-list, e.g. because no independently measured frame can validate them yet
    (approval requires every target to be exercised); their claims are kept, stored as unauthorised.
    ``codes``: per device and enumerated property, which of the vendor's documented codes this mapping decodes (default: all of
    them).  Approval needs independent evidence, for each device, of every decoded code whose meaning can influence a
    consequential decision, so a mapping decodes only the codes its evidence covers; any other code is kept, stored as invalid
    (``code_not_in_table``).
    """
    if schema_version not in ("1", "2"):
        raise ValueError("this vendor document defines firmware generations 1 and 2")
    if pwr not in ("as_documented", "watts", "unknown") or (pwr == "watts" and schema_version != "2"):
        raise ValueError("pwr must be as_documented, unknown, or (for firmware 2.x) watts")
    per_device: dict[str, TargetSpec] = {
        **{prop: TargetSpec({}, codes={str(code): label for code, label in table.items()}) for prop, table in _TABLES.items()},
        "current_a": TargetSpec({"IC_count": (Fraction(1, 100), 0)}),                    # 10 mA per count
        "line_voltage_v": TargetSpec({"VL_count": (Fraction(1, 10), 0)}),               # 0.1 V per count
        "discharge_temp_c": TargetSpec({"TD_count": (Fraction(1, 2), -20)}),            # degC = count/2 - 20
        "suction_temp_c": TargetSpec({"TS_count": (Fraction(1, 2), -20)}),
        "starts_total": TargetSpec({"count": (1, 0)}),
    }
    uncorroborated = dict(requires_corroboration=True)                                  # see the module docstring (F2)
    if pwr == "as_documented" and schema_version == "1":
        per_device["power_w"] = TargetSpec({"PWR_count": (power_w_per_count, 0)}, **uncorroborated)     # 25 W per count
    elif pwr == "as_documented":
        per_device["power_pct_of_nameplate"] = TargetSpec({"PWR_count": (1, 0)}, **uncorroborated)      # 1 % of NP per count
    elif pwr == "watts":
        per_device["power_w"] = TargetSpec({"PWR_count": (1, 0)}, **uncorroborated)                     # 1 W per count
    if schema_version == "2":
        per_device["nameplate_input_w"] = TargetSpec({"W": (1, 0)})
    codes = {device: dict(per_prop) for device, per_prop in (codes or {}).items()}
    if not set(codes) <= set(device_ids) or any(not set(selected) <= set(_TABLES.get(prop, ())) for per_prop in codes.values()
                                                 for prop, selected in per_prop.items()):
        raise ValueError("codes may select only documented codes of the enumerated properties of the named devices")
    omit = set(omit)
    if not omit <= set(per_device):
        raise ValueError(f"cannot omit properties this generation does not define: {sorted(omit - set(per_device))}")
    def narrowed(device: str, prop: str, target: TargetSpec) -> TargetSpec:
        selected = codes.get(device, {}).get(prop)
        return target if selected is None else replace(target, codes={str(code): _TABLES[prop][code] for code in selected})
    targets = {(resource_id(device), prop): narrowed(device, prop, target)
               for device in device_ids for prop, target in per_device.items() if prop not in omit}
    return SourceMapping(source_id, schema_version, adapter_ref, targets, max_delivery_delay_seconds=max_delivery_delay_seconds,
                         revision=revision, valid_from=valid_from, valid_until=valid_until)
