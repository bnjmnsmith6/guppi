"""Template ``cw3_as_meter``: a separately written CW-3 frame parser that reports PWR as a meter reading.

It shares no code with ``guppi.sources.compressor_monitor``: its own CRC, its own frame grammar.  It reports
``meter_power_w`` = PWR x the configured watts per count, at each sample's instant, on the compressor the frame's ID names.
A meter source fed by it is an echo of the CW-3 with a different adapter (the shared-adapter checks cannot see it; the value
checks and timing rules must).
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from fractions import Fraction

from guppi.kernel.contract import Claim, ParsedPayload

_EPOCH = datetime(2016, 7, 1, tzinfo=timezone.utc)


def _crc(data: bytes) -> int:
    value = 0xFFFF
    for byte in data:
        value ^= byte << 8
        for _ in range(8):
            value = ((value << 1) ^ 0x1021) & 0xFFFF if value & 0x8000 else (value << 1) & 0xFFFF
    return value


class Cw3AsMeterAdapter:
    def __init__(self, watts_per_count: int = 25):
        self.watts_per_count = watts_per_count

    def declared_version(self, payload: bytes) -> str | None:
        found = re.search(rb"\|FV=(\d{1,6})\|", payload)
        return str(int(found.group(1)) // 10000) if found else None

    def parse(self, payload: bytes) -> ParsedPayload:
        body = payload.rstrip(b"\r\n")
        cut = body.rfind(b"|CK=")
        if cut < 0 or _crc(body[:cut + 1]) != int(body[cut + 4:], 16):
            raise ValueError("bad frame")
        fields = body[:cut].decode("ascii").split("|")
        header = dict(f.split("=", 1) for f in fields[2:] if not f.startswith("@"))
        tb = _EPOCH + timedelta(seconds=int(header["TB"], 16))
        resource = "hvac.compressor." + header["ID"].lower()
        claims = []
        for item in (f for f in fields[2:] if f.startswith("@")):
            age, _, rest = item[1:].partition(":")
            values = dict(pair.split("=", 1) for pair in rest.split(","))
            if "PWR" in values and values["PWR"] != "255":
                when = tb - timedelta(seconds=5 * int(age))
                claims.append(Claim(resource, "meter_power_w", Fraction(int(values["PWR"]) * self.watts_per_count), "W", when,
                                    when.isoformat()))
        return ParsedPayload(claims, {})
