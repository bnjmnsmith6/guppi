"""Canonical JSON and hashing (DI-0-SPEC 2): UTF-8, keys sorted, no insignificant whitespace, no floats."""
from __future__ import annotations

import hashlib
import json
from typing import Any


def _no_floats(x: Any) -> None:
    if isinstance(x, float):
        raise TypeError("canonical JSON carries no floats")
    if isinstance(x, dict):
        for k, v in x.items():
            if not isinstance(k, str):
                raise TypeError("canonical JSON keys are strings")
            _no_floats(v)
    elif isinstance(x, (list, tuple)):
        for v in x:
            _no_floats(v)


def canonical_bytes(obj: Any) -> bytes:
    _no_floats(obj)
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def digest(obj: Any) -> str:
    return sha256_hex(canonical_bytes(obj))
