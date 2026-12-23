"""`r0 erase-trial` (docs/integration/R0-TV-READONLY-SPEC.md, section 6).

Deletes the trial directory after K2 and writes one counts-only erase record.
Does not follow a symlink at the trial path.  Authorizes nothing live.

Before anything is deleted, a persistent stop marker (``<trial>.ERASED``) is
written next to the trial directory, outside the folder being erased.  The
adapter checks it before every read and write, so erasing the folder (and the
KILL file inside it) never undoes the stop, and a running or restarted adapter
never answers from, or recreates, an erased trial.  The marker holds a date
only, no TV data.  Removing it is an owner action.
"""
from __future__ import annotations

import fcntl
import json
import os
import stat
from datetime import datetime, timezone
from pathlib import Path

from . import inbox as I
from . import kill as K


def _write_all(fd: int, data: bytes) -> None:
    """Write all of `data` to `fd`.  os.write may write fewer bytes than asked and return that count; a short write
    is continued from where it stopped.  A return of 0 (or less) is an error, never a retry, so this cannot spin."""
    view = memoryview(data)
    while view:
        n = os.write(fd, view)
        if n <= 0:
            raise OSError("short write returned 0 bytes")
        view = view[n:]


TOMBSTONE_SUFFIX = ".ERASED"


class EraseTrialError(RuntimeError):
    """erase-trial was refused (K2 is missing, or the path is unusable)."""


class EraseTrialFailed(EraseTrialError):
    """A delete failed part-way.  A counts-only ``erase_failed`` line was written and the stop marker kept."""


def tombstone_path(trial_dir) -> Path:
    """The stop marker for this trial, outside the trial directory."""
    path = trial_dir if isinstance(trial_dir, Path) else Path(trial_dir)
    return path.parent / (path.name + TOMBSTONE_SUFFIX)


def is_erased(trial_dir) -> bool:
    """True if the erase marker exists, or the check itself fails (fail closed).  Never raises."""
    try:
        os.lstat(tombstone_path(trial_dir))
    except FileNotFoundError:
        return False
    except OSError:
        return True
    return True


def _write_tombstone(trial_dir: Path, when: datetime) -> None:
    marker = tombstone_path(trial_dir)
    text = ("erased " + I.fmt_date(when) + "\n").encode("ascii")
    try:
        fd = os.open(str(marker), os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    except FileExistsError:
        return
    except OSError as exc:
        if is_erased(trial_dir):
            return
        raise EraseTrialError("could not write the erase marker; nothing was deleted") from exc
    try:
        _write_all(fd, text)
        os.fsync(fd)
    finally:
        os.close(fd)


def _remove_tree(path: Path, tally: dict) -> None:
    """Unlink path without following a symlink, counting only what was actually removed.  Raises OSError."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return
    if stat.S_ISDIR(st.st_mode) and not stat.S_ISLNK(st.st_mode):
        with os.scandir(path) as it:
            entries = [Path(entry.path) for entry in it]
        for child in entries:
            _remove_tree(child, tally)
        os.rmdir(path)
        tally["files"] += 1
        return
    size = st.st_size if stat.S_ISREG(st.st_mode) else 0
    os.unlink(path)
    tally["files"] += 1
    tally["records"] += 1 if size else 0
    tally["bytes"] += size


def _append_failure(log: Path, when: datetime, tally: dict) -> bool:
    """One counts-only ``erase_failed`` line: date and counts of what was removed, no content and no ids.

    Returns True only if that line was written and synced; False if it could not be."""
    record = {"ts": I.fmt_date(when), "kind": "erase_failed", "files_removed": tally["files"],
              "records_removed": tally["records"], "bytes": tally["bytes"]}
    line = json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n"
    try:
        log.parent.mkdir(parents=True, exist_ok=True)
        # O_RDWR so the last byte can be read (os.pread) to see whether an earlier writer left a half line.
        fd = os.open(str(log), (I.OPEN_APPEND & ~os.O_WRONLY) | os.O_RDWR | os.O_NONBLOCK, 0o600)
    except OSError:
        return False
    prior_size = None
    try:
        # erasures.log is shared (receiver, adapter and erase-trial append to it).  Hold an exclusive lock from before
        # the size is read until the fd is closed, so the rollback below can never cut off another writer's record.
        fcntl.flock(fd, fcntl.LOCK_EX)
        I._check_reg(fd, "log")
        prior_size = os.fstat(fd).st_size
        data = line.encode()
        if prior_size > 0 and os.pread(fd, 1, prior_size - 1) != b"\n":
            data = b"\n" + data      # an earlier half line (crash, kill) is closed off instead of fused with this one
        _write_all(fd, data)
        os.fsync(fd)
        return True
    except (OSError, I.Refuse):
        if prior_size is not None:
            # A failed append may have written part of the line.  Cut it back, so the next erase record is not
            # fused onto a half line (which read_rows would read as one malformed line).
            try:
                os.ftruncate(fd, prior_size)
            except OSError:
                pass
        return False
    finally:
        os.close(fd)


def erase_trial(trial_dir, *, now: datetime | None = None, erasures_log: Path | None = None) -> dict:
    """`r0 erase-trial`: require K2, leave the stop marker, delete the trial directory, then record what was removed."""
    path = trial_dir if isinstance(trial_dir, Path) else Path(trial_dir)
    if not K.is_killed(path):
        raise EraseTrialError("r0 erase-trial requires K2 first (a KILL entry)")
    try:
        st = os.lstat(path)
    except OSError as exc:
        raise EraseTrialError("trial directory is unusable") from exc
    if stat.S_ISLNK(st.st_mode):
        raise EraseTrialError("trial directory must not be a symlink")
    if not stat.S_ISDIR(st.st_mode):
        raise EraseTrialError("trial directory is unusable")
    when = now if now is not None else datetime.now(tz=timezone.utc)
    log = Path(erasures_log) if erasures_log is not None else path.parent / "erasures.log"
    _write_tombstone(path, when)
    tally = {"files": 0, "records": 0, "bytes": 0}
    try:
        _remove_tree(path, tally)
    except OSError as exc:
        wrote = _append_failure(log, when, tally)
        raise EraseTrialFailed(
            f"erase-trial stopped part-way after removing {tally['files']} entries; "
            f"{'an erase_failed line was written' if wrote else 'the erase_failed line could NOT be written'} "
            "and the stop marker kept; run it again"
        ) from exc
    # The record is written only after the deletes, with what was actually removed.
    try:
        return I.append_erase(log, now=when, files_removed=tally["files"], records_removed=tally["records"],
                              nbytes=tally["bytes"])
    except I.Refuse as exc:
        raise EraseTrialFailed("the trial was erased, but the erase record could not be written") from exc
