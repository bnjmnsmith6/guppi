"""Template ``rm1_cw3_helpers``: an RM-1 parser that imports helpers from the CW-3 adapter's module.

It reads RM-1 payloads exactly as the RM-1 adapter does, but builds resource ids with the CW-3 module's helper, so code is
shared between the two instruments' adapters (the import scan must see it).
"""
from __future__ import annotations

from datetime import timezone
from fractions import Fraction

from guppi.kernel.contract import Claim, ParsedPayload
from guppi.sources._wire import parse_iso8601, strict_json_loads
from guppi.sources.compressor_monitor import resource_id


class Rm1Cw3HelpersAdapter:
    def __init__(self, compressor_by_meter: dict[str, str]):
        self.compressor_by_meter = dict(sorted(compressor_by_meter.items()))

    def declared_version(self, payload: bytes) -> str | None:
        try:
            return str(int(strict_json_loads(payload)["fw"].split(".")[0]))
        except Exception:
            return None

    def parse(self, payload: bytes) -> ParsedPayload:
        body = strict_json_loads(payload)
        if body.get("win") != 60:
            raise ValueError("window")
        end = parse_iso8601(body["end"]).astimezone(timezone.utc)
        resource = resource_id(self.compressor_by_meter[body["dev"]])
        return ParsedPayload([Claim(resource, "meter_power_w", Fraction(body["pw"]), "W", end, body["end"])],
                             {"dev": body["dev"], "fw": body["fw"], "boot": body["boot"], "seq": body["seq"]})
