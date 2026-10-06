"""The record store: one append-only, hash-chained JSONL log per task, and its strict reader.

**Where logs live.** One store per clone, outside the repository and outside every worktree: ``$GUPPI_AGENT_RECORDS``
if set, otherwise ``$XDG_STATE_HOME/guppi-agentops/<root commit>`` (``~/.local/state`` when XDG is unset), created with
mode 0700.  Recording therefore never changes a candidate's tree, and code that runs inside a candidate checkout does
not find the store through git.  (A process running as the same user can still write it: separate users or containers
are the stronger boundary, docs/agent-ops/procedures.md.)  Committed copies under ``dev-records/agent-ops/tasks/`` are
made by ``export``, byte for byte, and are only ever extended: CI checks that a committed log is a byte prefix of its
next version (allowing only an owner-approved expunge), which is the real tamper evidence.  The chain itself is
unkeyed: it detects corruption, reordering and naive edits, not a writer that recomputes it.

**Appending.** Each append takes an exclusive ``flock`` on the log, re-reads and validates it, scans the new event for
secrets and personal data, fills in the envelope (``seq``, ``prev``, ``ts``, ``recorder``, ``body_sha256``,
``event_id``), runs the caller's guard against the log as it is *now*, and writes one canonical line.  A refusal, by the
scan or by the guard, is itself appended as ``transition.refused`` under the same lock and then raised, so a refused
attempt is never silent.  A refusal for a secret records only JSON paths and detector names, never the body.

**Reading.** ``read`` validates every line strictly (canonical form, exact envelope, ``seq`` = position, ``prev`` =
previous ``event_id``, recomputed ``body_sha256`` and ``event_id``).  Two events with the same ``seq`` or ``prev`` (a
fork) are a validation failure, never resolved by choosing one.  Files are opened without following symbolic links.

**Expunge.** ``event_id`` commits to the body through ``body_sha256``, so a body that leaked a secret can be replaced
by ``{"expunged": true}`` and the chain still verifies.  That is allowed only where a later owner decision names the
event (``owner.decision`` with ``decision: expunge``); CI checks it (docs/agent-ops/procedures.md).
"""
from __future__ import annotations

import fcntl
import hashlib
import os
import re
import stat
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from . import redact, schema
from .correlation import is_task_id

RECORDS_ENV = "GUPPI_AGENT_RECORDS"
EXPORT_DIR = Path("dev-records") / "agent-ops" / "tasks"
# logs recorded under an earlier version of the rules, at archive/<version>/<task id>.jsonl: history, never replayed
ARCHIVE_DIR = Path("dev-records") / "agent-ops" / "archive"
ENVELOPE = ("schema", "task_id", "seq", "prev", "event_id", "ts", "kind", "actor", "basis", "origin", "repo", "recorder",
            "refs", "body_sha256", "body")
EXPUNGED = {"expunged": True}
MAX_LOG_BYTES = 32 * 1024 * 1024


class LogError(ValueError):
    """A log that does not validate."""


@dataclass
class Refused(Exception):
    """A guard refused an event.  ``code`` is stable and machine-readable; ``detail`` explains."""
    code: str
    detail: str

    def __str__(self) -> str:
        return f"{self.code}: {self.detail}"


_RECORDER: dict[str, Any] = {}


def recorder_identity() -> dict[str, Any]:
    """The software that wrote an event: the package version and a hash of its source files, so events written by a
    recorder later found defective can be identified."""
    if not _RECORDER:
        h = hashlib.sha256()
        pkg = Path(__file__).resolve().parent
        for f in sorted(pkg.rglob("*.py")):
            h.update(f"{f.relative_to(pkg).as_posix()}\0".encode() + hashlib.sha256(f.read_bytes()).digest())
        from . import SCHEMA_VERSION
        _RECORDER.update(name="agentops", schema_version=SCHEMA_VERSION, code_sha256=h.hexdigest())
    return dict(_RECORDER)


def default_root(cwd: Path | None = None) -> Path:
    env = os.environ.get(RECORDS_ENV)
    if env:
        return Path(env)
    root = subprocess.run(["git", "-c", "core.hooksPath=/dev/null", "rev-list", "--max-parents=0", "HEAD"],
                          cwd=cwd or Path.cwd(), capture_output=True, text=True, check=True).stdout.split()[-1]
    state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state")
    return state / "guppi-agentops" / root[:16]


def now_ts() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


_TS = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z")
_HEX64 = re.compile(r"[0-9a-f]{64}")
_KIND = re.compile(r"[a-z][a-z_]{0,30}(?:\.[a-z][a-z_]{0,30}){0,2}")


def validate(lines: list[str], task_id: str) -> list[dict[str, Any]]:
    """The events of a log, each checked strictly.  Raises ``LogError`` naming the first bad line (never its content)."""
    events: list[dict[str, Any]] = []
    prev = None
    for i, line in enumerate(lines):
        where = f"{task_id} line {i + 1}"
        try:
            ev = schema.parse_line(line)
        except schema.SchemaError as exc:
            raise LogError(f"{where}: {exc.args[0].splitlines()[0][:200]}") from None
        if tuple(sorted(ev)) != tuple(sorted(ENVELOPE)):
            raise LogError(f"{where}: envelope fields must be exactly {', '.join(ENVELOPE)}")
        if ev["schema"] != schema.SCHEMA:
            raise LogError(f"{where}: unknown schema")
        if ev["task_id"] != task_id:
            raise LogError(f"{where}: an event of another task in the log of {task_id}")
        if ev["seq"] != i:
            raise LogError(f"{where}: seq at position {i} is not {i} (a fork, a gap or a reordering)")
        if ev["prev"] != prev:
            raise LogError(f"{where}: prev does not name the previous event (the chain is broken)")
        if ev["body"] != EXPUNGED and schema.body_sha256(ev["body"]) != ev["body_sha256"]:
            raise LogError(f"{where}: body does not match body_sha256")
        if schema.event_id(ev) != ev["event_id"]:
            raise LogError(f"{where}: event_id does not match the event's content")
        if not isinstance(ev["ts"], str) or not _TS.fullmatch(ev["ts"]):
            raise LogError(f"{where}: ts is not a UTC timestamp")
        if not isinstance(ev["recorder"], dict) or set(ev["recorder"]) != {"name", "schema_version", "code_sha256"} \
                or ev["recorder"]["name"] != "agentops" or not _HEX64.fullmatch(str(ev["recorder"]["code_sha256"])):
            raise LogError(f"{where}: recorder is not the recorder's identity")
        prev = ev["event_id"]
        events.append(ev)
    approved = {e["body"].get("event_id") for e in events if e["kind"] == "owner.decision"
                and e["body"].get("decision") == "expunge"}
    for ev in events:                            # an expunged body only where a later owner decision names it
        if ev["body"] == EXPUNGED and ev["event_id"] not in approved:
            raise LogError(f"{task_id} line {ev['seq'] + 1}: an expunged body with no owner decision naming it")
    return events


def split_lines(data: bytes, where: str) -> list[str]:
    if not data:
        return []
    if not data.endswith(b"\n"):
        raise LogError(f"{where}: the last line is incomplete (a torn write)")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise LogError(f"{where}: not UTF-8") from None
    return text[:-1].split("\n")


def _open_regular(path: Path, flags: int, mode: int = 0o600) -> int:
    """Open without following a symbolic link, and refuse anything that is not a regular file."""
    fd = os.open(path, flags | os.O_NOFOLLOW | os.O_CLOEXEC, mode)
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise LogError(f"{path.name}: not a regular file")
    return fd


def read_log_bytes(path: Path) -> bytes:
    fd = _open_regular(path, os.O_RDONLY)
    with os.fdopen(fd, "rb") as f:
        if os.fstat(f.fileno()).st_size > MAX_LOG_BYTES:
            raise LogError(f"{path.name}: larger than {MAX_LOG_BYTES} bytes")
        return f.read()


def scan(event: dict[str, Any]) -> list[tuple[str, str]]:
    """Secret and personal-data findings anywhere in an event, envelope included (paths and detector names only)."""
    return redact.find_secrets(event) + redact.find_pii(event)


Guard = Callable[[list[dict[str, Any]], dict[str, Any]], None]


class Store:
    def __init__(self, root: Path, clock: Callable[[], str] = now_ts):
        self.root = Path(root)
        self.clock = clock

    def path(self, task_id: str) -> Path:
        if not is_task_id(task_id):
            raise ValueError("not a task id")
        return self.root / "tasks" / f"{task_id}.jsonl"

    def tasks(self) -> list[str]:
        d = self.root / "tasks"
        return sorted(p.stem for p in d.glob("*.jsonl") if is_task_id(p.stem)) if d.is_dir() else []

    def read(self, task_id: str) -> list[dict[str, Any]]:
        p = self.path(task_id)
        if not os.path.lexists(p):
            return []
        return validate(split_lines(read_log_bytes(p), task_id), task_id)

    def append(self, task_id: str, *, kind: str, actor: dict[str, Any], basis: str, body: dict[str, Any],
               refs: dict[str, Any] | None = None, origin: dict[str, Any] | None = None,
               repo: dict[str, Any] | None = None, guard: Guard | None = None,
               based_on: str | None = None) -> dict[str, Any]:
        """Append one event and return it (see ``decide``).  A refusal is appended and then raised.  A retry under an
        idempotency key returns the event already written, and writes nothing."""
        p = self.path(task_id)
        p.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd = _open_regular(p, os.O_RDWR | os.O_CREAT | os.O_APPEND)
        with os.fdopen(fd, "r+b") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            try:
                f.seek(0)
                events = validate(split_lines(f.read(), task_id), task_id)
                record, refusal = decide(self.clock, task_id, events, kind=kind, actor=actor, basis=basis, body=body,
                                         refs=refs or {}, origin=origin, repo=repo, guard=guard, based_on=based_on)
                if record in events:
                    return record
                self._write(f, record)
                if refusal is not None:
                    raise refusal
                return record
            finally:
                fcntl.flock(f, fcntl.LOCK_UN)

    @staticmethod
    def _write(f, event: dict[str, Any]) -> None:
        f.write(schema.canonical(event) + b"\n")
        f.flush()
        os.fsync(f.fileno())


# Events that change what a decision rests on.  A writer that read the log up to ``based_on`` and decided on that view
# is refused (``stale_view``) when one of these was appended after it: it must re-read and decide again.
GATE_KINDS = ("patch.submitted", "verification.verdict", "criteria.set", "role.assigned", "task.transition",
              "owner.decision", "approval", "merge.observed", "finding.disposed", "hypothesis.status", "review",
              "external.verified")


def seal(clock: Callable[[], str], task_id: str, events: list[dict[str, Any]], *, kind: str, actor: dict[str, Any],
         basis: str, body: dict[str, Any], refs: dict[str, Any], origin: dict[str, Any] | None,
         repo: dict[str, Any] | None) -> dict[str, Any]:
    event = {"schema": schema.SCHEMA, "task_id": task_id, "seq": len(events),
             "prev": events[-1]["event_id"] if events else None, "ts": clock(), "kind": kind, "actor": actor,
             "basis": basis, "origin": origin, "repo": repo, "recorder": recorder_identity(), "refs": refs,
             "body_sha256": schema.body_sha256(body), "body": body}
    event["event_id"] = schema.event_id(event)
    return event


def _scrub_deep(value: Any) -> Any:
    if isinstance(value, str):
        return redact.scrub(value)[0]
    if isinstance(value, dict):
        return {k: (redact.REDACTED if redact.SENSITIVE_KEYS.match(str(k)) and v is not None else _scrub_deep(v))
                for k, v in value.items()}
    if isinstance(value, list):
        return [_scrub_deep(v) for v in value]
    return value


def decide(clock: Callable[[], str], task_id: str, events: list[dict[str, Any]], *, kind: str, actor: dict[str, Any],
           basis: str, body: dict[str, Any], refs: dict[str, Any], origin: dict[str, Any] | None,
           repo: dict[str, Any] | None, guard: Guard | None,
           based_on: str | None) -> tuple[dict[str, Any], Refused | None]:
    """What to write for one attempted event, given the log as it is now: ``(event, None)``, or
    ``(refusal_record, Refused)``.  Every store uses this, so all of them seal, scan, check and refuse alike.

    * Content the recorder captured itself (``tool_recorded``) is redacted in place when the scan finds something, so a
      credential-shaped string in output cannot suppress evidence.  Content a writer supplies is refused, and the
      refusal keeps only JSON paths and detector names.
    * ``based_on`` is the last event the writer read.  A decision taken on a view that a gate-relevant event has since
      changed is refused as ``stale_view``; the writer re-reads and decides again.
    """
    if based_on is not None:
        refs = {**refs, "based_on": based_on}
    if body == EXPUNGED:                         # reserved: only an owner-approved expunge writes the marker
        return (seal(clock, task_id, events, kind="transition.refused", actor=_safe_actor(actor), basis="tool_recorded",
                     refs={"attempt": refs["attempt"]} if isinstance(refs.get("attempt"), str) else {}, origin=None,
                     repo=None, body={"attempted_kind": kind if _KIND.fullmatch(str(kind)) else "<kind>",
                                      "code": "reserved_body", "detail": "the expunge marker is not a body"}),
                Refused("reserved_body", "{\"expunged\": true} is reserved for an owner-approved expunge"))
    key = refs.get("idempotency_key")
    if key is not None:                          # decided under the store's lock, so concurrent retries cannot both write
        prior = [e for e in events if e["refs"].get("idempotency_key") == key and e["kind"] != "transition.refused"]
        if prior:
            if _same_attempt(prior[-1], kind, actor, body):
                return prior[-1], None
            return (seal(clock, task_id, events, kind="transition.refused", actor=_safe_actor(actor),
                         basis="tool_recorded",
                         refs={"attempt": refs["attempt"]} if isinstance(refs.get("attempt"), str) else {},
                         origin=None, repo=None,
                         body={"attempted_kind": kind if _KIND.fullmatch(str(kind)) else "<kind>",
                               "code": "idempotency_conflict", "detail": "the key names a different event"}),
                    Refused("idempotency_conflict", "this idempotency key already names a different event (another "
                                                    "worker, kind or content): use a new key"))
    event = seal(clock, task_id, events, kind=kind, actor=actor, basis=basis, body=body, refs=refs, origin=origin,
                 repo=repo)
    findings = scan(event)
    if findings and basis == "tool_recorded":
        body = _scrub_deep(body)
        event = seal(clock, task_id, events, kind=kind, actor=actor, basis=basis, body=body, refs=refs, origin=origin,
                     repo=repo)
        findings = scan(event)
    if findings:
        paths = sorted({p for p, _ in findings})
        detectors = sorted({d for _, d in findings})
        body = {"attempted_kind": kind if _KIND.fullmatch(str(kind)) else "<kind>", "code": "sensitive_content",
                "paths": paths, "detectors": detectors}
        attempt = {"attempt": refs["attempt"]} if isinstance(refs.get("attempt"), str) else {}
        record = seal(clock, task_id, events, kind="transition.refused", actor=_safe_actor(actor),
                      basis="tool_recorded", refs=attempt, origin=None, repo=None, body=body)
        if scan(record):                         # backstop: the refusal itself must hold nothing it refused
            body = {**body, "paths": sorted({".".join(p.split(".")[:2]) for p in paths})}
            record = seal(clock, task_id, events, kind="transition.refused", actor=_safe_actor(actor),
                          basis="tool_recorded", refs=attempt, origin=None, repo=None, body=body)
            if scan(record):
                body = {**body, "paths": []}
                record = seal(clock, task_id, events, kind="transition.refused", actor=_safe_actor(actor),
                              basis="tool_recorded", refs=attempt, origin=None, repo=None, body=body)
        return record, Refused("sensitive_content", f"{', '.join(detectors)} at {', '.join(body['paths'])}")
    refusal = None
    if based_on is not None:
        ids = [e["event_id"] for e in events]
        if based_on not in ids:
            refusal = Refused("stale_view", "based_on names no event of this log")
        else:
            later = [e for e in events[ids.index(based_on) + 1:] if e["kind"] in GATE_KINDS]
            if later:
                refusal = Refused("stale_view", f"{len(later)} gate-relevant event(s) after the one you read; the "
                                                f"latest is seq {later[-1]['seq']}: re-read and decide again")
    if refusal is None and guard is not None:
        try:
            guard(events, event)
        except Refused as r:
            refusal = r
        except Exception as exc:                 # noqa: BLE001 - a guard that cannot decide refuses, on the record
            refusal = Refused("guard_error", f"the guard could not evaluate this event ({type(exc).__name__}); "
                                             f"it is refused")
    if refusal is not None:
        record = seal(clock, task_id, events, kind="transition.refused", actor=actor, basis="tool_recorded",
                      refs={"attempt": refs["attempt"]} if "attempt" in refs else {}, origin=origin, repo=repo,
                      body={"attempted_kind": kind, "attempted_event": event["event_id"], "attempted_body": body,
                            "code": refusal.code, "detail": refusal.detail})
        return record, refusal
    return event, None


def _same_attempt(prior: dict[str, Any], kind: str, actor: dict[str, Any], body: dict[str, Any]) -> bool:
    """A retry of ``prior``: same kind and writer, and the same content (for a run, the same command and intent: a
    re-executed command never produces the same output twice)."""
    if prior["kind"] != kind or prior["actor"].get("worker_id") != actor.get("worker_id"):
        return False
    if kind == "run":                                  # the same command, intent and subject (commit, tree, oracle)
        subject = lambda b: {k: (b.get("subject") or {}).get(k) for k in ("kind", "commit", "code_tree", "oracle_ref")}  # noqa: E731
        return all(prior["body"].get(k) == body.get(k) for k in ("argv", "intent")) \
            and subject(prior["body"]) == subject(body)
    return prior["body_sha256"] == schema.body_sha256(body)


def _safe_actor(actor: dict[str, Any]) -> dict[str, Any]:
    """The actor fields of a refused event, keeping only those that pass the scan."""
    return {k: v for k, v in actor.items() if not redact.find_secrets(v) and not redact.find_pii(v)}


def export(store: Store, task_id: str, repo: Path) -> Path:
    """Copy a task's log into ``dev-records/agent-ops/tasks/`` of ``repo``.  Refuses to shorten or alter a log that is
    already there (the committed copy may only be extended), and never writes through a symbolic link."""
    src = read_log_bytes(store.path(task_id))
    for ev in validate(split_lines(src, task_id), task_id):
        found = scan(ev)
        if found:
            raise LogError(f"{task_id} seq {ev['seq']}: sensitive content ({', '.join(sorted({d for _, d in found}))}); "
                           f"refusing to export it")
    dest_dir = repo / EXPORT_DIR
    here = Path(repo)
    here.mkdir(parents=True, exist_ok=True)      # the repository root is the caller's; everything below it is checked
    for part in EXPORT_DIR.parts:                # check every component before creating anything
        here = here / part
        if here.is_symlink():
            raise LogError(f"{part}: a symbolic link in the export path")
        if not here.exists():
            here.mkdir(mode=0o755)
        elif not here.is_dir():
            raise LogError(f"{part}: not a directory")
    dest = dest_dir / f"{task_id}.jsonl"
    if os.path.lexists(dest):
        old = read_log_bytes(dest)
        if not src.startswith(old):
            raise LogError(f"{task_id}: the committed log is not a prefix of the store's log; refusing to rewrite it")
    import tempfile
    fd, tmp = tempfile.mkstemp(prefix=f".{task_id}.", suffix=".tmp", dir=dest_dir)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(src)
        os.chmod(tmp, 0o644)
        os.replace(tmp, dest)
    except BaseException:
        if os.path.lexists(tmp):
            os.unlink(tmp)
        raise
    return dest


def is_append_only(old: bytes, new: bytes) -> bool:
    """True when ``new`` extends ``old`` without changing a byte of it (the CI check on committed logs)."""
    return new.startswith(old)


def expunge_line(line: str) -> str:
    """The same event with its body replaced by the expunge marker: ids and the chain still verify."""
    ev = schema.parse_line(line)
    ev["body"] = dict(EXPUNGED)
    return schema.canonical(ev).decode("utf-8")


def append_only_with_expunges(old: bytes, new: bytes, approved: set[str]) -> bool:
    """``new`` extends ``old``, except that lines whose event ids are in ``approved`` may have been expunged."""
    old_lines, new_lines = split_lines(old, "old"), split_lines(new, "new")
    if len(new_lines) < len(old_lines):
        return False
    for a, b in zip(old_lines, new_lines):
        if a == b:
            continue
        ea, eb = schema.parse_line(a), schema.parse_line(b)
        if ea["event_id"] not in approved or eb != {**ea, "body": EXPUNGED}:
            return False
    return True
