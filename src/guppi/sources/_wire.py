"""Wire-format helpers shared by adapters.  These live with the sources, not the kernel: how bytes are parsed
is a per-source concern, and the kernel defends itself independently of whatever an adapter does."""
from __future__ import annotations

import json
from datetime import datetime
from fractions import Fraction
from typing import Any


def strict_json_loads(payload: bytes) -> Any:
    """json.loads that refuses what the stdlib silently accepts: NaN/Infinity and duplicate object keys.
    Numbers with a fractional part are returned as exact ``Fraction`` (never float)."""
    def no_constant(name: str):
        raise ValueError(f"non-finite JSON constant {name!r}")

    def no_duplicates(pairs):
        out: dict = {}
        for key, value in pairs:
            if key in out:
                raise ValueError(f"duplicate JSON key {key!r}")
            out[key] = value
        return out

    try:
        return json.loads(payload.decode("utf-8"), parse_float=Fraction, parse_constant=no_constant, object_pairs_hook=no_duplicates)
    except RecursionError:
        raise ValueError("JSON nested too deeply") from None     # malformed, refused like any other malformed document


def parse_iso8601(text: str) -> datetime | None:
    """Aware datetime if the text carries an offset or 'Z'; naive if it does not (the kernel will flag that); None if unparseable."""
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def to_jsonable(obj: Any) -> Any:
    """Make parsed values storable as an *annotation* (exactness lives in the raw bytes, not here).
    Nesting too deep for the recursion limit is malformed, refused as ``ValueError`` like ``strict_json_loads`` does."""
    try:
        return _to_jsonable(obj)
    except RecursionError:
        raise ValueError("JSON nested too deeply") from None


def _to_jsonable(obj: Any) -> Any:
    if isinstance(obj, Fraction):
        return int(obj) if obj.denominator == 1 else float(obj)
    if isinstance(obj, dict):
        return {str(k): _to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_to_jsonable(v) for v in obj]
    return obj
