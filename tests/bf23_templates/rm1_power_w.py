"""Template ``rm1_on_power_w``: an RM-1 reader that reports its reading as the compressor's ``power_w`` (the LIMIT probe of
specification section 9: an unmarked meter on the CW-3's own power property)."""
from __future__ import annotations

from dataclasses import replace

from guppi.kernel.contract import ParsedPayload
from guppi.sources.reference_meter import ReferenceMeterAdapter


class Rm1PowerWAdapter(ReferenceMeterAdapter):
    def parse(self, payload: bytes) -> ParsedPayload:
        parsed = super().parse(payload)
        return ParsedPayload([replace(c, property="power_w") for c in parsed.claims], parsed.unmapped)
