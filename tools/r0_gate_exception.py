#!/usr/bin/env python3
"""Checker and CLI for a scoped `owner_exceptions` entry in the DI enrollment gate (spec 4.3).

This module validates an entry if one exists, and it passes when none exists.  It never
writes an owner entry by itself in CI.  The optional render/apply helpers are used by the
owner form (dry run by default).  They do not close the gate, and they do not count toward
`gate_may_close`.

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
import json
import re
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from guppi.device_intelligence.textscan import is_secret_shaped

CHICAGO = ZoneInfo("America/Chicago")
GATE_ID = "DI-ENROLL-GATE-1"
EXCEPTION_ID = "R0-TV"
SOURCE_ID = "r0.ha_tv_readonly"
RESOURCE = "tv_media"
PROPERTY = "media_state"
MODE = "read-only"
KERNEL_DB_PATH = "~/guppi-r0/trial-<START_DATE>/r0-kernel.sqlite"
HARD_CAP_DAYS = 45
OWNER_WORDS_MIN = 40
OWNER_WORDS_MAX = 500
REQUIRED_KEYS = (
    "exception_id",
    "gate",
    "recorded_on",
    "owner_words",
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


def _check_words(words: object) -> str:
    if not isinstance(words, str) or words != words.strip() or "\n" in words or "\r" in words:
        raise OwnerExceptionError("owner_words must be a single line of plain text")
    if not (OWNER_WORDS_MIN <= len(words) <= OWNER_WORDS_MAX):
        raise OwnerExceptionError(
            f"owner_words must be between {OWNER_WORDS_MIN} and {OWNER_WORDS_MAX} characters"
        )
    if _ENTITY.search(words):
        raise OwnerExceptionError("owner_words must not contain a media_player entity id")
    if _IP.search(words):
        raise OwnerExceptionError("owner_words must not contain an IP address")
    if is_secret_shaped(words):
        raise OwnerExceptionError("owner_words looks secret-shaped")
    return words


def _check_entry(entry: object, today: date, *, form_time: bool, allow_expire_today: bool) -> dict:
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
        if entry[key] is not value and entry[key] != value:
            raise OwnerExceptionError(f"{key} must be {value!r}")
    _check_words(entry["owner_words"])
    recorded = _date(entry["recorded_on"], "recorded_on")
    trial_end = _date(entry["trial_end"], "trial_end")
    expires = _date(entry["expires_on"], "expires_on")
    if expires != trial_end:
        raise OwnerExceptionError("expires_on must equal trial_end")
    if expires < recorded or (expires == recorded and not allow_expire_today):
        raise OwnerExceptionError("expires_on must be after recorded_on")
    if (expires - recorded).days > HARD_CAP_DAYS:
        raise OwnerExceptionError(f"expires_on is more than {HARD_CAP_DAYS} days after recorded_on")
    if form_time:
        if recorded > today:
            raise OwnerExceptionError("recorded_on must not be in the future")
        if (today - recorded).days > 1:
            raise OwnerExceptionError("recorded_on must be within one day of today (America/Chicago)")
    if today > expires:
        raise OwnerExceptionError("owner exception has expired; CI fails after expires_on")
    return entry


def validate_gate(gate: dict, today: date, *, form_time: bool = False,
                  allow_expire_today: bool = False) -> None:
    """Raise OwnerExceptionError if an entry is present and invalid, or expired.

    No entry (missing or empty array) is valid.  `gate_may_close` is not consulted:
    an exception never counts toward closing the gate, whatever fields it has.
    """
    if not isinstance(gate, dict):
        raise OwnerExceptionError("gate file must be a JSON object")
    entries = _entries(gate)
    if not entries:
        return
    if len(entries) != 1:
        raise OwnerExceptionError("exactly one owner_exceptions entry is allowed")
    _check_entry(entries[0], today, form_time=form_time, allow_expire_today=allow_expire_today)


def r0_may_register(gate: dict, today: date) -> bool:
    """True only when a valid, unexpired entry exists and today is before expires_on.

    Setting expires_on to today therefore stops registration the same day.  CI
    still passes that day (spec: CI fails after expiry) and fails the next day.
    Missing, empty, invalid, or expired entries all return False.
    """
    try:
        validate_gate(gate, today, allow_expire_today=True)
    except OwnerExceptionError:
        return False
    entries = _entries(gate)
    if not entries:
        return False
    expires = _date(entries[0]["expires_on"], "expires_on")
    recorded = _date(entries[0]["recorded_on"], "recorded_on")
    return recorded <= today < expires


def build_entry(*, owner_words: str, recorded_on: str, trial_end: str) -> dict:
    return {
        "exception_id": EXCEPTION_ID,
        "gate": GATE_ID,
        "recorded_on": recorded_on,
        "owner_words": owner_words,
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


def render_gate(gate_path: Path, *, owner_words: str, recorded_on: str, trial_end: str,
                today: date | None = None) -> str:
    """Return the exact gate-file text the form would write.  Does not write."""
    gate = json.loads(Path(gate_path).read_text())
    if _entries(gate):
        raise OwnerExceptionError("the gate file already has an owner_exceptions entry")
    entry = build_entry(owner_words=owner_words, recorded_on=recorded_on, trial_end=trial_end)
    gate["owner_exceptions"] = [entry]
    day = today if today is not None else today_chicago()
    validate_gate(gate, day, form_time=True)
    return json.dumps(gate, indent=2) + "\n"


def apply_gate(gate_path: Path, *, owner_words: str, recorded_on: str, trial_end: str,
               today: date | None = None) -> str:
    """Write the rendered file and return its text."""
    text = render_gate(gate_path, owner_words=owner_words, recorded_on=recorded_on,
                       trial_end=trial_end, today=today)
    Path(gate_path).write_text(text)
    return text


def rollback_expire_on(gate: dict, today: date) -> dict:
    """Return a copy whose exception expires on ``today`` (trial_end stays equal).

    Registration stops the same day.  This is a helper for tests and docs; the
    owner-facing undo is still Revert, or setting the expiry in a one-line edit.
    """
    out = json.loads(json.dumps(gate))
    entries = _entries(out)
    if not entries:
        raise OwnerExceptionError("no owner_exceptions entry to roll back")
    iso = today.isoformat()
    entries[0]["expires_on"] = iso
    entries[0]["trial_end"] = iso
    return out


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
    p_ren = sub.add_parser("render", help="print the exact file the form would write (no write)")
    p_app = sub.add_parser("apply", help="write the entry into --gate")
    for p in (p_ren, p_app):
        p.add_argument("--gate", type=Path, required=True)
        p.add_argument("--owner-words", required=True)
        p.add_argument("--recorded-on", required=True)
        p.add_argument("--trial-end", required=True)
        p.add_argument("--today", default=None)
    args = parser.parse_args(argv)
    day = date.fromisoformat(args.today) if getattr(args, "today", None) else today_chicago()
    try:
        if args.cmd == "validate":
            validate_gate(json.loads(args.gate.read_text()), day, form_time=args.form_time)
            sys.stdout.write("owner_exceptions: ok\n")
            return 0
        kwargs = dict(owner_words=args.owner_words, recorded_on=args.recorded_on,
                      trial_end=args.trial_end, today=day)
        text = apply_gate(args.gate, **kwargs) if args.cmd == "apply" else render_gate(args.gate, **kwargs)
        sys.stdout.write(text)
        return 0
    except (OwnerExceptionError, json.JSONDecodeError, ValueError) as exc:
        sys.stderr.write(f"owner_exceptions: {exc}\n")
        return 1


if __name__ == "__main__":
    sys.exit(_cli())
