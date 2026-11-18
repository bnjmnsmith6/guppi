"""R0 inbox and purge (docs/integration/R0-TV-READONLY-SPEC.md, section 5).

The trial directory holds an inbox JSONL of accepted readings only.  Dropped bodies are never stored.  Purge runs at
receiver start and on every append, with no scheduler: records older than 48 hours are removed.  Every purge that
removes anything appends one counts-only line to the erasures log: date, files removed, records removed, bytes.  No
content, no ids, no states.
"""
from __future__ import annotations

import json
import os
import stat
from datetime import datetime, timezone
from pathlib import Path

from . import defaults as D


class Refuse(Exception):
    """A receiver path was not a regular file (a FIFO, a device, or an open that failed closed)."""

    def __init__(self, word: str):
        super().__init__(word)
        self.word = word


def _open(path: Path, flags: int, word: str, mode: int = 0o600) -> int:
    try:
        if flags & os.O_CREAT:
            fd = os.open(str(path), flags | os.O_NONBLOCK, mode)
        else:
            fd = os.open(str(path), flags | os.O_NONBLOCK)
    except OSError:
        raise Refuse(word) from None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            os.close(fd)
            raise Refuse(word)
    except Refuse:
        raise
    except OSError:
        os.close(fd)
        raise Refuse(word) from None
    return fd



def fmt_utc(when: datetime) -> str:
    return when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def parse_utc(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)


def read_rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    fd = _open(path, os.O_RDONLY | os.O_NOFOLLOW, "inbox")
    try:
        st = os.fstat(fd)
        data = os.read(fd, st.st_size + 1) if st.st_size else b""
    finally:
        os.close(fd)
    rows = []
    for line in data.decode("utf-8").splitlines():
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    return rows


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    fd = _open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, "inbox", 0o600)
    try:
        os.write(fd, text.encode())
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(str(tmp), str(path))
    os.chmod(path, 0o600)


def write_rows(path: Path, rows: list[dict]) -> None:
    if not rows:
        if path.exists():
            path.unlink()
        return
    text = "".join(json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n" for row in rows)
    _atomic_write(path, text)


def append_erase(erasures_log: Path, *, now: datetime, files_removed: int, records_removed: int, nbytes: int) -> dict:
    record = {
        "ts": fmt_utc(now),
        "kind": "erase",
        "files_removed": files_removed,
        "records_removed": records_removed,
        "bytes": nbytes,
    }
    line = json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n"
    erasures_log.parent.mkdir(parents=True, exist_ok=True)
    fd = _open(erasures_log, os.O_WRONLY | os.O_CREAT | os.O_APPEND, "log", 0o600)
    try:
        os.write(fd, line.encode())
        os.fsync(fd)
    finally:
        os.close(fd)
    return record


def _age(row: dict, now: datetime):
    text = row.get("received_at")
    if not isinstance(text, str):
        return None
    try:
        return now - parse_utc(text)
    except ValueError:
        return None


def purge(inbox_path: Path, erasures_log: Path, now: datetime, retention=None) -> dict | None:
    """Remove inbox records older than the retention window.  Returns the erase record, or None if nothing was removed."""
    if retention is None:
        retention = D.INBOX_RETENTION
    rows = read_rows(inbox_path)
    if not rows:
        return None
    kept, removed_bytes = [], 0
    for row in rows:
        age = _age(row, now)
        line = json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n"
        if age is None or age > retention:
            removed_bytes += len(line.encode())
        else:
            kept.append(row)
    removed = len(rows) - len(kept)
    if removed == 0:
        return None
    existed = inbox_path.is_file()
    write_rows(inbox_path, kept)
    files_removed = 1 if existed and not inbox_path.exists() else 0
    return append_erase(erasures_log, now=now, files_removed=files_removed, records_removed=removed, nbytes=removed_bytes)


def append_row(inbox_path: Path, row: dict, erasures_log: Path, now: datetime, retention=None) -> dict | None:
    """Append one accepted reading, then purge.  Returns any erase record written by the purge."""
    rows = read_rows(inbox_path)
    rows.append(row)
    write_rows(inbox_path, rows)
    return purge(inbox_path, erasures_log, now, retention)
