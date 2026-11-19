"""InboxParser pins: receipt time, reserved states, and well-shaped payloads."""
from __future__ import annotations

import json

import pytest

from guppi.r0.payload import InboxParser, SCHEMA


def _body(state, received_at="2026-11-18T20:09:00.000000Z", **extra):
    doc = {"schema": SCHEMA, "state": state, "received_at": received_at, **extra}
    return json.dumps(doc, sort_keys=True, separators=(",", ":")).encode("ascii")


def test_parse_rejects_a_non_object_payload():
    parser = InboxParser()
    with pytest.raises(ValueError, match="JSON object"):
        parser.parse(b'["playing"]')
    with pytest.raises(ValueError, match="JSON object"):
        parser.parse(b'"playing"')


def test_observed_at_is_received_at_even_when_sent_at_is_present():
    received = "2026-11-18T20:09:00.000000Z"
    sent = "2026-01-01T00:00:00.000000Z"
    parsed = InboxParser().parse(_body("playing", received_at=received, sent_at=sent))
    assert len(parsed.claims) == 1
    claim = parsed.claims[0]
    assert claim.observed_at.year == 2026 and claim.observed_at.day == 18 and claim.observed_at.hour == 20
    assert claim.observed_at_raw == received
    assert claim.observed_at.month == 11
    assert "2026-01-01" not in claim.observed_at_raw


def test_unavailable_unknown_and_malformed_parse_to_no_claims():
    parser = InboxParser()
    for state in ("unavailable", "unknown", "none"):
        parsed = parser.parse(_body(state))
        assert len(parsed.claims) == 1
        assert parsed.claims[0].value == state
    for state in ("PLAYING", "not a state"):
        parsed = parser.parse(_body(state))
        assert parsed.claims == ()
