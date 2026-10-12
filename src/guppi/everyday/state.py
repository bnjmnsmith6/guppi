"""The lifecycle as a fold over the execution log (design 4.1, 4.3).  The engine applies each record it appends with this same
function, and a restart rebuilds its state by folding the log, so a replay reproduces every state and verdict by construction
(F4) and nothing is held that the log does not say."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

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


def apply(f: Folded, rec: Record) -> None:
    body, rid = rec.body, rec.request_id
    kind = rec.kind
    if kind == "requested":
        f.requests[rid] = Req(rid, body["key"], body["principal"], body["strength"], body["channel"], body["capability"], body["param"],
                              body["action_hash"])
        f.by_key[(body["principal"], body["key"])] = rid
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
        f.consumed.add(body["nonce"])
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
