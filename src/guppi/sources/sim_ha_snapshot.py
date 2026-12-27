"""DI-1 / M1 (offline awareness): one entity report from a synthetic snapshot -> claims for exactly the properties its mapping
names.  Unlike ``ha_sim.HaStateAdapter(kind="tv")`` there is no built-in "state means power" rule: a Cast media entity mapped
to ``media_state`` can only ever produce a ``media_state`` claim.

The payload is one surviving ``states`` entry of a validated snapshot, re-encoded as JSON by replay.  A report whose
``assumed_state`` flag does not match this source (or is not a boolean) is refused, so an optimistic report can never land on a
measured source.  Anything else in the body is reported as unmapped and never promoted.
"""
from __future__ import annotations

import re
from fractions import Fraction
from typing import Mapping

from guppi.kernel.contract import Claim, ParsedPayload

from ._wire import parse_iso8601, strict_json_loads, to_jsonable

SCHEMA_VERSION = "sim-ha-snapshot-entity-1"
KINDS = ("text", "boolean", "number")
_DECIMAL = re.compile(r"-?[0-9]+(\.[0-9]+)?")
_CONSUMED = {"entity_id", "state", "last_reported", "attributes"}


class SnapshotEntityAdapter:
    """``emits`` maps (resource id, property) to (kind, unit): kind is 'text', 'boolean' ('on'/'off') or 'number' (exact decimal)."""

    def __init__(self, *, entity_id: str, emits: Mapping[tuple[str, str], tuple[str, str | None]], assumed: bool = False):
        if not isinstance(entity_id, str) or not entity_id or not emits or not isinstance(assumed, bool):
            raise ValueError("an entity id, at least one target and a boolean 'assumed' are required")
        checked = {}
        for target, (kind, unit) in emits.items():
            resource_id, prop = target
            kind = str.__str__(kind) if isinstance(kind, str) else kind     # judged by its real characters, stored plain
            if not isinstance(kind, str) or kind not in KINDS or not resource_id or not prop:
                raise ValueError("each target needs a resource, a property and a known kind")
            checked[target] = (kind, unit)
        self.entity_id, self.assumed, self.emits = entity_id, assumed, checked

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
        reported = doc.get("entity_id")
        if isinstance(reported, str) and isinstance(self.entity_id, str):
            same_entity = str.__str__(reported) == str.__str__(self.entity_id)     # real characters, not a subclass's equality
        else:
            same_entity = reported == self.entity_id
        if not same_entity:
            raise ValueError("a report for a different entity reached this source")
        if "attributes" in doc and not isinstance(doc["attributes"], dict):
            raise ValueError("attributes must be an object when present")     # malformed is never read as 'not assumed'
        attrs = doc.get("attributes", {})
        flag = attrs.get("assumed_state", False)
        if not isinstance(flag, bool) or flag is not self.assumed:
            raise ValueError("the report's assumed_state does not match this source")
        extra = {k: v for k, v in attrs.items() if k != "assumed_state"}
        unmapped = {k: v for k, v in doc.items() if k not in _CONSUMED}
        if extra:
            unmapped["attributes"] = extra
        if "state" not in doc:
            return ParsedPayload([], to_jsonable(unmapped))
        stamp = doc.get("last_reported")
        raw_ts = stamp if isinstance(stamp, str) else None
        observed = parse_iso8601(raw_ts) if raw_ts is not None else None
        state = doc["state"]
        claims = [Claim(resource_id, prop, _value(kind, state), unit, observed, raw_ts)
                  for (resource_id, prop), (kind, unit) in sorted(self.emits.items())]
        return ParsedPayload(claims, to_jsonable(unmapped))


def _value(kind: str, state):
    if not isinstance(state, str):
        return f"<non-text state: {type(state).__name__}>"     # never read as a value; the kernel refuses it as invalid
    if kind == "boolean":
        return True if state == "on" else False if state == "off" else state
    if kind == "number" and _DECIMAL.fullmatch(state):
        return Fraction(state)
    return state                       # anything else is passed as reported, for the kernel to validate or refuse
