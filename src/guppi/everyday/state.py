"""The lifecycle as a fold over the execution log (design 4.1, 4.3).  The engine applies each record it appends with this same
function, and a restart rebuilds its state by folding the log, so a replay reproduces every state and verdict by construction
(F4) and nothing is held that the log does not say."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Mapping

from .contract import TERMINAL, State
from .log import Record


@dataclass
class Req:
    request_id: str
    key: str
    principal_id: str
    strength: int
    channel: str
    capability: str
    param: str | None
    action_hash: str
    state: State = State.REQUESTED
    reason: str | None = None
    authorization: dict[str, Any] | None = None
    t_issue_us: int | None = None
    n: int | None = None
    baseline: Any = None
    deadline_us: int | None = None
    nonce: str | None = None
    outcome: dict[str, Any] | None = None
    annotations: list[str] = field(default_factory=list)
    late_evidence: list[dict[str, Any]] = field(default_factory=list)
    calls: int = 0

    @property
    def terminal(self) -> bool:
        return self.state in TERMINAL

    @property
    def token(self) -> str:
        if self.state is State.REFUSED:
            return f"Refusal({self.reason})"
        if self.state is State.DENIED:
            return "denied"
        if self.state is State.LAPSED:
            return f"LAPSED({self.reason})"
        if self.state is State.OUTCOME_OBSERVED:
            return self.outcome["detail"]
        if self.state is State.OUTCOME_UNVERIFIED:
            return f"unverified:{self.outcome['detail']}"
        return self.state.value

    def dump(self) -> dict[str, Any]:
        d = dict(self.__dict__)
        d["state"] = self.state.value
        return d


@dataclass
class Folded:
    requests: dict[str, Req] = field(default_factory=dict)
    by_key: dict[tuple[str, str], str] = field(default_factory=dict)       # (principal, idempotency key) -> request id
    consumed: set[str] = field(default_factory=set)                         # nonces consumed at issue_started
    paused: bool = False
    gaps: set[tuple[str, str, int]] = field(default_factory=set)           # (resource, property, episode) already noted
    refusals: int = 0

    def dump(self) -> dict[str, Any]:
        return {"requests": {k: v.dump() for k, v in sorted(self.requests.items())}, "consumed": sorted(self.consumed),
                "paused": self.paused, "gaps": sorted(self.gaps), "refusals": self.refusals}


class IllegalTransition(Exception):
    """A record the lifecycle cannot follow from where the request is.  The fold refuses it, so neither the engine nor a replay of a
    tampered log can reach an actuator call without the request's own recorded authorization (AC3)."""


# the states a request may be in when each kind of record is applied to it
_FROM = {
    "authorized": {State.REQUESTED},
    "denied": {State.REQUESTED},
    "refused": {State.REQUESTED, State.AUTHORIZED},
    "lapsed": {State.REQUESTED, State.AUTHORIZED},
    "issue_started": {State.AUTHORIZED},
    "command_issued": {State.ISSUE_STARTED},
    "issue_failed": {State.ISSUE_STARTED},
    "issue_unknown": {State.ISSUE_STARTED},
    "reconciling": {State.ISSUE_FAILED, State.ISSUE_UNKNOWN},
    "outcome": {State.COMMAND_ISSUED, State.RECONCILING},
    "late_evidence": {State.OUTCOME_UNVERIFIED},
}


def _text(value: Any) -> Any:
    """The text of a string, so a comparison reads what a `str` subclass spells and never its own `__eq__`/`__hash__`."""
    return str.__str__(value) if isinstance(value, str) else value


def _stored(value: Any) -> Any:
    """What the log keeps for a value: `append` stores `canonical(body)` and returns the JSON it wrote, so the pre-write check
    must judge the plain `str`/`int` that will be stored, not a subclass's own comparison methods.  Anything JSON cannot
    represent is left as it is (the append itself refuses it)."""
    if type(value) in (str, int, float, bool) or value is None:
        return value
    if isinstance(value, str):
        return str.__str__(value)
    if isinstance(value, int):
        return int.__int__(value)
    if isinstance(value, float):
        return float.__float__(value)
    try:
        return json.loads(json.dumps(value))
    except (TypeError, ValueError, RecursionError):
        return value


def _key(principal: Any, key: Any) -> tuple[Any, Any]:
    return _text(principal), _text(key)


def _plain_json(value: Any) -> bool:
    """True unless `value` holds a container subclass (a `dict` subclass with its own `items()`, say) anywhere inside it.  `check`
    reads the body once and `append` serializes it again, so a container that can answer differently on a second read could pass
    the pre-write check and still be stored as an illegal record that the log no longer folds.  Plain containers, and `str`/`int`/
    `float` subclasses (read by value), are stored exactly as they read."""
    stack, seen = [value], set()
    while stack:
        v = stack.pop()
        t = type(v)
        if id(v) in seen:
            continue                                    # a cycle: `append` refuses it (ValueError), nothing is written
        seen.add(id(v))
        if t is dict:
            stack.extend(dict.values(v))
        elif t is list or t is tuple:
            stack.extend(v)
        elif isinstance(v, (dict, list, tuple, Mapping)):
            return False
    return True


def check(f: Folded, kind: str, rid: str | None, body: dict[str, Any]) -> None:
    """Raise IllegalTransition unless this record may follow the request's current state.  `issue_started`, the write-ahead record that
    precedes the one actuator call, additionally needs the request to hold its own recorded authorization, unused and unexpired."""
    kind, rid = _text(kind), _text(rid)
    if isinstance(body, Mapping):
        if not _plain_json(body):
            raise IllegalTransition(f"{rid}: {kind} body holding a container subclass is refused before it is written")
        body = {k: _stored(v) for k, v in body.items()}
    if kind == "requested":
        if rid in f.requests or _key(body["principal"], body["key"]) in f.by_key:
            raise IllegalTransition(f"{rid}: a request that already exists")
        return
    if kind not in _FROM:
        return
    if rid is None or rid not in f.requests:
        if kind == "refused" and rid is None:
            return
        raise IllegalTransition(f"{kind} for unknown request {rid!r}")
    r = f.requests[rid]
    if r.state not in _FROM[kind]:
        raise IllegalTransition(f"{rid}: {kind} cannot follow {r.state.value}")
    if kind == "authorized":
        if _text(body["action_hash"]) != _text(r.action_hash):
            raise IllegalTransition(f"{rid}: an authorization for a different action")
        nonce = _text(body["nonce"])
        if any(o.authorization and _text(o.authorization["nonce"]) == nonce for o in f.requests.values()) or nonce in f.consumed:
            raise IllegalTransition(f"{rid}: a nonce that was already granted")
    if kind == "issue_started":
        auth = r.authorization
        if auth is None or _text(body["nonce"]) != _text(auth["nonce"]) or _text(auth["action_hash"]) != _text(r.action_hash):
            raise IllegalTransition(f"{rid}: issue_started without the request's own recorded authorization")
        if _text(body["nonce"]) in f.consumed:
            raise IllegalTransition(f"{rid}: a nonce that was already consumed")
        t_issue, expires = body["t_issue_us"], auth["expires_us"]
        after = int.__gt__(t_issue, expires) if type(t_issue) is int and type(expires) is int else t_issue > expires
        if after:
            raise IllegalTransition(f"{rid}: issue_started after the recorded window")


def apply(f: Folded, rec: Record) -> None:
    body, rid = rec.body, _text(rec.request_id)
    kind = _text(rec.kind)
    check(f, kind, rid, body)
    if isinstance(body, Mapping):
        body = {k: _stored(v) for k, v in body.items()}       # fold what the log stores: plain values
    if kind == "requested":
        f.requests[rid] = Req(rid, body["key"], body["principal"], body["strength"], body["channel"], body["capability"], body["param"],
                              body["action_hash"])
        f.by_key[_key(body["principal"], body["key"])] = rid
        return
    if kind == "paused":
        f.paused = True
        return
    if kind == "resumed":
        f.paused = False
        return
    if kind == "refused" and rid is None:
        f.refusals += 1
        return
    if kind == "evidence_gap":
        f.gaps.add((body["resource_id"], body["property"], body["episode"]))
        return
    if rid is None or rid not in f.requests:
        return                                  # lock reads, lookups, restarts: recorded, not part of a request's lifecycle
    r = f.requests[rid]
    if kind == "refused":
        r.state, r.reason = State.REFUSED, body["reason"]
    elif kind == "denied":
        r.state, r.reason = State.DENIED, body["reason"]
    elif kind == "authorized":
        r.state, r.authorization = State.AUTHORIZED, dict(body)
    elif kind == "lapsed":
        r.state, r.reason = State.LAPSED, body["reason"]
    elif kind == "issue_started":
        r.state = State.ISSUE_STARTED
        r.t_issue_us, r.n, r.baseline, r.deadline_us, r.nonce = body["t_issue_us"], body["n"], body["baseline"], body["deadline_us"], body["nonce"]
        f.consumed.add(_text(body["nonce"]))
        r.calls += 1                            # the write-ahead record is the one permitted attempt (4.4)
    elif kind == "command_issued":
        r.state = State.COMMAND_ISSUED
    elif kind == "issue_failed":
        r.state = State.ISSUE_FAILED
        r.annotations.append("ack_failed")
    elif kind == "issue_unknown":
        r.state = State.ISSUE_UNKNOWN
        r.annotations.append("ack_unknown")
    elif kind == "reconciling":
        r.state = State.RECONCILING
    elif kind == "outcome":
        r.outcome = dict(body)
        r.state = State.OUTCOME_OBSERVED if body["kind"] == "observed" else State.OUTCOME_UNVERIFIED
        r.annotations = sorted(set(r.annotations) | set(body.get("annotations", ())))
    elif kind == "late_evidence":
        r.late_evidence.append(dict(body))
