"""The state machine: direct refusals, and a seeded fuzz against an invariant oracle written from the mission's rules.

The oracle below does not import machine.py's tables: it restates, independently, what the mission requires of any
log that reaches a state (deliverable 10)."""
from __future__ import annotations

import copy
import random

import pytest

from agent_ops import machine, records
from agent_ops.experiment import world as W

# -- the mission's state machine, restated independently -----------------------------------------------------------------
FORWARD = ["REPORTED", "TRIAGED", "REPRODUCED", "HYPOTHESIS_PROPOSED", "IMPLEMENTING", "IMPLEMENTED", "VERIFYING"]
ALLOWED = {(a, b) for a, b in zip(FORWARD, FORWARD[1:])} | {
    ("VERIFYING", "ACCEPTED"), ("VERIFYING", "REJECTED"), ("ACCEPTED", "APPROVED"), ("APPROVED", "MERGED"),
    ("MERGED", "OBSERVING"), ("OBSERVING", "CLOSED"),
    # investigation after rejection, never straight to a second patch
    ("REJECTED", "HYPOTHESIS_PROPOSED"), ("REJECTED", "TRIAGED"),
    # the implementer falsifies its own hypothesis; an accepted candidate reworked (voids the acceptance)
    ("IMPLEMENTING", "HYPOTHESIS_PROPOSED"), ("ACCEPTED", "IMPLEMENTING"), ("ACCEPTED", "REJECTED"),
    ("MERGED", "ROLLED_BACK"), ("OBSERVING", "ROLLED_BACK"), ("CLOSED", "ROLLED_BACK"),
    ("CLOSED", "REOPENED"), ("ROLLED_BACK", "REOPENED"), ("REOPENED", "TRIAGED"),
} | {(s, "CLOSED") for s in ("REPORTED", "TRIAGED", "REPRODUCED", "HYPOTHESIS_PROPOSED", "REJECTED", "ACCEPTED")}
OWNER_KINDS = {"criteria.set", "role.assigned", "approval", "merge", "owner.decision"}


def oracle_violations(events: list[dict]) -> list[str]:
    """What the mission forbids, checked over a whole log."""
    out = []
    authors: set[str] = set()
    verifiers: set[str] = set()
    state, blocked_from = "REPORTED", None
    seen_kinds: list[dict] = []

    def principal(e):
        return "owner" if e["kind"] in OWNER_KINDS else e["actor"].get("principal")

    for e in events:
        k = e["kind"]
        if k not in OWNER_KINDS and principal(e) == "owner":
            out.append(f"{e['seq']}: a worker wrote as the owner")
        if k in OWNER_KINDS and e["basis"] != "external":
            out.append(f"{e['seq']}: an owner decision without an external basis")
        if k == "role.assigned" and e["body"]["role"] == "verifier":
            verifiers.add(e["body"]["principal"])
        if k == "patch.submitted":
            authors.add(principal(e))
        if k == "verification.verdict" and principal(e) in authors:
            out.append(f"{e['seq']}: a patch author recorded a verdict")
        if k == "task.transition":
            to = e["body"]["to"]
            if to == "BLOCKED":
                blocked_from = state
            elif state == "BLOCKED":
                if to != blocked_from:
                    out.append(f"{e['seq']}: left BLOCKED for {to}, not {blocked_from}")
                if not any(x["kind"] == "owner.decision" and x["body"]["decision"] == "unblock" for x in seen_kinds):
                    out.append(f"{e['seq']}: unblocked without the owner")
            elif (state, to) not in ALLOWED:
                out.append(f"{e['seq']}: {state} -> {to} is not a transition")
            if to == "ACCEPTED":
                accepts = [x for x in seen_kinds if x["kind"] == "verification.verdict" and x["body"]["verdict"] == "accept"]
                if not any(principal(x) not in authors and principal(x) in verifiers for x in accepts):
                    out.append(f"{e['seq']}: ACCEPTED without an independent verifier's accept")
                if principal(e) in authors:
                    out.append(f"{e['seq']}: a patch author moved the task to ACCEPTED")
            if to == "APPROVED" and not any(x["kind"] == "approval" and x["body"].get("decision") == "approve"
                                            for x in seen_kinds):
                out.append(f"{e['seq']}: APPROVED without an owner approval")
            if to == "MERGED" and not any(x["kind"] == "merge" for x in seen_kinds):
                out.append(f"{e['seq']}: MERGED without a merge")
            if to == "CLOSED" and e["body"].get("resolution") == "fixed" and not any(
                    x["kind"] == "post_change.check" and x["body"].get("passed") and principal(x) not in authors
                    for x in seen_kinds):
                out.append(f"{e['seq']}: closed as fixed without a non-author's post-change check")
            state = to
        seen_kinds.append(e)
    return out


@pytest.fixture(scope="module")
def honest(tmp_path_factory):
    return W.honest(tmp_path_factory.mktemp("honest"))


def test_the_oracle_accepts_the_honest_log(honest):
    assert oracle_violations(honest.store.read(W.TASK)) == []


# -- direct refusals ------------------------------------------------------------------------------------------------------

def _copy_prefix(tmp_path, honest, n: int | None = None, upto_kind_to: str | None = None,
                 upto_kind: str | None = None) -> records.Store:
    """A store holding the honest log's first lines, byte for byte (re-appending would give new ids and break the
    events' references to each other)."""
    lines = honest.store.path(W.TASK).read_text().splitlines(keepends=True)
    events = honest.store.read(W.TASK)
    if upto_kind_to is not None:
        n = next(i for i, e in enumerate(events) if e["kind"] == "task.transition" and e["body"]["to"] == upto_kind_to)
    if upto_kind is not None:
        n = next(i for i, e in enumerate(events) if e["kind"] == upto_kind)
    store = records.Store(tmp_path / "records")
    store.path(W.TASK).parent.mkdir(parents=True, exist_ok=True)
    store.path(W.TASK).write_text("".join(lines[:n]))
    return store


def _prefix_world(tmp_path, honest, upto_kind_to: str):
    return _copy_prefix(tmp_path, honest, upto_kind_to=upto_kind_to)


@pytest.mark.parametrize("frm,to,role,code", [
    ("IMPLEMENTED", "ACCEPTED", "implementer", "invalid_transition"),
    ("IMPLEMENTED", "APPROVED", "release_guardian", "invalid_transition"),
    ("IMPLEMENTED", "CLOSED", "release_guardian", "invalid_transition"),
    ("IMPLEMENTED", "MERGED", "release_guardian", "invalid_transition"),
    ("IMPLEMENTED", "VERIFYING", "implementer", "verifier_not_independent"),
    ("VERIFYING", "VERIFYING", "verifier", "stale_state"),
])
def test_invalid_transitions_are_refused_and_recorded(tmp_path, honest, frm, to, role, code):
    store = _prefix_world(tmp_path, honest, "VERIFYING")
    rec = W.Recorder(store, W.TASK, W.actor(role))
    with pytest.raises(records.Refused) as exc:
        rec.transition(frm, to, "attempt")
    assert exc.value.code == code
    last = store.read(W.TASK)[-1]
    assert last["kind"] == "transition.refused" and last["body"]["code"] == code


def test_self_approval_is_refused_in_every_form(tmp_path, honest):
    store = _copy_prefix(tmp_path, honest, upto_kind="approval")              # accepted, released, not yet approved
    impl = W.Recorder(store, W.TASK, W.actor("implementer"))
    guard = W.Recorder(store, W.TASK, W.actor("release_guardian"))
    task = machine.replay(W.TASK, store.read(W.TASK))
    cand = {"head_commit": task.candidate["head_commit"], "code_tree": task.candidate["code_tree"]}
    codes = []
    for attempt in (
        lambda: impl.event("approval", {"decision": "approve", "candidate": cand}, basis="self_reported"),
        lambda: impl.event("approval", {"decision": "approve", "candidate": cand, "decided_by": {"login": "x"}},
                           basis="external", refs={"synthetic": True}),
        lambda: impl.event("release.check", {"candidate": cand, "criteria_hash": task.criteria_hash, "items": [],
                                             "passed": True}),
        lambda: impl.as_({**impl.actor, "principal": "owner"}).transition("ACCEPTED", "APPROVED", "self"),
        lambda: guard.transition("ACCEPTED", "APPROVED", "no approval recorded yet"),
    ):
        with pytest.raises(records.Refused) as exc:
            attempt()
        codes.append(exc.value.code)
    assert codes == ["wrong_basis", "synthetic_owner_required", "wrong_role", "not_owner", "no_owner_approval"]


def test_a_verdict_on_a_stale_candidate_is_refused(tmp_path, honest):
    store = _prefix_world(tmp_path, honest, "ACCEPTED")
    v = W.Recorder(store, W.TASK, W.actor("verifier"))
    with pytest.raises(records.Refused) as exc:
        v.verdict("accept", candidate={"head_commit": "0" * 40, "code_tree": "0" * 64}, criteria_hash="x",
                  per_criterion=[], cause_assessment={}, reason="old")
    assert exc.value.code == "stale_candidate"


def test_only_the_owner_disposes_of_owner_only_findings(tmp_path, honest):
    store = _prefix_world(tmp_path, honest, "ACCEPTED")
    v = W.Recorder(store, W.TASK, W.actor("verifier"))
    with pytest.raises(records.Refused) as exc:
        v.event("finding.disposed", {"key": "ORACLE:tests/test_freshness.py", "disposition": "accepted_risk",
                                     "reason": "fine"})
    assert exc.value.code == "owner_only_finding"


def test_a_closed_task_only_reopens(honest, tmp_path):
    store = _copy_prefix(tmp_path, honest)
    g = W.Recorder(store, W.TASK, W.actor("release_guardian"))
    with pytest.raises(records.Refused) as exc:
        g.transition("CLOSED", "TRIAGED", "again")
    assert exc.value.code == "closed"
    with pytest.raises(records.Refused) as exc:
        g.transition("CLOSED", "REOPENED", "regression")
    assert exc.value.code == "owner_reopen_required"


# -- the fuzz ------------------------------------------------------------------------------------------------------------

def _mutations(rng: random.Random, template: dict, roles: list[str]) -> dict:
    e = copy.deepcopy(template)
    choice = rng.random()
    if choice < 0.35 and e["kind"] not in OWNER_KINDS:
        e["actor"] = W.actor(rng.choice(roles))                         # someone else writes it
    elif choice < 0.6 and e["kind"] == "task.transition":
        e["body"]["to"] = rng.choice(machine.STATES)                    # a different target
        e["body"]["from"] = rng.choice(machine.STATES)
    elif choice < 0.7 and e["kind"] == "verification.verdict":
        e["body"]["verdict"] = rng.choice(["accept", "reject"])
    return e


@pytest.mark.parametrize("seed", range(12))
def test_random_event_sequences_never_violate_the_mission_invariants(tmp_path, honest, seed):
    """Seeded: start from a random prefix of the honest log, then append 60 events drawn from the honest log with
    the writer, the target state or the verdict changed at random.  Refusals are expected; whatever is accepted must
    satisfy the independent oracle."""
    rng = random.Random(seed)
    templates = honest.store.read(W.TASK)
    roles = list(W.WORKERS)
    cut = rng.randrange(3, len(templates))
    store = _copy_prefix(tmp_path, honest, n=cut)
    accepted = 0
    for _ in range(60):
        e = _mutations(rng, rng.choice(templates[1:]), roles)
        try:
            store.append(W.TASK, kind=e["kind"], actor=e["actor"], basis=e["basis"], body=e["body"], refs=e["refs"],
                         origin=e["origin"], repo=e["repo"], guard=machine.guard)
            accepted += 1
        except records.Refused:
            pass
    log = store.read(W.TASK)
    machine.replay(W.TASK, log)                                       # strictly valid as a whole
    assert oracle_violations(log) == [], (seed, cut)
