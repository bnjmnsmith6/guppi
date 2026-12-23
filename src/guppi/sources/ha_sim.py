"""Simulated Home Assistant state reports (the *hub's* view), one entity per source.

    {"entity_id": "light.living_room_lamp", "state": "on", "attributes": {"assumed_state": false},
     "last_reported": "2026-10-12T10:00:00.123456+00:00", "context": {...}}

The event time is ``last_reported`` (``last_changed`` would make repeated reports look like one).  A reply that has no ``state``
(an error body such as "Entity not found") parses to zero claims: it is interpreted and changes nothing.  Anything else in the body,
including a payload's claims about its own provenance, is reported as an unmapped field and never promoted.
"""
from __future__ import annotations

from guppi.kernel.contract import Claim, ParsedPayload

from ._wire import parse_iso8601, strict_json_loads, to_jsonable

SCHEMA_VERSION = "ha-state-1"
_CONSUMED = {"entity_id", "state", "last_reported", "attributes"}


def _text(value):
    """The plain text of a str (or str subclass), judged by its real characters rather than a subclass's equality."""
    return str.__str__(value) if isinstance(value, str) else value


def _same_entity(reported, configured) -> bool:
    if isinstance(reported, str) and isinstance(configured, str):
        return str.__str__(reported) == str.__str__(configured)
    return reported == configured


class HaStateAdapter:
    """``kind`` is 'lamp' (boolean power), 'tv' (power plus the selected source) or 'lock' (the state, read only)."""

    def __init__(self, *, kind: str, entity_id: str, resource_id: str, properties: dict[str, str]):
        kind = _text(kind)                                   # a str subclass cannot pose as a known kind
        if not isinstance(kind, str) or kind not in ("lamp", "tv", "lock"):
            raise ValueError(f"unknown kind {kind!r}")
        self.kind, self.entity_id, self.resource_id, self.properties = kind, entity_id, resource_id, dict(properties)

    def declared_version(self, payload: bytes) -> str | None:
        try:
            doc = strict_json_loads(payload)
        except Exception:
            return None
        return SCHEMA_VERSION if isinstance(doc, dict) else None

    def parse(self, payload: bytes) -> ParsedPayload:
        try:
            return self._parse(payload)
        except RecursionError:
            raise ValueError("JSON nested too deeply") from None     # malformed, refused like any other malformed document

    def _parse(self, payload: bytes) -> ParsedPayload:
        doc = strict_json_loads(payload)
        if not isinstance(doc, dict):
            raise ValueError("expected a JSON object")
        if "state" not in doc:
            return ParsedPayload([], to_jsonable(doc))
        if not _same_entity(doc.get("entity_id"), self.entity_id):
            raise ValueError("a report for a different entity reached this source")
        stamp = doc.get("last_reported")
        raw_ts = stamp if isinstance(stamp, str) else None
        observed = parse_iso8601(raw_ts) if raw_ts is not None else None
        attrs = doc.get("attributes") if isinstance(doc.get("attributes"), dict) else {}
        state = doc["state"]
        claims: list[Claim] = []

        def claim(prop_key: str, value) -> None:
            claims.append(Claim(self.resource_id, self.properties[prop_key], value, None, observed, raw_ts))

        if self.kind == "lamp":
            if not isinstance(state, str):                   # e.g. JSON true: never read as on/off
                claim("power", f"<non-text state: {type(state).__name__}>")
            else:
                claim("power", True if state == "on" else False if state == "off" else state)
        elif self.kind == "tv":
            claim("power", state)
            if isinstance(attrs.get("source"), str):
                claim("input", attrs["source"])
        else:
            claim("state", state)
        extra = {k: v for k, v in attrs.items() if k not in ("assumed_state", "source")}
        unmapped = {k: v for k, v in doc.items() if k not in _CONSUMED}
        if extra:
            unmapped["attributes"] = extra
        return ParsedPayload(claims, to_jsonable(unmapped))
