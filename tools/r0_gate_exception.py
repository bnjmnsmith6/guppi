#!/usr/bin/env python3
"""Checker and CLI for a scoped `owner_exceptions` entry in the DI enrollment gate (spec 4.3).

This module validates an entry if one exists, and it passes when none exists.  It never
writes an owner entry.  `render` prints the exact file a dry run would write; there is
no `apply`.  The checker does not close the gate and does not count toward `gate_may_close`.
CI validates the live gate file against the real America/Chicago date.  Unit tests inject
the clock; they do not read the wall clock.

Lives under tools/, not in the Device Intelligence package: the package's static surface
forbids json.loads and file I/O (PS-5 / PS-6).
"""
from __future__ import annotations

import sys
from pathlib import Path as _Path

_SRC = _Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

import argparse
import hashlib
import json
import re
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from guppi.device_intelligence.textscan import HIDDEN_CHARS, is_secret_shaped

CHICAGO = ZoneInfo("America/Chicago")
GATE_ID = "DI-ENROLL-GATE-1"
EXCEPTION_ID = "R0-TV"
SOURCE_ID = "r0.ha_tv_readonly"
RESOURCE = "tv_media"
PROPERTY = "media_state"
MODE = "read-only"
KERNEL_DB_PATH = "~/guppi-r0/trial-<START_DATE>/r0-kernel.sqlite"
# Unsourced typo guard, not a trial length. The 14-day trial (spec C6) plus any
# setup lead time is an owner choice, not decided in this module. 45 is kept
# until the owner sets a lead time; it is not in the spec.
HARD_CAP_DAYS = 45
CLI_COMMANDS = ("validate", "render")
OWNER_WORDS_MIN = 40
OWNER_WORDS_MAX = 500
REQUIRED_KEYS = (
    "exception_id",
    "gate",
    "recorded_on",
    "owner_words",
    "owner_words_source",
    "source_id",
    "resource",
    "property",
    "di_enrolled",
    "mode",
    "consumer",
    "never_actionable",
    "kernel_db",
    "trial_end",
    "expires_on",
)
_IP = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
_ENTITY = re.compile(r"media_player\.")
# Any domain.object id (light.kitchen_lamp), and any bare snake_case word (an object id such as example_tv_pro, or the
# bare domain media_player), except the terms the owner's words are expected to use.
_DOTTED_ID = re.compile(r"\b[a-z][a-z0-9_]*\.[a-z0-9_]*_[a-z0-9_]*\b", re.IGNORECASE)
_SNAKE = re.compile(r"\b[A-Za-z0-9]+(?:_[A-Za-z0-9]+)+\b")
ALLOWED_SNAKE_TERMS = frozenset({"r0.ha_tv_readonly", "ha_tv_readonly", "media_state", "trial_end", "recorded_on",
                                 "expires_on", "owner_exceptions", "kernel_db", "di_enrolled", "never_actionable"})
# owner_words_source: exactly one of two anchored forms (date and 24-hour time in America/Chicago):
#   "Ben, directly in <channel>, YYYY-MM-DD HH:MM CT"
#   "Ben's words relayed by <agent>, YYYY-MM-DD HH:MM CT"
# <channel>/<agent>: 2-80 characters (SOURCE_NAME_MIN/MAX, enforced) of letters, digits, space and ' ( ) . / -, starting and ending with a letter or
# digit (or ' / ) for "Lead's" / "(chat)"), single spaces only, and not containing the words directly, relayed, not or never.
_NAME = r"(?P<name>[A-Za-z0-9](?:[A-Za-z0-9'()./-]| (?! ))*[A-Za-z0-9')])"
_STAMP = r"(?P<day>\d{4}-\d{2}-\d{2}) (?P<hh>\d{2}):(?P<mm>\d{2}) CT"
_SOURCE_FORMS = (
    re.compile(r"Ben, directly in " + _NAME + r", " + _STAMP),
    re.compile(r"Ben's words relayed by " + _NAME + r", " + _STAMP),
)
SOURCE_NAME_MIN = 2
SOURCE_NAME_MAX = 80
_SOURCE_BANNED_WORDS = re.compile(r"\b(directly|relayed|not|never)\b", re.IGNORECASE)
# The owner's real TV object id, as (length, first 12 hex digits of sha256) of its squashed form: lowercase letters and
# digits only, every separator removed.  The id itself is never written in this repository.  Text is squashed the same
# way and every window is compared, so underscore, hyphen, spaced, camelCase, squashed and mixed spellings all match.
DENIED_ID_HASHES = ((10, "2d5cca4c6870"),)


class OwnerExceptionError(ValueError):
    """The gate file's owner_exceptions entry is missing, expired, or not exact."""


def today_chicago(now: datetime | None = None) -> date:
    stamp = now if now is not None else datetime.now(tz=CHICAGO)
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=CHICAGO)
    return stamp.astimezone(CHICAGO).date()


def _date(value: object, field: str) -> date:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise OwnerExceptionError(f"{field} must be YYYY-MM-DD")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise OwnerExceptionError(f"{field} is not a real calendar date") from exc


def _entries(gate: dict) -> list:
    if "owner_exceptions" not in gate or gate["owner_exceptions"] in (None, []):
        return []
    raw = gate["owner_exceptions"]
    if not isinstance(raw, list):
        raise OwnerExceptionError("owner_exceptions must be an array")
    return raw


def _check_plain_ascii(text: str, field: str) -> None:
    """Printable ASCII only: refuses hidden characters (textscan HIDDEN_CHARS), look-alikes and control characters."""
    if HIDDEN_CHARS.search(text):
        raise OwnerExceptionError(f"{field} contains a hidden character")
    if any(not (0x20 <= ord(ch) <= 0x7E) for ch in text):
        raise OwnerExceptionError(f"{field} must be printable ASCII (no look-alike, accented or control characters)")


def _holds_denied_id(text: str) -> bool:
    squashed = re.sub(r"[^a-z0-9]", "", text.lower())
    for length, prefix in DENIED_ID_HASHES:
        for i in range(len(squashed) - length + 1):
            if hashlib.sha256(squashed[i:i + length].encode()).hexdigest()[:12] == prefix:
                return True
    return False


def _check_words(words: object) -> str:
    if not isinstance(words, str) or words != words.strip() or "\n" in words or "\r" in words:
        raise OwnerExceptionError("owner_words must be a single line of plain text")
    _check_plain_ascii(words, "owner_words")
    if not (OWNER_WORDS_MIN <= len(words) <= OWNER_WORDS_MAX):
        raise OwnerExceptionError(
            f"owner_words must be between {OWNER_WORDS_MIN} and {OWNER_WORDS_MAX} characters"
        )
    if _ENTITY.search(words):
        raise OwnerExceptionError("owner_words must not contain a media_player entity id")
    for token in _DOTTED_ID.findall(words) + _SNAKE.findall(words):
        if token.lower() not in ALLOWED_SNAKE_TERMS:
            raise OwnerExceptionError("owner_words must not contain an entity or object id")
    if _holds_denied_id(words):
        raise OwnerExceptionError("owner_words must not contain the owner's real device id in any spelling")
    if _IP.search(words):
        raise OwnerExceptionError("owner_words must not contain an IP address")
    if is_secret_shaped(words):
        raise OwnerExceptionError("owner_words looks secret-shaped")
    return words


def _check_source(source: object, recorded: date) -> str:
    if not isinstance(source, str):
        raise OwnerExceptionError("owner_words_source must be text")
    _check_plain_ascii(source, "owner_words_source")
    match = next((m for m in (form.fullmatch(source) for form in _SOURCE_FORMS) if m), None)
    if not match:
        raise OwnerExceptionError('owner_words_source must read exactly "Ben, directly in <channel>, YYYY-MM-DD HH:MM CT" '
                                  'or "Ben\'s words relayed by <agent>, YYYY-MM-DD HH:MM CT"')
    if not (SOURCE_NAME_MIN <= len(match["name"]) <= SOURCE_NAME_MAX):
        raise OwnerExceptionError(f"owner_words_source channel or agent must be {SOURCE_NAME_MIN} to {SOURCE_NAME_MAX} characters")
    if _SOURCE_BANNED_WORDS.search(match["name"]):
        raise OwnerExceptionError("owner_words_source channel or agent must not say directly, relayed, not or never")
    if _IP.search(source) or is_secret_shaped(source) or _ENTITY.search(source) or _holds_denied_id(source):
        raise OwnerExceptionError("owner_words_source must not contain an IP address, an entity id or a secret")
    said_on = _date(match["day"], "owner_words_source date")
    if not (int(match["hh"]) < 24 and int(match["mm"]) < 60):
        raise OwnerExceptionError("owner_words_source time is not a real HH:MM")
    if said_on > recorded:
        raise OwnerExceptionError("owner_words_source date must not be later than recorded_on")
    if (recorded - said_on).days > 1:
        raise OwnerExceptionError("owner_words_source date must be recorded_on or the day before (no reused old quote)")
    return source


def _check_entry(entry: object, today: date, *, form_time: bool) -> dict:
    if not isinstance(entry, dict):
        raise OwnerExceptionError("each owner_exceptions entry must be an object")
    extra = set(entry) - set(REQUIRED_KEYS)
    if extra:
        raise OwnerExceptionError(f"unexpected fields: {sorted(extra)}")
    missing = [k for k in REQUIRED_KEYS if k not in entry]
    if missing:
        raise OwnerExceptionError(f"missing fields: {missing}")
    expected = {
        "exception_id": EXCEPTION_ID,
        "gate": GATE_ID,
        "source_id": SOURCE_ID,
        "resource": RESOURCE,
        "property": PROPERTY,
        "di_enrolled": False,
        "mode": MODE,
        "consumer": False,
        "never_actionable": True,
        "kernel_db": KERNEL_DB_PATH,
    }
    for key, value in expected.items():
        if isinstance(value, bool):
            if entry[key] is not value:
                raise OwnerExceptionError(f"{key} must be {value!r}")
        elif entry[key] != value:
            raise OwnerExceptionError(f"{key} must be {value!r}")
    _check_words(entry["owner_words"])
    recorded = _date(entry["recorded_on"], "recorded_on")
    _check_source(entry["owner_words_source"], recorded)
    trial_end = _date(entry["trial_end"], "trial_end")
    expires = _date(entry["expires_on"], "expires_on")
    if expires != trial_end:
        raise OwnerExceptionError("expires_on must equal trial_end")
    if expires <= recorded:
        raise OwnerExceptionError("expires_on must be after recorded_on")
    if (expires - recorded).days > HARD_CAP_DAYS:
        raise OwnerExceptionError(f"expires_on is more than {HARD_CAP_DAYS} days after recorded_on")
    if recorded > today:
        raise OwnerExceptionError("recorded_on must not be later than today (America/Chicago)")
    if form_time and (today - recorded).days > 1:
        raise OwnerExceptionError("recorded_on must be within one day of today (America/Chicago)")
    if today > expires:
        raise OwnerExceptionError("owner exception has expired; CI fails after expires_on")
    return entry


def validate_gate(gate: dict, today: date, *, form_time: bool = False) -> None:
    """Raise OwnerExceptionError if an entry is present and invalid, or expired.

    No entry (missing or empty array) is valid.  A present entry requires
    ``status`` to be ``"open"``.  `gate_may_close` is not consulted: an
    exception never counts toward closing the gate, whatever fields it has.
    """
    if not isinstance(gate, dict):
        raise OwnerExceptionError("gate file must be a JSON object")
    entries = _entries(gate)
    if not entries:
        return
    if len(entries) != 1:
        raise OwnerExceptionError("exactly one owner_exceptions entry is allowed")
    if gate.get("status") != "open":
        raise OwnerExceptionError('an owner_exceptions entry requires status "open"')
    _check_entry(entries[0], today, form_time=form_time)


def build_entry(*, owner_words: str, owner_words_source: str, recorded_on: str, trial_end: str) -> dict:
    return {
        "exception_id": EXCEPTION_ID,
        "gate": GATE_ID,
        "recorded_on": recorded_on,
        "owner_words": owner_words,
        "owner_words_source": owner_words_source,
        "source_id": SOURCE_ID,
        "resource": RESOURCE,
        "property": PROPERTY,
        "di_enrolled": False,
        "mode": MODE,
        "consumer": False,
        "never_actionable": True,
        "kernel_db": KERNEL_DB_PATH,
        "trial_end": trial_end,
        "expires_on": trial_end,
    }


def render_gate(gate_path: Path, *, owner_words: str, owner_words_source: str, recorded_on: str, trial_end: str,
                today: date | None = None) -> str:
    """Return the exact gate-file text the form would write.  Does not write."""
    gate = json.loads(Path(gate_path).read_text())
    if _entries(gate):
        raise OwnerExceptionError("the gate file already has an owner_exceptions entry")
    entry = build_entry(owner_words=owner_words, owner_words_source=owner_words_source, recorded_on=recorded_on,
                        trial_end=trial_end)
    gate["owner_exceptions"] = [entry]
    day = today if today is not None else today_chicago()
    validate_gate(gate, day, form_time=True)
    return json.dumps(gate, indent=2) + "\n"




def load_and_validate_repo(repo: Path, today: date | None = None) -> None:
    path = Path(repo) / "docs" / "integration" / "di-enrollment-gate.json"
    validate_gate(json.loads(path.read_text()), today if today is not None else today_chicago())


def _cli(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate or render the R0 owner_exceptions entry.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_val = sub.add_parser("validate", help="check the gate file (no write)")
    p_val.add_argument("--gate", type=Path, required=True)
    p_val.add_argument("--today", default=None)
    p_val.add_argument("--form-time", action="store_true")
    p_ren = sub.add_parser("render", help="print the exact file a dry run would write (no write)")
    p_ren.add_argument("--gate", type=Path, required=True)
    p_ren.add_argument("--owner-words", required=True)
    p_ren.add_argument("--owner-words-source", required=True)
    p_ren.add_argument("--recorded-on", required=True)
    p_ren.add_argument("--trial-end", required=True)
    p_ren.add_argument("--today", default=None)
    args = parser.parse_args(argv)
    day = date.fromisoformat(args.today) if getattr(args, "today", None) else today_chicago()
    try:
        if args.cmd == "validate":
            validate_gate(json.loads(args.gate.read_text()), day, form_time=args.form_time)
            sys.stdout.write("owner_exceptions: ok\n")
            return 0
        text = render_gate(args.gate, owner_words=args.owner_words, owner_words_source=args.owner_words_source,
                           recorded_on=args.recorded_on,
                           trial_end=args.trial_end, today=day)
        sys.stdout.write(text)
        return 0
    except (OwnerExceptionError, json.JSONDecodeError, ValueError) as exc:
        sys.stderr.write(f"owner_exceptions: {exc}\n")
        return 1


if __name__ == "__main__":
    sys.exit(_cli())
