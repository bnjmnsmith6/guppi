"""The record store: one append-only, hash-chained JSONL log per task, and its strict reader.

**Where logs live.** One store per clone, outside every candidate worktree: ``$GUPPI_AGENT_RECORDS`` if set, otherwise
``<git common dir>/agent-ops/records`` (the same directory for every worktree of a clone).  Recording therefore never
changes a candidate's tree, and workers in different worktrees append to the same log.  Committed copies under
``dev-records/agent-ops/tasks/`` are made by ``export``: byte-for-byte, and only ever extended (CI checks that a committed
log is a byte prefix of its next version, which is the real tamper evidence; the chain itself is unkeyed).

**Appending.** Each append takes an exclusive ``flock`` on the log, re-reads and validates it, fills in the envelope
(``schema``, ``task_id``, ``seq``, ``prev``, ``ts``, ``event_id``), runs the caller's guard against the log as it is
*now*, and writes one canonical line.  A guard that refuses raises ``Refused``; the store then appends a
``transition.refused`` event recording the attempt (under the same lock) and re-raises.  So a refused attempt is never
silent and never lost.

**Reading.** ``read`` validates every line strictly (canonical form, envelope, ``seq`` = position, ``prev`` = previous
``event_id``, recomputed ``event_id``).  Two events with the same ``seq`` or ``prev`` (a fork) are a validation failure,
never resolved by choosing one.
"""
from __future__ import annotations

import fcntl
import os
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from . import schema
from .correlation import is_task_id

RECORDS_ENV = "GUPPI_AGENT_RECORDS"
EXPORT_DIR = Path("dev-records") / "agent-ops" / "tasks"
ENVELOPE = ("schema", "task_id", "seq", "prev", "event_id", "ts", "kind", "actor", "basis", "refs", "body")


class LogError(ValueError):
    """A log that does not validate."""


@dataclass
class Refused(Exception):
    """A guard refused an event.  ``code`` is stable and machine-readable; ``detail`` explains."""
    code: str
    detail: str

    def __str__(self) -> str:
        return f"{self.code}: {self.detail}"


def default_root(cwd: Path | None = None) -> Path:
    env = os.environ.get(RECORDS_ENV)
    if env:
        return Path(env)
    common = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=cwd or Path.cwd(),
                            capture_output=True, text=True, check=True).stdout.strip()
    return Path(common) / "agent-ops" / "records"


def now_ts() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def validate(lines: list[str], task_id: str) -> list[dict[str, Any]]:
    """The events of a log, each checked strictly.  Raises ``LogError`` naming the first bad line."""
    events: list[dict[str, Any]] = []
    prev = None
    for i, line in enumerate(lines):
        where = f"{task_id} line {i + 1}"
        try:
            ev = schema.parse_line(line)
        except schema.SchemaError as exc:
            raise LogError(f"{where}: {exc}") from None
        if tuple(sorted(ev)) != tuple(sorted(ENVELOPE)):
            raise LogError(f"{where}: envelope fields must be exactly {', '.join(ENVELOPE)}")
        if ev["schema"] != schema.SCHEMA:
            raise LogError(f"{where}: unknown schema {ev['schema']!r}")
        if ev["task_id"] != task_id:
            raise LogError(f"{where}: task_id {ev['task_id']!r} in the log of {task_id}")
        if ev["seq"] != i:
            raise LogError(f"{where}: seq {ev['seq']} at position {i} (a fork, a gap or a reordering)")
        if ev["prev"] != prev:
            raise LogError(f"{where}: prev does not name the previous event (the chain is broken)")
        if schema.event_id(ev) != ev["event_id"]:
            raise LogError(f"{where}: event_id does not match the event's content")
        prev = ev["event_id"]
        events.append(ev)
    return events


def _split(data: bytes, where: str) -> list[str]:
    if not data:
        return []
    if not data.endswith(b"\n"):
        raise LogError(f"{where}: the last line is incomplete (a torn write)")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise LogError(f"{where}: not UTF-8") from None
    return text[:-1].split("\n")


Guard = Callable[[list[dict[str, Any]], dict[str, Any]], None]


class Store:
    def __init__(self, root: Path, clock: Callable[[], str] = now_ts):
        self.root = Path(root)
        self.clock = clock

    def path(self, task_id: str) -> Path:
        if not is_task_id(task_id):
            raise ValueError(f"not a task id: {task_id!r}")
        return self.root / "tasks" / f"{task_id}.jsonl"

    def tasks(self) -> list[str]:
        d = self.root / "tasks"
        return sorted(p.stem for p in d.glob("*.jsonl") if is_task_id(p.stem)) if d.is_dir() else []

    def read(self, task_id: str) -> list[dict[str, Any]]:
        p = self.path(task_id)
        return validate(_split(p.read_bytes(), task_id), task_id) if p.exists() else []

    def append(self, task_id: str, *, kind: str, actor: dict[str, Any], basis: str, body: dict[str, Any],
               refs: dict[str, Any] | None = None, guard: Guard | None = None) -> dict[str, Any]:
        """Append one event and return it.  ``guard(events_so_far, event)`` may raise ``Refused``."""
        p = self.path(task_id)
        p.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(p, os.O_RDWR | os.O_CREAT | os.O_APPEND, 0o644)
        with os.fdopen(fd, "r+b") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            try:
                f.seek(0)
                events = validate(_split(f.read(), task_id), task_id)
                event = self._seal(task_id, events, kind=kind, actor=actor, basis=basis, body=body, refs=refs or {})
                try:
                    if guard is not None:
                        guard(events, event)
                except Refused as refusal:
                    record = self._seal(task_id, events, kind="transition.refused", actor=actor, basis="tool_recorded",
                                        body={"attempted_kind": kind, "attempted_event": event["event_id"],
                                              "attempted_body": body, "code": refusal.code, "detail": refusal.detail},
                                        refs={})
                    self._write(f, record)
                    raise
                self._write(f, event)
                return event
            finally:
                fcntl.flock(f, fcntl.LOCK_UN)

    def _seal(self, task_id: str, events: list[dict[str, Any]], *, kind: str, actor: dict[str, Any], basis: str,
              body: dict[str, Any], refs: dict[str, Any]) -> dict[str, Any]:
        event = {"schema": schema.SCHEMA, "task_id": task_id, "seq": len(events),
                 "prev": events[-1]["event_id"] if events else None, "ts": self.clock(), "kind": kind, "actor": actor,
                 "basis": basis, "refs": refs, "body": body}
        event["event_id"] = schema.event_id(event)
        return event

    @staticmethod
    def _write(f, event: dict[str, Any]) -> None:
        f.write(schema.canonical(event) + b"\n")
        f.flush()
        os.fsync(f.fileno())


def export(store: Store, task_id: str, repo: Path) -> Path:
    """Copy a task's log into ``dev-records/agent-ops/tasks/`` of ``repo``.  Refuses to shorten or alter a log that is
    already there: the committed copy may only be extended."""
    src = store.path(task_id).read_bytes()
    validate(_split(src, task_id), task_id)
    dest = repo / EXPORT_DIR / f"{task_id}.jsonl"
    if dest.exists():
        old = dest.read_bytes()
        if not src.startswith(old):
            raise LogError(f"{task_id}: the committed log is not a prefix of the store's log; refusing to rewrite it")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(src)
    return dest


def is_append_only(old: bytes, new: bytes) -> bool:
    """True when ``new`` extends ``old`` without changing a byte of it (the CI check on committed logs)."""
    return new.startswith(old)
