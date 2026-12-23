"""Instrument identity, read from the payloads themselves (specification section 8, S-1 and S-8).

The CW-3 adapter exposes neither the full firmware version nor the frame sequence number, and changing it would change every
B-F2-1 and B-F2-2 assessment id.  So the CW-3's identity is read from the frame header with the CW-3 module's public,
CRC-checking ``parse_frame``.  The RM-1's is the unmapped data its adapter records (``dev``, ``fw``, ``boot``, ``seq``),
obtained by running the adapter the ledger pinned for the payload's mapping.  These readers are the only instrument
knowledge in ``guppi.corroboration``; nothing here writes, and an unreadable payload is simply not a frame or reading.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from guppi.kernel.interpret import module_sha256
from guppi.sources.compressor_monitor import CW_EPOCH, parse_frame


@dataclass(frozen=True)
class FrameHeader:
    ftype: str                       # "R" or "H"
    device: str
    sq: int | None
    fv: str | None                   # the full packed firmware version, as sent
    tb: datetime | None              # device clock at assembly (None: clock not set)
    reset_reason: bool               # an RR item is present


def cw3_header(payload: bytes) -> FrameHeader | None:
    try:
        frame = parse_frame(payload)
    except (ValueError, UnicodeDecodeError):
        return None
    h = frame.header
    tb = None
    if h.get("TB") and h["TB"] != "00000000":
        try:
            tb = CW_EPOCH + timedelta(seconds=int(h["TB"], 16))
        except (ValueError, OverflowError):
            tb = None
    sq = int(h["SQ"]) if h.get("SQ", "").isdigit() else None
    return FrameHeader(frame.ftype, h.get("ID", ""), sq, h.get("FV"), tb, "RR" in h)


@dataclass(frozen=True)
class MeterIdentity:
    dev: str
    fw: str
    boot: int
    seq: int


def checked_adapter(adapters: dict, adapter_ref: str, pinned_sha256: str) -> Any | None:
    """The context's adapter for ``adapter_ref``, only if it is the version the ledger pinned."""
    adapter = adapters.get(adapter_ref)
    if adapter is None:
        return None
    try:
        return adapter if module_sha256(adapter) == pinned_sha256 else None
    except Exception:
        return None


def decode(adapter: Any, payload: bytes):
    """The adapter's reading of a payload, or None if it refuses it."""
    try:
        return adapter.parse(payload)
    except Exception:
        return None


def meter_identity(parsed) -> MeterIdentity | None:
    if parsed is None:
        return None
    u = parsed.unmapped or {}
    try:
        return MeterIdentity(str(u["dev"]), str(u["fw"]), int(u["boot"]), int(u["seq"]))
    except (KeyError, TypeError, ValueError):
        return None


def utc(text: str) -> datetime:
    """An ISO-8601 case time, as UTC.  Case times are UTC; a naive time (no offset) would be read as the host's local time, so
    it is refused (ValueError: the case is unverifiable) rather than shifted by the host's timezone."""
    parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if parsed.utcoffset() is None:
        raise ValueError("a case time must state its UTC offset")
    return parsed.astimezone(timezone.utc)
