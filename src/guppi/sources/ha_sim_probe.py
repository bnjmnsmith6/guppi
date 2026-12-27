"""Simulated device telemetry (the *probe* feed): a separate path that reads the device itself, not the hub's state machine.

    lamp:  {"fw": "1", "ts": "2026-10-12T10:00:00.250000+00:00", "on": true}
    tv:    {"fw": "1", "ts": "2026-10-12T10:00:00.250000+00:00", "power": "on", "input": "hdmi_2"}

In the simulation it stands for something like a plug's power draw or the TV's own state beacon.  Whether a real household has
such a feed for a device is a live-integration question; here it is independent only in the simulator's causal model (design 5.2).
"""
from __future__ import annotations

from guppi.kernel.contract import Claim, ParsedPayload

from ._wire import parse_iso8601, strict_json_loads, to_jsonable

_CONSUMED = {"fw", "ts", "on", "power", "input"}


class ProbeAdapter:
    def __init__(self, *, kind: str, resource_id: str, properties: dict[str, str]):
        kind = str.__str__(kind) if isinstance(kind, str) else kind     # judged by its real characters, stored plain
        if not isinstance(kind, str) or kind not in ("lamp", "tv"):
            raise ValueError(f"unknown kind {kind!r}")
        self.kind, self.resource_id, self.properties = kind, resource_id, dict(properties)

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
        keys = (("on", "power"),) if self.kind == "lamp" else (("power", "power"), ("input", "input"))
        claims = [Claim(self.resource_id, self.properties[prop], doc[key], None, observed, raw_ts) for key, prop in keys if key in doc]
        return ParsedPayload(claims, to_jsonable({k: v for k, v in doc.items() if k not in _CONSUMED}))
