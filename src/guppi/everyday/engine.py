"""The request-to-result lifecycle engine (design 4).

One request has one authorization and at most one actuator call (4.4): the nonce is consumed when the write-ahead record is
written, the actuator port has a single call site in this file, and there is no retry path.  Reconciling only reads evidence.
Every transition is a record in the execution log, applied with the same fold a restart replays."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Protocol

from guppi.kernel import Status

from . import state as st
from .contract import (
    ActuatorLost, ActuatorUnreachable, AuthStrength, Authorization, Bindings, Capability, Channel, Denied, InvalidParameter, Kind, Outcome, Params,
    Principal,
    Refusal, Role, State, StateAnswer, TypedAction,
)
from .interpreter import interpret
from .kernel_reader import KernelReader
from .log import ExecutionLog, to_us
from .lookup import LookupRequest, LookupResult, LookupService, Unavailable
from .policy import POLICY_VERSION, Policy
from .registry import CapabilityRegistry, UnknownCapability
from .verify import Verifier


class Actuator(Protocol):
    def execute(self, action: TypedAction) -> None:
        """Make one call.  Raises ActuatorUnreachable (failed before any acknowledgment) or ActuatorLost (not known whether it arrived)."""


@dataclass(frozen=True)
class RequestView:
    """A read model of one request; `token` is its registered result (design 7.2)."""
    request_id: str
    state: State
    token: str
    action: TypedAction
    outcome: dict[str, Any] | None
    annotations: tuple[str, ...]
    calls: int
    late_evidence: tuple[dict[str, Any], ...]
    authorization: Authorization | None


def _moment(us: int) -> datetime:
    return datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(microseconds=us)


def _text(value: Any) -> Any:
    """A str subclass is read by its text: its own __eq__, __hash__ or conversions are never consulted.  Anything else is unchanged."""
    return str.__str__(value) if isinstance(value, str) else value


def _number(value: Any) -> Any:
    """An int or float subclass is read by its stored number, never by its own __int__ or comparisons."""
    if isinstance(value, int):
        return int.__int__(value)
    if isinstance(value, float):
        return float.__float__(value)
    return value


def _strength(value: Any) -> Any:
    """The strength as the log stores it (``int(strength)``), except that an int or float subclass cannot lie about its value."""
    return int(_number(value)) if isinstance(value, (int, float)) else int(value)


def _same(a: Any, b: Any) -> bool:
    """Equality of two values by their text when both are strings (subclasses included); ordinary equality otherwise."""
    if isinstance(a, str) and isinstance(b, str):
        return str.__eq__(str.__str__(a), str.__str__(b))
    return a == b


def _replayable_key_part(value: Any) -> None:
    """A tuple is stored by the log as a JSON list, which cannot be a dict key when the log is folded or replayed: refuse it before
    anything is written (a list is already refused by the duplicate lookup, before any write)."""
    if isinstance(value, tuple):
        raise TypeError(f"unhashable type: 'list' (stored form of {type(value).__name__})")


class Engine:
    def __init__(self, *, log: ExecutionLog, clock: Callable[[], datetime], registry: CapabilityRegistry, bindings: Bindings,
                 policy: Policy, actuator: Actuator, reader: KernelReader, verifier: Verifier, params: Params | None = None,
                 lookup: LookupService | None = None):
        self._log, self._clock, self._registry, self._bindings = log, clock, registry, bindings
        self._policy, self._actuator, self._reader, self._verifier = policy, actuator, reader, verifier
        self._params = params or Params()
        self._lookup = lookup or LookupService(clock=clock)
        self._f = st.Folded()
        records = log.records()
        for rec in records:
            st.apply(self._f, rec)
        if records:
            self._recover()

    # ------------------------------------------------------------------ plumbing
    def _append(self, kind: str, request_id: str | None, body: dict[str, Any]) -> None:
        st.check(self._f, kind, request_id, body)                       # an impossible record is refused before it is written
        st.apply(self._f, self._log.append(kind, request_id, body))

    def _now(self) -> datetime:
        return self._clock()

    def _recover(self) -> None:
        """A restart: authority does not wait (3.5), and a crash between the write-ahead record and the call is never replayed (4.3)."""
        self._append("restarted", None, {})
        for rid in sorted(self._f.requests):
            r = self._f.requests[rid]
            if r.state in (State.REQUESTED, State.AUTHORIZED):
                self._append("lapsed", rid, {"reason": "restart"})
            elif r.state is State.ISSUE_STARTED:
                self._append("issue_unknown", rid, {"error": "restart_before_acknowledgment"})
                self._append("reconciling", rid, {})
            elif r.state in (State.ISSUE_UNKNOWN, State.ISSUE_FAILED):
                self._append("reconciling", rid, {})

    def view(self, request_id: str) -> RequestView:
        request_id = _text(request_id)
        r = self._f.requests[request_id]
        auth = None
        if r.authorization:
            a = r.authorization
            auth = Authorization(r.request_id, a["action_hash"], a["nonce"], _moment(a["issued_us"]), _moment(a["expires_us"]), a["policy_version"])
        return RequestView(r.request_id, r.state, r.token, TypedAction(Capability(r.capability), r.param), r.outcome, tuple(r.annotations),
                           r.calls, tuple(r.late_evidence), auth)

    def views(self) -> list[RequestView]:
        return [self.view(rid) for rid in sorted(self._f.requests, key=lambda x: int(x[1:]))]

    @property
    def folded(self) -> st.Folded:
        return self._f

    @property
    def paused(self) -> bool:
        return self._f.paused

    # ------------------------------------------------------------------ requested
    def _refuse(self, reason: str, who: Principal, channel: Channel, what: str) -> Refusal:
        self._append("refused", None, {"reason": reason, "principal": who.id, "channel": channel.value, "input": what})
        return Refusal(reason)

    def submit(self, who: Principal, channel: Channel, action: "TypedAction | str", key: str, param: str | None = None) -> "RequestView | Refusal":
        """A typed request.  `action` may be a capability id as text; a free string becomes a capability only by lookup."""
        if channel is not Channel.PRINCIPAL_DIRECT:
            return self._refuse("not_a_principal_channel", who, channel, str(action))     # anything else is data, never a request
        if isinstance(action, str):
            action = str.__str__(action)                          # resolved by its text, never by a subclass's equality
            try:
                spec = self._registry.resolve(action)
            except UnknownCapability as exc:
                return self._refuse("capability_not_registered", who, channel, exc.capability_id)
            try:
                action = TypedAction(spec.capability, param)
            except InvalidParameter:
                return self._refuse("invalid_parameter", who, channel, f"{action}({param})")
        principal_id, key = _text(who.id), _text(key)
        if (principal_id, key) in self._f.by_key:
            prior = self._f.requests[self._f.by_key[(principal_id, key)]]
            if prior.action_hash != action.digest():
                # the key identifies a submission including its typed action (4.4): the same key with a different action is a
                # conflict, never the earlier request (whose view a caller could then authorize and issue)
                return self._refuse("action_mismatch", who, channel, action.canonical())
            if _number(who.strength) < prior.strength:
                # the key identifies a submission by a principal, and a principal is its id plus its AuthStrength (3.5): a caller
                # presenting the same id with a weaker strength is not the duplicate submitter, and the request would be authorized
                # and issued under the strength recorded for the original submitter (3.5, B1, B2).  Refuse; the request is untouched
                return self._refuse("insufficient_strength", who, channel, action.canonical())
            return self.view(prior.request_id)                                               # a duplicate submission is the same request
        if self._f.paused:
            return self._refuse("paused", who, channel, action.canonical())
        if action.capability not in self._bindings.supported:
            return self._refuse("unsupported_capability", who, channel, action.canonical())
        if self._registry.spec(action.capability).kind is not Kind.COMMAND:
            return self._refuse("not_a_command", who, channel, action.canonical())
        _replayable_key_part(key)
        _replayable_key_part(principal_id)
        rid = f"r{sum(1 for _ in self._f.requests) + 1}"
        self._append("requested", rid, {"key": key, "principal": principal_id, "strength": _strength(who.strength), "channel": channel.value,
                                        "capability": action.capability.value, "param": action.param, "action_hash": action.digest()})
        return self.view(rid)

    def say(self, who: Principal, channel: Channel, utterance: str, key: str) -> Any:
        """An utterance, through the deterministic grammar.  Whatever it yields has a `token`."""
        if channel is not Channel.PRINCIPAL_DIRECT:
            return self._refuse("not_a_principal_channel", who, channel, utterance)
        parsed = interpret(utterance)
        if parsed is None:
            return self._refuse("unsupported_request", who, channel, utterance)
        if isinstance(parsed, tuple):
            topic, subject, scope = parsed
            return self.lookup(who, channel, LookupRequest(topic, subject, scope, who.id))
        if parsed.capability is Capability.LOCK_STATE_READ:
            return self.read_lock(who, channel)
        return self.submit(who, channel, parsed, key)

    # ------------------------------------------------------------------ authorized
    def authorize(self, request_id: str) -> RequestView:
        request_id = _text(request_id)                   # looked up and recorded under the same text
        r = self._f.requests[request_id]
        if r.state is not State.REQUESTED:
            return self.view(request_id)
        who = Principal(r.principal_id, AuthStrength(r.strength))
        decision = self._policy.decide(who, Capability(r.capability))
        if not decision.allow:
            self._append("denied", request_id, {"reason": decision.reason})
            return self.view(request_id)
        now = self._now()
        nonce = hashlib.sha256(f"{request_id}:{r.action_hash}:{to_us(now)}:{len(self._f.requests)}".encode()).hexdigest()[:16]
        self._append("authorized", request_id, {"nonce": nonce, "action_hash": r.action_hash, "issued_us": to_us(now),
                                                "expires_us": to_us(now + timedelta(seconds=self._params.auth_window_s)),
                                                "policy_version": POLICY_VERSION})
        return self.view(request_id)

    # ------------------------------------------------------------------ command issued
    def issue(self, request_id: str, *, authorization: Authorization | None = None, confirmed_action_hash: str | None = None) -> "RequestView | Refusal":
        """Issue the command.  The only authorization that counts is the one recorded for this request by `authorize()`: a presented
        `Authorization` is a claim that must repeat that record exactly, and is never a source of any field used below."""
        request_id = _text(request_id)                   # looked up and recorded under the same text
        r = self._f.requests[request_id]
        if r.state not in (State.REQUESTED, State.AUTHORIZED):
            return self.view(request_id)                                                     # terminal, or already issued: nothing more to do
        if authorization is not None and _text(authorization.nonce) in self._f.consumed:
            return self._refuse_request(request_id, "nonce_consumed")
        if (authorization is not None and not _same(authorization.action_hash, r.action_hash)) or \
                (confirmed_action_hash is not None and not _same(confirmed_action_hash, r.action_hash)):
            return self._refuse_request(request_id, "action_mismatch")
        recorded = r.authorization
        if r.state is not State.AUTHORIZED or recorded is None:
            return self._refuse_request(request_id, "no_authorization")                      # nothing the caller presents can stand in for it
        if authorization is not None and not self._repeats(authorization, r.request_id, recorded):
            return self._refuse_request(request_id, "authorization_mismatch")
        nonce, expires_us = recorded["nonce"], recorded["expires_us"]
        now = self._now()
        who = Principal(r.principal_id, AuthStrength(r.strength))
        lapse = None                                                                         # authority does not wait: re-checked now
        if self._f.paused:
            lapse = "paused"
        elif to_us(now) > expires_us:
            lapse = "window_expired"
        elif not self._policy.decide(who, Capability(r.capability)).allow:
            lapse = "grant_revoked"
        if lapse:
            self._append("lapsed", request_id, {"reason": lapse})
            return self.view(request_id)
        capability = Capability(r.capability)
        deadline = now + timedelta(seconds=self._params.settle_s[capability])
        self._append("issue_started", request_id, {"t_issue_us": to_us(now), "n": self._reader.last_seq,
                                                   "baseline": self._verifier.baseline(capability, now), "deadline_us": to_us(deadline), "nonce": nonce})
        try:
            self._actuator.execute(TypedAction(capability, r.param))                         # the one call site (boundary test 10)
        except ActuatorUnreachable as exc:
            self._append("issue_failed", request_id, {"error": str(exc)})
            self._append("reconciling", request_id, {})
        except ActuatorLost as exc:
            self._append("issue_unknown", request_id, {"error": str(exc)})
            self._append("reconciling", request_id, {})
        else:
            self._append("command_issued", request_id, {})
        return self.view(request_id)

    @staticmethod
    def _repeats(presented: Authorization, request_id: str, recorded: dict[str, Any]) -> bool:
        return (_same(presented.request_id, request_id) and _same(presented.nonce, recorded["nonce"]) and _same(presented.action_hash, recorded["action_hash"])
                and to_us(presented.issued_at) == recorded["issued_us"] and to_us(presented.expires_at) == recorded["expires_us"]
                and _same(presented.policy_version, recorded["policy_version"]))

    def _refuse_request(self, request_id: str, reason: str) -> Refusal:
        self._append("refused", request_id, {"reason": reason})
        return Refusal(reason)

    def run(self, who: Principal, channel: Channel, action: TypedAction, key: str) -> "RequestView | Refusal":
        """submit, authorize and issue in one go: the ordinary path when nothing intervenes."""
        sub = self.submit(who, channel, action, key)
        if isinstance(sub, Refusal):
            return sub
        sub = self.authorize(sub.request_id)
        return self.issue(sub.request_id) if sub.state is State.AUTHORIZED else sub

    # ------------------------------------------------------------------ outcome
    def evaluate_due(self) -> list[RequestView]:
        """Verdicts for every issued command whose settle deadline has passed, late-evidence notes for earlier unverified ones, and
        evidence-gap notes.  Deterministic: requests are visited in order."""
        now = self._now()
        done: list[RequestView] = []
        for rid in sorted(self._f.requests, key=lambda x: int(x[1:])):
            r = self._f.requests[rid]
            if r.state in (State.COMMAND_ISSUED, State.RECONCILING) and to_us(now) >= r.deadline_us:
                outcome: Outcome = self._verifier.verdict(r, now)
                self._append("outcome", rid, outcome.to_json())
                done.append(self.view(rid))
            elif r.state is State.OUTCOME_UNVERIFIED and not r.late_evidence and r.outcome["detail"] == "no_post_issue_evidence":
                late = self._verifier.late_evidence(r, now)
                if late:
                    self._append("late_evidence", rid, late)
        self.note_gaps()
        return done

    def note_gaps(self) -> None:
        """5.5: record, once per episode, that a registered resource has gone STALE (a renamed or removed entity ages silently)."""
        now = self._now()
        for b in self._bindings.roles.values():
            proj = self._reader.project(b.resource_id, b.property, now=now)
            if proj.status is Status.STALE and proj.last_observed is not None:
                episode = to_us(proj.last_observed[1])
                if (b.resource_id, b.property, episode) not in self._f.gaps:
                    self._append("evidence_gap", None, {"resource_id": b.resource_id, "property": b.property, "episode": episode,
                                                        "note": "no_reports_since"})

    # ------------------------------------------------------------------ reads
    def read_lock(self, who: Principal, channel: Channel) -> "StateAnswer | Denied | Refusal":
        if channel is not Channel.PRINCIPAL_DIRECT:
            return self._refuse("not_a_principal_channel", who, channel, Capability.LOCK_STATE_READ.value)
        decision = self._policy.decide(Principal(_text(who.id), _number(who.strength)), Capability.LOCK_STATE_READ)
        if not decision.allow:
            self._append("lock_read", None, {"principal": who.id, "result": "denied", "reason": decision.reason})
            return Denied(decision.reason)
        b = self._bindings.role(Role.LOCK_STATE)
        now = self._now()
        proj = self._reader.project(b.resource_id, b.property, now=now)
        value = proj.estimate if proj.status in (Status.KNOWN, Status.ESTIMATED) else None
        last = None if proj.last_observed is None else str(proj.last_observed[0])
        gap = any(g[0] == b.resource_id and g[1] == b.property for g in self._f.gaps) and proj.status is Status.STALE
        answer = StateAnswer(None if value is None else str(value), proj.status.value, last, tuple(u.value for u in proj.uncertainties), gap)
        self._append("lock_read", None, {"principal": who.id, "result": answer.token})
        return answer

    def lookup(self, who: Principal, channel: Channel, request: LookupRequest) -> "LookupResult | Unavailable | Refusal":
        """A current-information lookup.  Not a command: a household pause does not stop it (E7), and nothing from it reaches the kernel."""
        if channel is not Channel.PRINCIPAL_DIRECT:
            return self._refuse("not_a_principal_channel", who, channel, "lookup")
        if not self._policy.decide(who, Capability.INFO_LOOKUP).allow:
            return self._refuse("lookup_not_allowed", who, channel, "lookup")
        result = self._lookup.lookup(request)
        self._append("lookup", None, {"principal": who.id, "topic": request.topic.value, "subject": request.subject.value, "result": result.token})
        return result

    # ------------------------------------------------------------------ household pause
    def pause(self) -> None:
        """Cancels everything pending and refuses new commands; reads of nonsensitive information continue."""
        self._append("paused", None, {})
        for rid in sorted(self._f.requests):
            if self._f.requests[rid].state in (State.REQUESTED, State.AUTHORIZED):
                self._append("lapsed", rid, {"reason": "paused"})

    def resume(self) -> None:
        self._append("resumed", None, {})

