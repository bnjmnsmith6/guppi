"""Known source S1: a JSON thermostat.

    {"device": "tstat-up", "fw": "1", "ts": "2026-10-01T18:00:00Z", "temp_c": 24.5, "setpoint_c": 22.0, "fan_on": false}

ISO-8601 timestamps, degrees Celsius, up to three claims per message.  Any other key is reported as an
*unmapped* field: preserved in the ledger, never promoted to a property.
"""
from __future__ import annotations

from guppi.kernel.contract import Claim, ParsedPayload

from ._wire import parse_iso8601, strict_json_loads, to_jsonable

_CONSUMED = {"device", "fw", "ts", "temp_c", "setpoint_c", "fan_on"}


class ThermostatAdapter:
    def __init__(self, *, resource_id: str, temperature: str = "temperature", setpoint: str = "setpoint",
                 fan_on: str = "fan_on", unit: str = "Cel"):
        self.resource_id, self.temperature, self.setpoint, self.fan_on, self.unit = resource_id, temperature, setpoint, fan_on, unit

    def declared_version(self, payload: bytes) -> str | None:
        try:
            doc = strict_json_loads(payload)
        except Exception:
            return None
        fw = doc.get("fw") if isinstance(doc, dict) else None
        return fw if isinstance(fw, str) else None

    def parse(self, payload: bytes) -> ParsedPayload:
        try:
            return self._parse(payload)
        except RecursionError:
            raise ValueError("JSON nested too deeply") from None     # malformed, refused like any other malformed document

    def _parse(self, payload: bytes) -> ParsedPayload:
        doc = strict_json_loads(payload)
        if not isinstance(doc, dict):
            raise ValueError("expected a JSON object")
        ts = doc.get("ts")
        raw_ts = ts if isinstance(ts, str) else None
        observed = parse_iso8601(raw_ts) if raw_ts is not None else None
        claims = [
            Claim(self.resource_id, prop, doc[key], unit, observed, raw_ts)
            for key, prop, unit in (("temp_c", self.temperature, self.unit), ("setpoint_c", self.setpoint, self.unit), ("fan_on", self.fan_on, None))
            if key in doc
        ]
        return ParsedPayload(claims, to_jsonable({k: v for k, v in doc.items() if k not in _CONSUMED}))
