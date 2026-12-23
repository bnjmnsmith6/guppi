"""B-F2-3's reference: the RM-1 synthetic revenue meter (docs/experiments/02-b-f2-3-specification.md, section 3.2).

A synthetic instrument, declared for the experiment.  It stands for no real product, and nothing here is a vendor specification.

* **Wire format.** One strict JSON object per payload:
  ``{"model":"RM-1","dev":"RM-nnnnn","fw":"1.2.0","boot":n,"seq":n,"end":"<ISO-8601 UTC>","win":60,"pw":<integer W>}``.
* **Meaning.** ``pw`` is the mean real power of the metered feed over the ``win`` = 60 s window that ends at ``end`` on the
  meter's clock, rounded to whole watts.  The window is part of the meaning, so the adapter refuses any other ``win``: the
  payload is then quarantined (an adapter error), never reinterpreted.
* **Schema version.** The firmware's major number, as the CW-3 does.
* **What it writes.** ``meter_power_w`` [W] only, on the compressor resource it is configured for.  It never writes a CW-3
  property.  Its mapping marks it ``requires_corroboration``: in this experiment the meter's meaning is no more trusted than
  the CW-3's, so its answers are never actionable on their own (defence in depth).  ``dev``, ``fw``, ``boot`` and ``seq`` are
  kept in the interpretation's unmapped data, so the experiment adds no other target.
* **Which resource.** The adapter is configured with the meter devices it serves and the resource each one meters.  That
  configuration is part of the adapter's fingerprint, so routing a meter to another resource is a different adapter.

Pure function of the payload bytes.  No state between payloads, no knowledge of the receiver's clock.
"""
from __future__ import annotations

import re
from datetime import timezone
from fractions import Fraction
from typing import Iterable, Mapping

from guppi.kernel.contract import Claim, ParsedPayload, PropertySpec, SourceMapping, TargetSpec

from ._wire import parse_iso8601, strict_json_loads

MODEL = "RM-1"
ADAPTER_REF = "rm1@1"
WINDOW_S = 60
POWER = "meter_power_w"
_DEVICE = re.compile(r"RM-[0-9]{5}")
_FIRMWARE = re.compile(r"([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})")


def _whole(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")
    return value


class ReferenceMeterAdapter:
    """RM-1 payloads, for the meter devices this instance is configured with (device -> metered resource)."""

    def __init__(self, resource_by_device: Mapping[str, str]):
        if not resource_by_device or not all(isinstance(d, str) and _DEVICE.fullmatch(d) and isinstance(r, str) and r
                                             for d, r in resource_by_device.items()):
            raise ValueError("resource_by_device maps RM-1 device ids (RM-nnnnn) to resource ids")
        self.resource_by_device = dict(sorted(resource_by_device.items()))

    def declared_version(self, payload: bytes) -> str | None:
        try:
            found = _FIRMWARE.fullmatch(strict_json_loads(payload).get("fw", ""))
        except Exception:
            return None
        return str(int(found.group(1))) if found else None

    def parse(self, payload: bytes) -> ParsedPayload:
        body = strict_json_loads(payload)
        if not isinstance(body, dict) or body.get("model") != MODEL:
            raise ValueError("not an RM-1 payload")
        expected = {"model", "dev", "fw", "boot", "seq", "end", "win", "pw"}
        if set(body) != expected:
            raise ValueError(f"RM-1 payload keys must be exactly {sorted(expected)}")
        device = body["dev"]
        if not isinstance(device, str) or device not in self.resource_by_device:
            raise ValueError(f"meter {device!r} is not configured for this adapter")
        if not isinstance(body["fw"], str) or not _FIRMWARE.fullmatch(body["fw"]):
            raise ValueError("fw must be major.minor.patch")
        if _whole(body["win"], "win") != WINDOW_S:
            raise ValueError(f"window {body['win']} s: this meaning is defined for {WINDOW_S} s windows only")
        boot, seq, watts = _whole(body["boot"], "boot"), _whole(body["seq"], "seq"), _whole(body["pw"], "pw")
        text = body["end"]
        end = parse_iso8601(text) if isinstance(text, str) else None
        if end is None:
            raise ValueError("end must be an ISO-8601 time")
        if end.tzinfo is not None:
            try:
                end = end.astimezone(timezone.utc)
            except OverflowError:
                pass        # the same instant, whose UTC wall time lies outside years 1..9999: keep it with its offset
                            # (the kernel reads the instant from the offset; it is not an adapter error)
        resource = self.resource_by_device[device]
        return ParsedPayload([Claim(resource, POWER, Fraction(watts), "W", end, text)],
                             {"dev": device, "fw": body["fw"], "boot": boot, "seq": seq})


def properties() -> dict[str, PropertySpec]:
    """The property a compressor resource needs in a world that has a reference meter (registered with it: a registered
    resource cannot gain properties later)."""
    return {POWER: PropertySpec("number", "W", lo=0, hi=20_000, max_ttl_seconds=600)}


def mapping(source_id: str, resources: Iterable[str], *, schema_version: str = "1", adapter_ref: str = ADAPTER_REF,
            revision: int = 1) -> SourceMapping:
    """What an RM-1 meter's reading means: whole watts, marked ``requires_corroboration``."""
    targets = {(resource, POWER): TargetSpec({"W": (Fraction(1), Fraction(0))}, requires_corroboration=True)
               for resource in resources}
    return SourceMapping(source_id, schema_version, adapter_ref, targets, revision=revision)
