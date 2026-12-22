"""R0 verifier: sent_at must be ASCII digits only (spec 3.3: sent_at is YYYY-MM-DDTHH:MM:SS.ffffffZ).

Synthetic data only; offline.  SENT_AT_RE used \\d without re.ASCII, and \\d matches every Unicode decimal digit, so a signed
body whose sent_at used e.g. Arabic-Indic digits (U+0660..U+0669) or Devanagari digits (U+0966..U+096F) passed the shape check
and strptime read it as the same instant, instead of being dropped as TYPES.  dates.py already requires ASCII for trial_end.
"""
from __future__ import annotations

import json

import pytest

from guppi.r0 import verify as V
from test_r0_verify import FIELDS, T0, check  # shared helpers

ASCII = "2026-11-18T19:29:59.000000Z"
# (field name, start index, length) of each digit run in the fixed sent_at layout
RUNS = [("year", 0, 4), ("month", 5, 2), ("day", 8, 2), ("hour", 11, 2), ("minute", 14, 2), ("second", 17, 2),
        ("microsecond", 20, 6)]
SCRIPTS = {"arabic_indic": 0x0660, "devanagari": 0x0966, "fullwidth": 0xFF10, "extended_arabic_indic": 0x06F0}


def _swap(text: str, start: int, length: int, base: int) -> str:
    run = "".join(chr(base + int(c)) for c in text[start:start + length])
    return text[:start] + run + text[start + length:]


def _raw(sent_at: str) -> bytes:
    d = dict(FIELDS)
    d["sent_at"] = sent_at
    return json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


CASES = [(field, script) for field, _, _ in RUNS for script in SCRIPTS]


@pytest.mark.parametrize("field,script", CASES, ids=[f"{f}-{s}" for f, s in CASES])
def test_non_ascii_digits_in_sent_at_are_dropped_as_types(field, script):
    start, length = next((s, n) for f, s, n in RUNS if f == field)
    sent_at = _swap(ASCII, start, length, SCRIPTS[script])
    assert sent_at != ASCII
    v = check(_raw(sent_at))
    assert not v.accepted
    assert v.reason == "TYPES"


@pytest.mark.parametrize("field,script", CASES, ids=[f"{f}-{s}" for f, s in CASES])
def test_non_ascii_digits_do_not_match_the_sent_at_shape(field, script):
    start, length = next((s, n) for f, s, n in RUNS if f == field)
    assert V.SENT_AT_RE.fullmatch(_swap(ASCII, start, length, SCRIPTS[script])) is None


def test_one_non_ascii_digit_anywhere_is_dropped_as_types():
    for i, ch in enumerate(ASCII):
        if ch.isdigit():
            sent_at = ASCII[:i] + chr(0x0660 + int(ch)) + ASCII[i + 1:]
            v = check(_raw(sent_at))
            assert (v.accepted, v.reason) == (False, "TYPES"), (i, sent_at)


def test_valid_ascii_sent_at_is_still_accepted():
    v = check(_raw(ASCII))
    assert v.accepted and v.reason is None
    assert v.reading.sent_at == T0.replace(minute=29, second=59)
    assert T0.minute == 30
    assert V.SENT_AT_RE.fullmatch(ASCII) is not None


@pytest.mark.parametrize("sent_at", ["2026-11-18T19:29:59.00000Z", "2026-11-18T19:29:59.0000000Z",
                                     "2026-11-18 19:29:59.000000Z", "2026-11-18T19:29:59.000000",
                                     "2026-11-18T19:29:59.000000Z\n", " 2026-11-18T19:29:59.000000Z",
                                     "2026-13-18T19:29:59.000000Z", "+026-11-18T19:29:59.000000Z",
                                     "2026-11-18T19:29:59.000000z", "2026-11-18t19:29:59.000000Z",
                                     "abcd-11-18T19:29:59.000000Z"])
def test_other_malformed_ascii_sent_at_is_still_types(sent_at):
    v = check(_raw(sent_at))
    assert (v.accepted, v.reason) == (False, "TYPES")
