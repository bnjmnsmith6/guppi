"""The synthetic snapshot format ``guppi.sim-ha-snapshot/1`` (M1-AWARENESS-SPEC section 3; critique D9, D10).

A snapshot is validated as a whole before anything could use it: a refusal is a fixed code and nothing partial, and an entry that
cannot be used is dropped and counted under a fixed code.  Input text is never echoed.  Receipt time is GUPPI's (simulated) clock and
is never taken from the snapshot.  Owner records and command events are kept for display only; neither is a device state.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from fractions import Fraction
from typing import Any

from guppi.sources._wire import parse_iso8601, strict_json_loads

FORMAT = "guppi.sim-ha-snapshot/1"
MAX_ENTRIES = 2_000
MAX_TEXT = 256
MAX_DEPTH = 8
MAX_NODES = 200_000

SECTIONS = ("devices", "discovered", "entities", "states", "events", "owner_records")
_HEADER = frozenset({"format", "synthetic", "_note", "snapshot_id", "exporter", "captured_at"})
COMMAND_EVENT = "call_service"

REFUSAL_CODES = frozenset({
    "snapshot:DECODE_FAILED", "snapshot:NOT_AN_OBJECT", "snapshot:NOT_JSON", "snapshot:TOO_LARGE", "snapshot:FORMAT_UNKNOWN",
    "snapshot:NOT_MARKED_SYNTHETIC", "snapshot:MISSING_FIELD", "snapshot:TIME_NAIVE", "snapshot:TIME_INVALID",
})
COUNT_CODES = frozenset(
    {"snapshot:SECTION_IGNORED",
     "devices:MISSING_ID", "devices:DUPLICATE_ID_CONFLICT", "devices:DUPLICATE_ID_IDENTICAL",
     "entities:MISSING_ENTITY_ID", "entities:ORPHAN", "entities:DEVICE_CONFLICT",
     "states:MISSING_ENTITY_ID", "states:DUPLICATE_ENTITY_CONFLICT", "states:DUPLICATE_ENTITY_IDENTICAL",
     "states:ASSUMED_STATE_MALFORMED", "states:ATTRIBUTES_NOT_AN_OBJECT", "states:TIME_INVALID",
     "events:TYPE_IGNORED"}
    | {f"{s}:{c}" for s in SECTIONS for c in ("NOT_A_LIST", "ENTRY_NOT_AN_OBJECT")})
FLAG_CODES = frozenset({"snapshot:CAPTURED_AFTER_RECEIPT"})


class SnapshotRefused(ValueError):
    """The whole snapshot is refused.  ``code`` is one of REFUSAL_CODES; the message never contains input text."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class EntityRow:
    entity_id: str
    device_id: str | None            # the attached registry device, or None (orphan or conflict)
    claimed_device_ids: tuple        # every device id the snapshot claimed for it, in order
    platform: str | None
    status: str                      # ATTACHED | ORPHAN | DEVICE_CONFLICT


@dataclass(frozen=True)
class CommandRecord:
    """A command the hub says was issued.  Display only: never evidence for the state it asked for."""
    type: str
    domain: str | None
    target: str | None
    at: str | None


@dataclass(frozen=True)
class Snapshot:
    snapshot_id: str
    exporter: str | None
    captured_at: datetime
    devices: tuple
    discovered: tuple
    entities: tuple
    states: tuple
    commands: tuple
    owner_records: tuple
    counts: dict
    flags: frozenset
    dropped: frozenset = frozenset()   # entity ids whose state entry was dropped by a rule (present, but unreadable)

    def inventory_export(self) -> dict:
        """The part Device Intelligence's inventory loader reads, as fresh copies."""
        return {"devices": [_copy(d) for d in self.devices], "discovered": [_copy(d) for d in self.discovered]}


def _copy(x: Any) -> Any:
    if isinstance(x, dict):
        return {k: _copy(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_copy(v) for v in x]
    return x


def _same(a: Any, b: Any) -> bool:
    """Structural equality that keeps JSON types apart (``True`` is not ``1``)."""
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    return a == b


def _check_tree(tree: Any) -> None:
    """Bounds and JSON types, iteratively, with a node budget: an aliased or cyclic graph runs out of budget or depth, never time."""
    budget = MAX_NODES
    stack = [(tree, 0)]
    while stack:
        node, depth = stack.pop()
        budget -= 1
        if budget < 0 or depth > MAX_DEPTH:
            raise SnapshotRefused("snapshot:TOO_LARGE")
        if isinstance(node, dict):
            for k, v in node.items():
                if not isinstance(k, str):
                    raise SnapshotRefused("snapshot:NOT_JSON")
                if len(k) > MAX_TEXT:
                    raise SnapshotRefused("snapshot:TOO_LARGE")
                stack.append((v, depth + 1))
        elif isinstance(node, list):
            stack.extend((v, depth + 1) for v in node)
        elif isinstance(node, str):
            if len(node) > MAX_TEXT:
                raise SnapshotRefused("snapshot:TOO_LARGE")
        elif node is None or isinstance(node, (bool, int, Fraction)):
            pass
        else:
            raise SnapshotRefused("snapshot:NOT_JSON")


def _aware(value: Any) -> datetime:
    if not isinstance(value, str):
        raise SnapshotRefused("snapshot:TIME_INVALID")
    dt = parse_iso8601(value)
    if dt is None:
        raise SnapshotRefused("snapshot:TIME_INVALID")
    if dt.utcoffset() is None:
        raise SnapshotRefused("snapshot:TIME_NAIVE")
    return dt


def _time_ok(value: Any) -> bool:
    """A state time may be missing or naive (the kernel marks those); it must not be unreadable."""
    return isinstance(value, str) and parse_iso8601(value) is not None


def decode(payload: bytes, *, received_at: datetime | None = None) -> Snapshot:
    try:
        tree = strict_json_loads(payload)
    except (ValueError, UnicodeDecodeError, RecursionError):
        raise SnapshotRefused("snapshot:DECODE_FAILED") from None
    return validate(tree, received_at=received_at)


def validate(tree: Any, *, received_at: datetime | None = None) -> Snapshot:
    if received_at is not None and (not isinstance(received_at, datetime) or received_at.utcoffset() is None):
        raise ValueError("received_at must be a timezone-aware datetime")
    if not isinstance(tree, dict):
        raise SnapshotRefused("snapshot:NOT_AN_OBJECT")
    _check_tree(tree)
    for section in SECTIONS:
        if isinstance(tree.get(section), list) and len(tree[section]) > MAX_ENTRIES:
            raise SnapshotRefused("snapshot:TOO_LARGE")
    fmt = tree.get("format")
    if not (isinstance(fmt, str) and fmt == FORMAT):
        raise SnapshotRefused("snapshot:FORMAT_UNKNOWN")
    if tree.get("synthetic") is not True:
        raise SnapshotRefused("snapshot:NOT_MARKED_SYNTHETIC")
    sid = tree.get("snapshot_id")
    if not isinstance(sid, str) or not sid or "captured_at" not in tree:
        raise SnapshotRefused("snapshot:MISSING_FIELD")
    captured = _aware(tree["captured_at"])
    exporter = tree.get("exporter") if isinstance(tree.get("exporter"), str) else None

    counts: dict[str, int] = {}

    def count(code: str, n: int = 1) -> None:
        counts[code] = counts.get(code, 0) + n

    for key in tree:
        if key not in _HEADER and key not in SECTIONS:
            count("snapshot:SECTION_IGNORED")

    def entries(section: str) -> list[dict]:
        raw = tree.get(section, [])
        if not isinstance(raw, list):
            count(f"{section}:NOT_A_LIST")
            return []
        out = []
        for e in raw:
            if isinstance(e, dict):
                out.append(_copy(e))
            else:
                count(f"{section}:ENTRY_NOT_AN_OBJECT")
        return out

    devices, conflicted = _devices(entries("devices"), count)
    discovered = tuple(entries("discovered"))
    entities = _entities(entries("entities"), {d["id"] for d in devices}, conflicted, count)
    states, dropped = _states(entries("states"), count)
    commands = []
    for ev in entries("events"):
        if ev.get("type") != COMMAND_EVENT:
            count("events:TYPE_IGNORED")
            continue
        text = {k: ev.get(k) if isinstance(ev.get(k), str) else None for k in ("domain", "target", "at")}
        commands.append(CommandRecord(COMMAND_EVENT, text["domain"], text["target"], text["at"]))
    owner = tuple(dict(r, provenance="OWNER_REPORTED") for r in entries("owner_records"))
    flags = set()
    if received_at is not None and captured > received_at:
        flags.add("snapshot:CAPTURED_AFTER_RECEIPT")
    return Snapshot(sid, exporter, captured, tuple(devices), discovered, entities, states, tuple(commands), owner, counts,
                    frozenset(flags), frozenset(dropped))


def _devices(raw: list[dict], count) -> tuple[list[dict], set[str]]:
    by_id: dict[str, list[dict]] = {}
    for d in raw:
        did = d.get("id")
        if not isinstance(did, str) or not did:
            count("devices:MISSING_ID")
            continue
        by_id.setdefault(did, []).append(d)
    kept, conflicted = [], set()
    for did, group in by_id.items():
        if all(_same(group[0], g) for g in group[1:]):
            if len(group) > 1:
                count("devices:DUPLICATE_ID_IDENTICAL", len(group) - 1)
            kept.append(group[0])
        else:
            count("devices:DUPLICATE_ID_CONFLICT", len(group))      # neither wins
            conflicted.add(did)
    return kept, conflicted


def _entities(raw: list[dict], device_ids: set[str], conflicted: set[str], count) -> tuple:
    claims: dict[str, list] = {}
    platform: dict[str, str | None] = {}
    for e in raw:
        eid = e.get("entity_id")
        if not isinstance(eid, str) or not eid:
            count("entities:MISSING_ENTITY_ID")
            continue
        did = e.get("device_id") if isinstance(e.get("device_id"), str) else None
        lst = claims.setdefault(eid, [])
        if did not in lst:
            lst.append(did)
        platform.setdefault(eid, e.get("platform") if isinstance(e.get("platform"), str) else None)
    rows = []
    for eid, claimed in claims.items():
        if len(claimed) > 1 or claimed[0] in conflicted:
            count("entities:DEVICE_CONFLICT")
            rows.append(EntityRow(eid, None, tuple(claimed), platform[eid], "DEVICE_CONFLICT"))
        elif claimed[0] in device_ids:
            rows.append(EntityRow(eid, claimed[0], tuple(claimed), platform[eid], "ATTACHED"))
        else:
            count("entities:ORPHAN")
            rows.append(EntityRow(eid, None, tuple(claimed), platform[eid], "ORPHAN"))
    return tuple(rows)


def _states(raw: list[dict], count) -> tuple[tuple, set]:
    """Duplicates are judged before validity, so a malformed copy cannot be used to make its rival the only survivor."""
    by_id: dict[str, list[dict]] = {}
    for s in raw:
        eid = s.get("entity_id")
        if not isinstance(eid, str) or not eid:
            count("states:MISSING_ENTITY_ID")
            continue
        by_id.setdefault(eid, []).append(s)
    kept, dropped = [], set()
    for eid, group in by_id.items():
        if not all(_same(group[0], g) for g in group[1:]):
            count("states:DUPLICATE_ENTITY_CONFLICT", len(group))    # neither wins
            dropped.add(eid)
            continue
        if len(group) > 1:
            count("states:DUPLICATE_ENTITY_IDENTICAL", len(group) - 1)
        s = group[0]
        attrs = s.get("attributes", {})
        dropped.add(eid)
        if not isinstance(attrs, dict):
            count("states:ATTRIBUTES_NOT_AN_OBJECT")
        elif "assumed_state" in attrs and not isinstance(attrs["assumed_state"], bool):
            count("states:ASSUMED_STATE_MALFORMED")              # critique D9: never defaulted to 'measured'
        elif any(f in s and not _time_ok(s[f]) for f in ("last_reported", "last_changed")):
            count("states:TIME_INVALID")                         # critique D10: dropped here, before anything could be ingested
        else:
            dropped.discard(eid)
            kept.append(s)
    return tuple(kept), dropped
