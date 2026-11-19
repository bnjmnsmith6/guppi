"""R0 inbox and purge (docs/integration/R0-TV-READONLY-SPEC.md, section 5).

The trial directory holds an inbox JSONL of accepted readings only.  Dropped bodies are never stored.  Purge runs at
receiver start and on every append, with no scheduler: records older than 48 hours are removed.  Every purge that
removes anything appends one counts-only line to the erasures log: date only, files removed, records removed, bytes.  No
content, no ids, no states, no time of day.
"""
from __future__ import annotations

import errno
import json
import os
import stat
from datetime import datetime, timezone
from pathlib import Path

from . import defaults as D

OPEN_READ = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
OPEN_APPEND = os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW | os.O_NONBLOCK
OPEN_NEW = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_NONBLOCK


class Refuse(Exception):
    """A planted or unusable file at an inbox path. The receiver maps this to RefuseToStart."""

    def __init__(self, word: str = "inbox"):
        super().__init__(word)
        self.word = word


_DISK_FULL = {errno.ENOSPC}
try:
    _DISK_FULL.add(errno.EDQUOT)
except AttributeError:
    pass


def _disk_full(exc: BaseException) -> bool:
    """True for ENOSPC or EDQUOT, or a Refuse already labeled WRITE_FAIL."""
    if isinstance(exc, Refuse) and exc.word == "WRITE_FAIL":
        return True
    cur = exc
    seen = 0
    while cur is not None and seen < 5:
        if isinstance(cur, OSError) and cur.errno in _DISK_FULL:
            return True
        nxt = cur.__cause__ if isinstance(cur, BaseException) else None
        if nxt is None and isinstance(cur, BaseException):
            nxt = cur.__context__
        cur = nxt
        seen += 1
    return False


def _refuse_write(word: str, exc: OSError) -> Refuse:
    """Disk-full writes are WRITE_FAIL so handle can count them without crashing."""
    err = Refuse("WRITE_FAIL" if _disk_full(exc) else word)
    raise err from exc


def fmt_utc(when: datetime) -> str:
    return when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def fmt_date(when: datetime) -> str:
    """Calendar date only (spec 307), never time of day."""
    return when.astimezone(timezone.utc).strftime("%Y-%m-%d")


def parse_utc(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)


def _check_reg(fd, word: str) -> os.stat_result:
    st = os.fstat(fd)
    if not stat.S_ISREG(st.st_mode) or st.st_mode & 0o077:
        raise Refuse(word)
    return st


def require_regular_or_absent(path: Path, word: str) -> None:
    """Refuse if `path` exists and is not a regular owner-only file. Missing is fine. Never follows a symlink."""
    try:
        os.lstat(path)
    except FileNotFoundError:
        return
    except OSError:
        raise Refuse(word) from None
    read_bytes(path, word, missing_ok=False, max_bytes=1)


def read_bytes(path: Path, word: str = "inbox", *, missing_ok: bool = False, max_bytes: int | None = None) -> bytes:
    try:
        fd = os.open(str(path), OPEN_READ)
    except FileNotFoundError:
        if missing_ok:
            return b""
        raise Refuse(word) from None
    except OSError:
        raise Refuse(word) from None
    try:
        st = _check_reg(fd, word)
        cap = st.st_size if max_bytes is None else min(st.st_size, max_bytes) + 1
        return os.read(fd, cap if cap > 0 else 1)
    finally:
        os.close(fd)


def read_rows(path: Path) -> list:
    """Return parsed lines. Missing is empty. A FIFO, symlink or unreadable file raises Refuse."""
    raw = read_bytes(path, "inbox", missing_ok=True)
    if not raw:
        return []
    rows = []
    for line in raw.decode("utf-8", "replace").splitlines():
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except ValueError:
            rows.append(None)
    return rows


def list_accepted(path: Path) -> list[dict]:
    """Every currently retained accepted reading, in receipt order: seq, kind, state, receipt time.

    Readable from the inbox path without taking the receiver lock, so go-live check 4 can
    snapshot the list while the receiver is running.
    """
    listed = []
    for row in read_rows(path):
        if not isinstance(row, dict):
            continue
        if not all(k in row for k in ("seq", "kind", "state", "received_at")):
            continue
        listed.append({"seq": row["seq"], "kind": row["kind"], "state": row["state"],
                       "received_at": row["received_at"]})
    return listed


def _atomic_write(path: Path, text: str, word: str = "inbox") -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        _refuse_write(word, exc)
    raw = text.encode()
    fd = None
    tmp = None
    last = None
    for _ in range(8):
        candidate = path.with_name(path.name + "." + os.urandom(8).hex() + ".tmp")
        try:
            fd = os.open(str(candidate), OPEN_NEW, 0o600)
            tmp = candidate
            break
        except OSError as exc:
            last = exc
            continue
    if fd is None or tmp is None:
        if isinstance(last, OSError):
            _refuse_write(word, last)
        raise Refuse(word) from last
    wrote = False
    try:
        try:
            _check_reg(fd, word)
            os.write(fd, raw)
            os.fsync(fd)
            wrote = True
        except OSError as exc:
            _refuse_write(word, exc)
    finally:
        try:
            os.close(fd)
        except OSError:
            pass
        if not wrote and tmp is not None:
            try:
                os.unlink(tmp)
            except OSError:
                pass
    try:
        os.replace(str(tmp), str(path))
        os.chmod(path, 0o600)
    except OSError as exc:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise Refuse(word) from exc


def write_rows(path: Path, rows: list[dict]) -> None:
    if not rows:
        if path.exists() or path.is_symlink():
            try:
                path.unlink()
            except OSError as exc:
                raise Refuse("inbox") from exc
        return
    text = "".join(json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n" for row in rows)
    _atomic_write(path, text, "inbox")


def append_erase(erasures_log: Path, *, now: datetime, files_removed: int, records_removed: int, nbytes: int) -> dict:
    record = {
        "ts": fmt_date(now),
        "kind": "erase",
        "files_removed": files_removed,
        "records_removed": records_removed,
        "bytes": nbytes,
    }
    line = json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n"
    try:
        erasures_log.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(erasures_log), OPEN_APPEND, 0o600)
    except OSError as exc:
        _refuse_write("log", exc)
    try:
        _check_reg(fd, "log")
        os.write(fd, line.encode())
        os.fsync(fd)
    except OSError as exc:
        _refuse_write("log", exc)
    finally:
        try:
            os.close(fd)
        except OSError:
            pass
    return record


def _age(row, now: datetime, ahead_max=None):
    """Return the age, or None when the row should be dropped (bad shape or dated too far ahead)."""
    if not isinstance(row, dict):
        return None
    text = row.get("received_at")
    if not isinstance(text, str):
        return None
    try:
        when = parse_utc(text)
    except ValueError:
        return None
    if ahead_max is None:
        ahead_max = D.AHEAD_MAX
    if when - now > ahead_max:
        return None
    return now - when


def purge_tmp(directory: Path) -> int:
    """Unlink leftover *.tmp names in `directory` without following symlinks."""
    removed = 0
    try:
        names = os.listdir(directory)
    except OSError:
        return 0
    for name in names:
        if not name.endswith(".tmp"):
            continue
        path = directory / name
        try:
            os.lstat(path)
            os.unlink(path)
            removed += 1
        except OSError:
            continue
    return removed


def purge(inbox_path: Path, erasures_log: Path, now: datetime, retention=None) -> dict | None:
    """Remove inbox records older than the retention window, future-dated rows, and non-object lines."""
    if retention is None:
        retention = D.INBOX_RETENTION
    purge_tmp(inbox_path.parent)
    rows = read_rows(inbox_path)
    if not rows:
        return None
    kept, removed_bytes = [], 0
    for row in rows:
        age = _age(row, now)
        if isinstance(row, dict):
            line = json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n"
        else:
            line = json.dumps(row, separators=(",", ":"), ensure_ascii=True) + "\n"
        if age is None or age > retention:
            removed_bytes += len(line.encode())
        else:
            kept.append(row)
    removed = len(rows) - len(kept)
    if removed == 0:
        return None
    existed = inbox_path.exists() or inbox_path.is_symlink()
    write_rows(inbox_path, kept)
    files_removed = 1 if existed and not inbox_path.exists() and not inbox_path.is_symlink() else 0
    return append_erase(erasures_log, now=now, files_removed=files_removed, records_removed=removed, nbytes=removed_bytes)


def append_row(inbox_path: Path, row: dict, erasures_log: Path, now: datetime, retention=None) -> dict | None:
    """Append one accepted reading, then purge.  Returns any erase record written by the purge."""
    rows = [r for r in read_rows(inbox_path) if isinstance(r, dict)]
    rows.append(row)
    write_rows(inbox_path, rows)
    return purge(inbox_path, erasures_log, now, retention)
