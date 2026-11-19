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

import os
import stat
from datetime import datetime, timezone
from pathlib import Path

from . import inbox as I
from . import kill as K


TOMBSTONE_SUFFIX = ".ERASED"


class EraseTrialError(RuntimeError):
    """erase-trial was refused (K2 is missing, or the path is unusable)."""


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
        os.write(fd, text)
        os.fsync(fd)
    finally:
        os.close(fd)


def _walk_tree(path: Path, *, remove: bool) -> tuple[int, int, int]:
    """Count, and optionally unlink, path without following a symlink."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return 0, 0, 0
    if stat.S_ISLNK(st.st_mode) or stat.S_ISREG(st.st_mode) or not stat.S_ISDIR(st.st_mode):
        size = st.st_size if stat.S_ISREG(st.st_mode) else 0
        if remove:
            os.unlink(path)
        return 1, (1 if size else 0), size
    files = records = nbytes = 0
    with os.scandir(path) as it:
        for entry in it:
            f, r, n = _walk_tree(Path(entry.path), remove=remove)
            files += f
            records += r
            nbytes += n
    if remove:
        os.rmdir(path)
    return files + 1, records, nbytes


def erase_trial(trial_dir, *, now: datetime | None = None, erasures_log: Path | None = None) -> dict:
    """`r0 erase-trial`: require K2, write an erase record, delete the trial directory."""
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
    files, records, nbytes = _walk_tree(path, remove=False)
    record = I.append_erase(
        log, now=when, files_removed=max(files, 1), records_removed=max(records, 1), nbytes=nbytes,
    )
    _walk_tree(path, remove=True)
    return record
