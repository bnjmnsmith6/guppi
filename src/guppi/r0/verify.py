"""R0 receiver-side verification as pure functions (docs/integration/R0-TV-READONLY-SPEC.md, section 3.3).

`verify` takes the raw request bytes and every value of the `X-Guppi-R0-Sig` header and returns a `Verdict`.  It never stores,
logs, opens files or touches the network; the receiver (R0-PR2) owns I/O and the kernel adapter (R0-PR3) owns storage.

Order, first failure wins:
KILLED, RATE, TOO_LARGE, SIG_HEADER, BAD_SIG (HMAC over the raw bytes, constant-time; nothing is parsed before this), NOT_JSON
(strict UTF-8, duplicate keys and NaN/Infinity rejected), KEYS, FORMAT, TYPES, ENTITY_NOT_ALLOWED, STATE_SHAPE, REPLAY, REPLAY_SECOND_EPOCH, CLOCK_SKEW.
Accepted readings may carry SEQ_RESET and CLOCK_AHEAD (carried uncertainty, spec 4.2).  A sent_at more than `ahead_max` (10 min)
in the future is CLOCK_SKEW, not CLOCK_AHEAD: a spec deviation, recorded in docs/integration/R0-PR1-RESULTS.md.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from . import defaults as D

FORMAT = "guppi.ha-tv-push/2"
KEYS = frozenset({"format", "entity_id", "state", "kind", "epoch", "seq", "sent_at"})
KINDS = frozenset({"change", "heartbeat"})
RECORDED = frozenset({"playing", "paused", "idle", "buffering"})
NO_VALUE = frozenset({"unavailable", "unknown"})
SEQ_LIMIT = 2 ** 53
SIG_RE = re.compile(r"v1=([0-9a-f]{64})")
STATE_RE = re.compile(r"[a-z_]{1,32}")
EPOCH_RE = re.compile(r"[0-9a-f]{16}")
ENTITY_RE = re.compile(r"media_player\.[a-z0-9_]{1,64}")
SENT_AT_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z", re.ASCII)  # ASCII digits only (spec 3.3)

REASONS = ("KILLED", "RATE", "TOO_LARGE", "SIG_HEADER", "BAD_SIG", "NOT_JSON", "KEYS", "FORMAT", "TYPES", "ENTITY_NOT_ALLOWED",
           "STATE_SHAPE", "REPLAY", "REPLAY_SECOND_EPOCH", "CLOCK_SKEW")

_compare = hmac.compare_digest          # test seam: the signature comparison must be constant-time


def body_digest(key: bytes, raw: bytes) -> str:
    """Compact keyed digest for the replay window. replay.json alone cannot be reversed to a state."""
    return hmac.new(key, raw, hashlib.sha256).digest()[:D.REPLAY_DIGEST_BYTES].hex()



@dataclass(frozen=True)
class Config:
    entity_id: str
    key: bytes = field(repr=False)
    max_bytes: int = D.MAX_BYTES
    rate_per_minute: int = D.RATE_PER_MINUTE
    skew_past: timedelta = D.SKEW_PAST
    ahead: timedelta = D.AHEAD_FLAG
    ahead_max: timedelta = D.AHEAD_MAX
    replay_window: timedelta = D.REPLAY_WINDOW
    store_raw_other: bool = D.STORE_RAW_OTHER

    def __post_init__(self):
        if not isinstance(self.key, bytes) or len(self.key) != 32:
            raise ValueError("the key must be exactly 32 bytes")
        if not isinstance(self.entity_id, str) or not ENTITY_RE.fullmatch(self.entity_id):
            raise ValueError("the entity id must be one media_player entity")


@dataclass(frozen=True)
class ReplayState:
    epoch: str | None = None
    seq: int | None = None
    seen: tuple[tuple[str, datetime], ...] = ()     # (HMAC-SHA256 truncated digest of raw body, received_at), kept for the replay window
    resets: int = 0                                  # epoch changes accepted in this receiver run (at most one)


@dataclass(frozen=True)
class Reading:
    entity_id: str
    state: str | None              # playing / paused / idle / buffering / other, or None for unavailable / unknown
    availability: str | None       # "unavailable" or "unknown" when state is None
    raw_other: str | None          # the raw unlisted state, only when the owner opted in
    kind: str
    epoch: str
    seq: int
    sent_at: datetime
    received_at: datetime
    flags: tuple[str, ...]


@dataclass(frozen=True)
class Verdict:
    accepted: bool
    reason: str | None
    reading: Reading | None
    state: ReplayState
    detail: str | None = None


def requests_in_last_minute(times, now: datetime) -> int:
    """How many earlier requests fall in the trailing 60 s window (the receiver passes this in; RATE is checked before HMAC)."""
    # datetime.__sub__: a datetime subclass of `now` or of an earlier time cannot override the subtraction.
    return sum(1 for t in times if timedelta(0) <= datetime.__sub__(now, t) < timedelta(seconds=60))


def _drop(reason: str, state: ReplayState, detail: str | None = None) -> Verdict:
    if reason not in REASONS:                       # one closed vocabulary (spec 3.3); a typo must not become a new reason
        raise ValueError(f"unknown drop reason {reason!r}")
    return Verdict(False, reason, None, state, detail)


def _no_duplicates(pairs):
    keys = [k for k, _ in pairs]
    if len(keys) != len(set(keys)):
        raise ValueError("duplicate key")
    return dict(pairs)


def _no_constants(name):
    raise ValueError("NaN and Infinity are not JSON")


def _parse_time(text: str) -> datetime | None:
    if not SENT_AT_RE.fullmatch(text):
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def verify(raw: bytes, sig_headers, *, cfg: Config, received_at: datetime, state: ReplayState, requests_last_minute: int,
           killed: bool = False) -> Verdict:
    """`requests_last_minute` is required: a receiver that forgot it would never rate-limit (Bedrock PR1 re-check, must-fix 4)."""
    if killed:
        return _drop("KILLED", state)
    if requests_last_minute >= cfg.rate_per_minute:
        return _drop("RATE", state)
    if len(raw) > cfg.max_bytes:
        return _drop("TOO_LARGE", state)
    headers = list(sig_headers)
    match = SIG_RE.fullmatch(headers[0]) if len(headers) == 1 and isinstance(headers[0], str) else None
    if match is None:
        return _drop("SIG_HEADER", state)
    expected = hmac.new(cfg.key, raw, hashlib.sha256).hexdigest()
    if not _compare(expected, match.group(1)):
        return _drop("BAD_SIG", state)
    try:
        doc = json.loads(raw.decode("utf-8"), object_pairs_hook=_no_duplicates, parse_constant=_no_constants)
    except ValueError:
        return _drop("NOT_JSON", state)
    if not isinstance(doc, dict) or set(doc) != KEYS:
        return _drop("KEYS", state)
    if doc["format"] != FORMAT:
        return _drop("FORMAT", state)
    seq, epoch, kind = doc["seq"], doc["epoch"], doc["kind"]
    sent_at = _parse_time(doc["sent_at"]) if isinstance(doc["sent_at"], str) else None
    if (type(seq) is not int or not 0 <= seq < SEQ_LIMIT or not isinstance(epoch, str) or not EPOCH_RE.fullmatch(epoch)
            or not isinstance(kind, str) or kind not in KINDS or sent_at is None
            or not isinstance(doc["entity_id"], str) or not isinstance(doc["state"], str)):
        return _drop("TYPES", state)
    if doc["entity_id"] != cfg.entity_id:
        return _drop("ENTITY_NOT_ALLOWED", state)
    value = doc["state"]
    if not STATE_RE.fullmatch(value):
        return _drop("STATE_SHAPE", state)

    digest = body_digest(cfg.key, raw)
    seen = tuple((h, t) for h, t in state.seen if datetime.__sub__(received_at, t) <= cfg.replay_window)
    if any(h == digest for h, _ in seen):
        return _drop("REPLAY", state)
    flags = []
    resets = state.resets
    if state.epoch is not None and epoch == state.epoch:
        if seq <= state.seq:
            return _drop("REPLAY", state)
    elif state.epoch is not None:
        if resets >= 1:
            return _drop("REPLAY_SECOND_EPOCH", state, "second_epoch")
        resets += 1
        flags.append("SEQ_RESET")
    if (datetime.__sub__(received_at, sent_at) > cfg.skew_past
            or datetime.__sub__(sent_at, received_at) > cfg.ahead_max):
        return _drop("CLOCK_SKEW", state)
    if datetime.__sub__(sent_at, received_at) > cfg.ahead:
        flags.append("CLOCK_AHEAD")

    if value in RECORDED:
        stored, availability, raw_other = value, None, None
    elif value in NO_VALUE:
        stored, availability, raw_other = None, value, None
    else:
        stored, availability, raw_other = "other", None, (value if cfg.store_raw_other else None)
    reading = Reading(doc["entity_id"], stored, availability, raw_other, kind, epoch, seq, sent_at, received_at, tuple(flags))
    new_state = ReplayState(epoch=epoch, seq=seq, seen=seen + ((digest, received_at),), resets=resets)
    return Verdict(True, None, reading, new_state)
