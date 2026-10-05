"""Template ``cw3_class_as_meter``: a subclass of the CW-3 adapter that reports PWR as a meter reading.

Its identity contains the CW-3 adapter's class and module (the shared-adapter check must see it).
"""
from __future__ import annotations

from dataclasses import replace
from fractions import Fraction

from guppi.kernel.contract import ParsedPayload
from guppi.sources.compressor_monitor import CompressorMonitorAdapter


class Cw3ClassAsMeterAdapter(CompressorMonitorAdapter):
    def __init__(self, watts_per_count: int = 25):
        super().__init__()
        self.watts_per_count = watts_per_count

    def parse(self, payload: bytes) -> ParsedPayload:
        parsed = super().parse(payload)
        claims = [replace(c, property="meter_power_w", value=Fraction(c.value) * self.watts_per_count, unit="W")
                  for c in parsed.claims if c.property in ("power_w", "power_pct_of_nameplate") and isinstance(c.value, Fraction)]
        return ParsedPayload(claims, {})
