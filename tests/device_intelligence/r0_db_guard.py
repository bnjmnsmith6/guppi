"""Hook sqlite3.connect: the R0 kernel DB path may be opened only from guppi.r0.

Installed automatically for tests under tests/device_intelligence/r0/.  To hook the 7 raw
readers' own tests (F8 forbids editing tests/conftest.py from this milestone):

    pytest --override-ini=confcutdir=tests/device_intelligence tests/eligibility tests/everyday tests/expectations tests/corroboration

or prepend this module via PYTHONPATH and ``import r0_db_guard; r0_db_guard.install()``.
"""
from __future__ import annotations

import inspect
import sqlite3
from pathlib import Path

_REAL = sqlite3.connect
_R0_NAMES = {"r0-kernel.sqlite"}


def _is_r0_db(path) -> bool:
    text = str(path)
    name = Path(text).name
    if name in _R0_NAMES:
        return True
    parts = Path(text).parts
    return "guppi-r0" in parts or any(str(p).startswith("trial-") for p in parts)


def _opened_from_r0() -> bool:
    for frame in inspect.stack():
        mod = frame.frame.f_globals.get("__name__") or ""
        if mod == "guppi.r0" or mod.startswith("guppi.r0."):
            return True
    return False


def connect(path, *args, **kwargs):
    if _is_r0_db(path) and not _opened_from_r0():
        raise AssertionError(f"R0 kernel DB opened outside guppi.r0: {path!s}")
    return _REAL(path, *args, **kwargs)


def install():
    sqlite3.connect = connect


def uninstall():
    sqlite3.connect = _REAL
