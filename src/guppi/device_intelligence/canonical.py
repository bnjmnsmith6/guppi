"""Canonical JSON and hashing (DI-0-SPEC 2): UTF-8, keys sorted, no insignificant whitespace, no floats."""
from __future__ import annotations

import hashlib
import json
from typing import Any


def _no_floats(x: Any, _open: set[int] | None = None) -> None:
    if isinstance(x, float):
        raise TypeError("canonical JSON carries no floats")
    if not isinstance(x, (dict, list, tuple)):
        return
    # a container that contains itself (directly or through its children) has no JSON form; without this check the walk recursed
    # until RecursionError, which callers that refuse non-canonical input with TypeError/ValueError did not catch
    _open = set() if _open is None else _open
    if id(x) in _open:
        raise TypeError("canonical JSON has no cycles")
    _open.add(id(x))
    try:
        if isinstance(x, dict):
            for k, v in x.items():
                if not isinstance(k, str):
                    raise TypeError("canonical JSON keys are strings")
                _no_floats(v, _open)
        else:
            for v in x:
                _no_floats(v, _open)
    finally:
        _open.discard(id(x))


def canonical_bytes(obj: Any) -> bytes:
    try:
        _no_floats(obj)
        return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")
    except RecursionError:                               # nested deeper than the interpreter allows: no canonical form
        raise TypeError("canonical JSON is nested too deeply") from None


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def digest(obj: Any) -> str:
    return sha256_hex(canonical_bytes(obj))
