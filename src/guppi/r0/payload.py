"""Kernel Adapter: an inbox row (JSON bytes) to a media_state claim.  Stateless."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone

from guppi.kernel.contract import Claim, ParsedPayload

from .exception_check import PROPERTY, RESOURCE

SCHEMA = "r0.v1"
KNOWN_STATES = frozenset({"playing", "paused", "idle", "buffering"})
NO_VALUE = frozenset({"unavailable", "unknown", "none"})
_SHAPE = re.compile(r"^[a-z_]{1,32}$")


# Exactly YYYY-MM-DDTHH:MM:SS[.f{1,6}]Z in ASCII digits and an uppercase Z (the forms strptime read before), as
# dates.parse_trial_end requires ASCII.  strptime alone also reads Unicode decimal digits in the year, a lowercase z,
# and unpadded fields.
_UTC_Z = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z", re.ASCII)


def parse_utc(text: str) -> datetime:
    if isinstance(text, str) and _UTC_Z.fullmatch(text) is None:
        raise ValueError(f"not a UTC timestamp: {text!r}")
    for fmt in ("%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%dT%H:%M:%SZ"):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    raise ValueError(f"not a UTC timestamp: {text!r}")


def well_shaped(state: object) -> bool:
    return isinstance(state, str) and _SHAPE.fullmatch(state) is not None


def normalize_state(state: str) -> str | None:
    """Return the stored state, or None if the row must not be ingested (no value)."""
    if not well_shaped(state) or state in NO_VALUE:
        return None
    return state if state in KNOWN_STATES else "other"


@dataclass(frozen=True)
class InboxParser:
    """Operator-installed adapter for r0.ha_tv_readonly inbox rows.  No I/O, no trust decisions."""

    def declared_version(self, payload: bytes) -> str | None:
        try:
            doc = json.loads(payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError):
            return None
        if not isinstance(doc, dict):
            return None
        return doc.get("schema") or SCHEMA

    def parse(self, payload: bytes) -> ParsedPayload:
        try:
            doc = json.loads(payload.decode("utf-8"))
        except RecursionError:  # deeply nested JSON is malformed, like any other unreadable payload
            raise ValueError("payload is nested too deeply") from None
        if not isinstance(doc, dict):
            raise ValueError("payload must be a JSON object")
        received = parse_utc(doc["received_at"])
        state = normalize_state(doc.get("state"))
        if state is None:
            raw = doc.get("state")
            if raw not in NO_VALUE:
                return ParsedPayload(claims=())
            # A no-value state is stored as a claim the mapping cannot decode, so
            # the kernel marks LATEST_INVALID and the previous value ends (MF3).
            return ParsedPayload(
                claims=(Claim(RESOURCE, PROPERTY, raw, observed_at=received, observed_at_raw=doc["received_at"]),)
            )
        return ParsedPayload(
            claims=(Claim(RESOURCE, PROPERTY, state, observed_at=received, observed_at_raw=doc["received_at"]),)
        )
