"""The development-event format ``guppi.agentops.event/1``: canonical JSON, hashing and strict parsing.

Canonical form: UTF-8 JSON with sorted keys, no insignificant whitespace, no NaN or infinity, and integers only (no
floats anywhere, so the bytes, and therefore every hash, are the same in any language).  An event's ``event_id`` is the
sha256 of the canonical form of the event without its ``event_id`` field; ``prev`` is the ``event_id`` before it in the
same chain (``null`` for the first), so the chain is tamper-evident.  The id covers the envelope and ``body_sha256``,
not the body bytes directly, so an owner-approved expunge can drop a body and keep the chain.  It is *not* authenticated: anyone can recompute it
(docs/agent-ops/architecture.md, section 1).
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

SCHEMA = "guppi.agentops.event/1"


class SchemaError(ValueError):
    """An event, or a log line, that is not valid ``guppi.agentops.event/1``."""


def _check_values(value: Any, path: str = "$") -> None:
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return
    if isinstance(value, int):
        return
    if isinstance(value, float):
        raise SchemaError(f"{path}: floats are not allowed (use integers, e.g. milliseconds)")
    if isinstance(value, dict):
        for k, v in value.items():
            if not isinstance(k, str):
                raise SchemaError(f"{path}: object keys must be strings")
            _check_values(v, f"{path}.{k}")
        return
    if isinstance(value, list):
        for i, v in enumerate(value):
            _check_values(v, f"{path}[{i}]")
        return
    raise SchemaError(f"{path}: {type(value).__name__} is not a JSON value")


def canonical(value: Any) -> bytes:
    """The canonical bytes of a JSON value."""
    _check_values(value)
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def body_sha256(body: Any) -> str:
    return sha256(canonical(body))


def event_id(event: dict[str, Any]) -> str:
    """The id of an event: the sha256 of its canonical envelope, which commits to the body only through
    ``body_sha256``.  So a body that must be removed later (a leaked secret) can be replaced by an expunge marker
    while every id and the chain still verify (docs/agent-ops/procedures.md)."""
    return sha256(canonical({k: v for k, v in event.items() if k not in ("event_id", "body")}))


def _no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in pairs:
        if k in out:
            raise SchemaError(f"duplicate key {k!r}")
        out[k] = v
    return out


def _no_constants(name: str) -> Any:
    raise SchemaError(f"{name} is not allowed")


def parse_line(line: str) -> dict[str, Any]:
    """One log line, parsed strictly: duplicate keys, NaN/Infinity and floats are refused, and the line must already be
    in canonical form (so the stored bytes are exactly the hashed bytes)."""
    try:
        value = json.loads(line, object_pairs_hook=_no_duplicates, parse_constant=_no_constants)
    except json.JSONDecodeError as exc:
        raise SchemaError(f"not JSON: {exc.msg}") from None
    if not isinstance(value, dict):
        raise SchemaError("a log line must be a JSON object")
    if canonical(value).decode("utf-8") != line:
        raise SchemaError("line is not in canonical form")
    return value
