"""Runtime check of the live owner_exceptions entry.  Does not import tools/ (PS + #30 test).

Rules match tools/r0_gate_exception.py: exact scope, real booleans, recorded_on not after
today, expiry equals trial end, an entry requires status "open".  A missing entry is not
an error here: the adapter refuses to register.  Never writes the gate file.
"""
from __future__ import annotations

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
    "exception_id", "gate", "recorded_on", "owner_words", "source_id", "resource", "property",
    "di_enrolled", "mode", "consumer", "never_actionable", "kernel_db", "trial_end", "expires_on",
)
_IP = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
_ENTITY = re.compile(r"media_player\.")


class OwnerExceptionError(ValueError):
    pass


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
        raise OwnerExceptionError("owner_words length out of range")
    if _ENTITY.search(words) or _IP.search(words) or is_secret_shaped(words):
        raise OwnerExceptionError("owner_words failed hygiene")
    return words


def validate_gate(gate: dict, today: date, *, form_time: bool = False) -> None:
    if not isinstance(gate, dict):
        raise OwnerExceptionError("gate file must be a JSON object")
    entries = _entries(gate)
    if not entries:
        return
    if len(entries) != 1:
        raise OwnerExceptionError("exactly one owner_exceptions entry is allowed")
    if gate.get("status") != "open":
        raise OwnerExceptionError('an owner_exceptions entry requires status "open"')
    entry = entries[0]
    if not isinstance(entry, dict):
        raise OwnerExceptionError("entry must be an object")
    extra = set(entry) - set(REQUIRED_KEYS)
    if extra:
        raise OwnerExceptionError(f"unexpected fields: {sorted(extra)}")
    missing = [k for k in REQUIRED_KEYS if k not in entry]
    if missing:
        raise OwnerExceptionError(f"missing fields: {missing}")
    expected = {
        "exception_id": EXCEPTION_ID, "gate": GATE_ID, "source_id": SOURCE_ID, "resource": RESOURCE,
        "property": PROPERTY, "di_enrolled": False, "mode": MODE, "consumer": False,
        "never_actionable": True, "kernel_db": KERNEL_DB_PATH,
    }
    for key, value in expected.items():
        if isinstance(value, bool):
            if entry[key] is not value:
                raise OwnerExceptionError(f"{key} must be {value!r}")
        elif entry[key] != value:
            raise OwnerExceptionError(f"{key} must be {value!r}")
    _check_words(entry["owner_words"])
    recorded = _date(entry["recorded_on"], "recorded_on")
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
        raise OwnerExceptionError("owner exception has expired")


def load_gate(path: Path) -> dict:
    return json.loads(path.read_text())


def valid_entry(gate: dict, today: date) -> dict | None:
    """Return the single valid entry, or None if there is no entry.  Raises OwnerExceptionError if present and invalid."""
    validate_gate(gate, today)
    entries = _entries(gate)
    return entries[0] if entries else None
