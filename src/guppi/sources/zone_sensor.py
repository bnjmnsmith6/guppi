"""Known source S2: a battery zone sensor speaking a tiny CSV protocol.

    1790877600,upstairs,75.2,F

``epoch_s,zone,value,unit`` per line; epoch seconds; the unit travels with every reading and may be F or C.
The wire format has no version field, so ``declared_version`` is a constant: a silent change of meaning at
the device cannot be detected here (a documented limit, not something the adapter can fix).
"""
from __future__ import annotations

from datetime import datetime, timezone
from fractions import Fraction
from typing import Mapping

from guppi.kernel.contract import Claim, ParsedPayload


def _number_or_text(text: str):
    """An exact number if the text is one; otherwise the text itself, so the kernel can flag it rather than the adapter hiding it."""
    try:
        return Fraction(text)
    except (ValueError, ZeroDivisionError):
        return text


class ZoneSensorAdapter:
    def __init__(self, *, zones: Mapping[str, str], property: str = "temperature"):
        self.zones, self.property = dict(zones), property

    def declared_version(self, payload: bytes) -> str | None:
        return "1"

    def parse(self, payload: bytes) -> ParsedPayload:
        claims, unmapped = [], {}
        for n, line in enumerate(payload.decode("utf-8").splitlines()):
            if not line.strip():
                continue
            cols = [c.strip() for c in line.split(",")]
            if len(cols) < 4:
                raise ValueError(f"line {n}: expected epoch_s,zone,value,unit")
            epoch_s, zone, value, unit = cols[:4]
            if len(cols) > 4:
                unmapped[f"line{n}_extra"] = cols[4:]
            resource_id = self.zones.get(zone)
            if resource_id is None:
                unmapped[f"line{n}_unknown_zone"] = zone
                continue
            observed = None
            if epoch_s:
                try:
                    observed = datetime.fromtimestamp(int(epoch_s), tz=timezone.utc)
                except (ValueError, OverflowError, OSError):
                    observed = None                       # unusable time: the kernel records the claim as invalid, keeping the raw text
            claims.append(Claim(resource_id, self.property, _number_or_text(value), unit or None, observed, epoch_s or None))
        return ParsedPayload(claims, unmapped)
