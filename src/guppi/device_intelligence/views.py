"""The TV example's media-state view (DI-0-SPEC A4; test plan EX-6, EX-8, EX-9).

A Cast media-session state is not a power state: the view never derives a power value, a report older than its freshness limit is
``STALE``, an unavailable entity is ``UNKNOWN`` (never "off"), and owner observations are shown beside it, never used to refresh it.
"""
from __future__ import annotations


def media_state_view(state: dict | None, owner_observations: list[dict], now: int, ttl_s: int) -> dict:
    try:
        observations = list(owner_observations)          # a non-iterable holds no observations
    except TypeError:
        observations = []
    view = {"power": "UNKNOWN",
            "owner_observations": [dict(o, provenance="OWNER_REPORTED") for o in observations if isinstance(o, dict)]}
    if not state or not isinstance(state, dict):         # a state that is not an object is no state
        return {**view, "media_state": None, "status": "UNKNOWN", "last_reported": None}
    value = state.get("state")
    last = state.get("last_reported")
    view.update({"entity_id": state.get("entity_id"), "media_state": value, "last_reported": last})
    if value in (None, "unavailable", "unknown") or not isinstance(last, int) or isinstance(last, bool):   # a bool is not a time
        return {**view, "status": "UNKNOWN"}
    if not _is_number(now) or not _is_number(ttl_s):     # freshness cannot be judged: never CURRENT
        return {**view, "status": "UNKNOWN"}
    return {**view, "status": "CURRENT" if now - last < ttl_s else "STALE"}


def _is_number(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)
