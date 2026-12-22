"""R0 kill switch (docs/integration/R0-TV-READONLY-SPEC.md, section 6).

Any entry named KILL in the trial directory — file, directory, symlink, unreadable or empty — means stop.  An error
just checking the directory also means killed (fail closed).  `request_stop` is the `r0 stop` action: it creates a KILL
file.  Kill and erase stay separate.

The receiver (this PR) drops every body as KILLED and exits within 5 s.  The adapter and live answers (R0-PR3) use
`adapter_must_stop` and `status_answer`; they must not keep showing the last reading as current.
"""
from __future__ import annotations

import os
from pathlib import Path

KILL_NAME = "KILL"
STOPPED_ANSWER = "R0 is stopped by the owner; no current reading"


def _as_path(trial_dir) -> Path:
    return trial_dir if isinstance(trial_dir, Path) else Path(trial_dir)


def _same_folder(path: Path, dir_fd: int) -> bool:
    """True only when `path` still names the folder `dir_fd` was opened on (same st_dev and st_ino)."""
    try:
        held = os.fstat(dir_fd)
        now = os.stat(path)
    except OSError:
        return False
    if held.st_nlink == 0:   # the held folder was removed (erase-trial)
        return False
    return now.st_dev == held.st_dev and now.st_ino == held.st_ino


def is_killed(trial_dir, dir_fd=None) -> bool:
    """True if a KILL entry exists or the check itself fails.  Never raises.

    With `dir_fd` (the receiver's handle on the folder it started in), a trial path that is missing or now names a
    different folder also counts as killed: `r0 stop && r0 erase-trial && mkdir <trial>` must not revive the old run.
    The KILL entry is then looked up in that same held folder.
    """
    path = _as_path(trial_dir)
    try:
        os.lstat(path)
    except OSError:
        return True
    if dir_fd is not None:
        if not _same_folder(path, dir_fd):
            return True
        try:
            os.lstat(KILL_NAME, dir_fd=dir_fd)
        except FileNotFoundError:
            return not _same_folder(path, dir_fd)
        except OSError:
            return True
        return True
    try:
        os.lstat(path / KILL_NAME)
    except FileNotFoundError:
        return False
    except OSError:
        return True
    return True


def adapter_must_stop(trial_dir) -> bool:
    """The adapter (R0-PR3) must stop reading the inbox when this is True."""
    return is_killed(trial_dir)


def status_answer(trial_dir) -> str | None:
    """Wording for live answers when stopped; None if R0 is running."""
    return STOPPED_ANSWER if is_killed(trial_dir) else None


def request_stop(trial_dir) -> None:
    """`r0 stop`: create a KILL file in the trial directory."""
    path = _as_path(trial_dir)
    # Never follow a symlink named KILL: a dangling one would make touch() create its target (possibly outside the
    # trial folder), and one pointing at a file would change that file.  Any existing KILL entry already means stop.
    try:
        os.lstat(path / KILL_NAME)
        return
    except FileNotFoundError:
        pass
    try:
        fd = os.open(path / KILL_NAME, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_NONBLOCK, 0o666)
    except FileExistsError:   # an entry (possibly a symlink) appeared after the check: it already means stop
        return
    os.close(fd)
