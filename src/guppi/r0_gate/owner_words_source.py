"""Single source for `owner_words_source` validation.

Imported by tools/r0_gate_exception.py and available to src/. This module is
pure string/date checking: no file I/O and no json.loads (the Device Intelligence
package surface forbids those).
"""
from __future__ import annotations

import hashlib
import re
from datetime import date, datetime

from guppi.device_intelligence.textscan import HIDDEN_CHARS, is_secret_shaped

# The owner's real TV object id, as (length, first 12 hex digits of sha256) of its squashed form.
DENIED_ID_HASHES = ((10, "2d5cca4c6870"),)

_IP = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
_ENTITY = re.compile(r"media_player\.")

# Exactly one of two anchored forms (date and 24-hour time in America/Chicago):
#   "Ben, directly in <channel>, YYYY-MM-DD HH:MM CT"
#   "Ben's words relayed by <agent>, YYYY-MM-DD HH:MM CT"
_NAME = r"(?P<name>[A-Za-z0-9](?:[A-Za-z0-9'()./-]| (?! ))*[A-Za-z0-9')])"
_STAMP = r"(?P<day>\d{4}-\d{2}-\d{2}) (?P<hh>\d{2}):(?P<mm>\d{2}) CT"
SOURCE_FORMS = (
    re.compile(r"Ben, directly in " + _NAME + r", " + _STAMP),
    re.compile(r"Ben's words relayed by " + _NAME + r", " + _STAMP),
)
SOURCE_NAME_MIN = 2
SOURCE_NAME_MAX = 80
_SOURCE_BANNED_WORDS = re.compile(r"\b(directly|relayed|not|never)\b", re.IGNORECASE)


def check_plain_ascii(text: str, field: str, *, error=ValueError) -> None:
    """Printable ASCII only: refuses hidden characters, look-alikes and control characters."""
    if HIDDEN_CHARS.search(text):
        raise error(f"{field} contains a hidden character")
    if any(not (0x20 <= ord(ch) <= 0x7E) for ch in text):
        raise error(f"{field} must be printable ASCII (no look-alike, accented or control characters)")


def parse_iso_date(value: object, field: str, *, error=ValueError) -> date:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise error(f"{field} must be YYYY-MM-DD")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise error(f"{field} is not a real calendar date") from exc


def holds_denied_id(text: str, hashes=None) -> bool:
    items = DENIED_ID_HASHES if hashes is None else hashes
    squashed = re.sub(r"[^a-z0-9]", "", text.lower())
    for length, prefix in items:
        for i in range(len(squashed) - length + 1):
            if hashlib.sha256(squashed[i:i + length].encode()).hexdigest()[:12] == prefix:
                return True
    return False


def check_owner_words_source(source: object, recorded: date, *, error=ValueError, denied_hashes=None) -> str:
    if not isinstance(source, str):
        raise error("owner_words_source must be text")
    if not isinstance(recorded, date) or isinstance(recorded, datetime):
        raise error("recorded_on must be a calendar date")
    # Compare against the plain date with its real year/month/day: a date subclass can override comparison and subtraction.
    recorded = date(date.year.__get__(recorded), date.month.__get__(recorded), date.day.__get__(recorded))
    check_plain_ascii(source, "owner_words_source", error=error)
    match = next((m for m in (form.fullmatch(source) for form in SOURCE_FORMS) if m), None)
    if not match:
        raise error('owner_words_source must read exactly "Ben, directly in <channel>, YYYY-MM-DD HH:MM CT" '
                    'or "Ben\'s words relayed by <agent>, YYYY-MM-DD HH:MM CT"')
    if not (SOURCE_NAME_MIN <= len(match["name"]) <= SOURCE_NAME_MAX):
        raise error(f"owner_words_source channel or agent must be {SOURCE_NAME_MIN} to {SOURCE_NAME_MAX} characters")
    if _SOURCE_BANNED_WORDS.search(match["name"]):
        raise error("owner_words_source channel or agent must not say directly, relayed, not or never")
    if _IP.search(source) or is_secret_shaped(source) or _ENTITY.search(source) or holds_denied_id(source, hashes=denied_hashes):
        raise error("owner_words_source must not contain an IP address, an entity id or a secret")
    said_on = parse_iso_date(match["day"], "owner_words_source date", error=error)
    if not (int(match["hh"]) < 24 and int(match["mm"]) < 60):
        raise error("owner_words_source time is not a real HH:MM")
    if said_on > recorded:
        raise error("owner_words_source date must not be later than recorded_on")
    if (recorded - said_on).days > 1:
        raise error("owner_words_source date must be recorded_on or the day before (no reused old quote)")
    return source
