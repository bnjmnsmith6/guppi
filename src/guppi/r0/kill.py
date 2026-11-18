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


def is_killed(trial_dir) -> bool:
    """True if a KILL entry exists or the check itself fails.  Never raises."""
    path = _as_path(trial_dir)
    try:
        os.lstat(path)
    except OSError:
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
    (path / KILL_NAME).touch()
