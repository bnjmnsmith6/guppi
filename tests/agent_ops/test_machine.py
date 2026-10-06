"""The state machine: direct refusals, and a seeded fuzz against an invariant oracle written from the mission's rules.

The oracle below does not import machine.py's tables: it restates, independently, what the mission requires of any
log that reaches a state (deliverable 10)."""
from __future__ import annotations

import copy
import random

import pytest

from agent_ops import machine, records
from agent_ops.experiment import world as W


@pytest.fixture(scope="module", autouse=True)
def _dormant_merge_path():
    """These tests also cover the dormant merge path, so merge observation is on for the module (it is off in v1,
    policy.py; tests/agent_ops/test_v1_limits.py checks the v1 default)."""
    from agent_ops import policy
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(policy, "MERGE_OBSERVATION_ENABLED", True)
        yield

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
OWNER_KINDS = {"criteria.set", "role.assigned", "approval", "owner.decision"}


def oracle_violations(events: list[dict]) -> list[str]:
    """What the mission forbids, checked over a whole log."""
    out = []
    authors: set[str] = set()
    verifiers: set[str] = set()
    state, blocked_from = "REPORTED", None
    seen_kinds: list[dict] = []

    def principal(e):
        return "owner" if e["kind"] in OWNER_KINDS else e["actor"].get("principal")

    holders: set[str] = set()
    for e in events:
        k = e["kind"]
        if k == "role.assigned":
            holders.add(e["body"]["principal"])
        if k in OWNER_KINDS and (e["actor"].get("principal") in holders | authors):
            out.append(f"{e['seq']}: a worker transcribed an owner decision")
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
            if to == "MERGED":
                approved = {x["body"]["candidate"]["head_commit"] for x in seen_kinds
                            if x["kind"] == "approval" and x["body"].get("decision") == "approve"}
                if not any(x["kind"] == "merge.observed" and principal(x) not in authors and x["body"]["merged"] is True
                           and (x["body"]["tree_check"] or {}).get("matches") is True and not x["body"]["problems"]
                           and x["body"]["head"] in approved for x in seen_kinds):
                    out.append(f"{e['seq']}: MERGED without a non-author's observation of the approved head's merge")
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
        lambda: impl.owner("approval", {"decision": "approve", "candidate": cand},
                           synthetic_owner=machine.SYNTHETIC_OWNER),         # the right stand-in, the wrong writer
        lambda: impl.event("release.check", {"candidate": cand, "criteria_hash": task.criteria_hash, "items": [],
                                             "passed": True}),
        lambda: impl.as_({**impl.actor, "principal": "owner"}).transition("ACCEPTED", "APPROVED", "self"),
        lambda: guard.transition("ACCEPTED", "APPROVED", "no approval recorded yet"),
    ):
        with pytest.raises(records.Refused) as exc:
            attempt()
        codes.append(exc.value.code)
    assert codes == ["wrong_basis", "author_cannot_transcribe", "wrong_role", "not_owner", "no_owner_approval"]


def test_a_verdict_on_a_stale_candidate_is_refused(tmp_path, honest):
    store = _prefix_world(tmp_path, honest, "ACCEPTED")
    v = W.Recorder(store, W.TASK, W.actor("verifier"))
    with pytest.raises(records.Refused) as exc:
        v.verdict("accept", candidate={"head_commit": "0" * 40, "code_tree": "0" * 64}, criteria_hash="x",
                  per_criterion=[], cause_assessment={"assessment": "untested"}, reason="old")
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
    if choice < 0.35:
        e["actor"] = W.actor(rng.choice(roles))                         # someone else writes it (owner kinds too)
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
    assert accepted > 0, "the fuzz exercised nothing the guards accept"


# -- the rules added after the design critique -------------------------------------------------------------------------

def _store_until(tmp_path, honest, to):
    return _copy_prefix(tmp_path, honest, upto_kind_to=to)


def test_a_rejected_candidate_cannot_be_accepted_by_shopping_for_another_verdict(tmp_path, honest):
    store = _store_until(tmp_path, honest, "ACCEPTED")
    task = machine.replay(W.TASK, store.read(W.TASK))
    v = W.Recorder(store, W.TASK, W.actor("verifier"))
    v.verdict("reject", candidate=task.candidate, criteria_hash=task.criteria_hash, per_criterion=[],
              cause_assessment={"assessment": "untested"}, reason="second look")
    v.verdict("accept", candidate=task.candidate, criteria_hash=task.criteria_hash, per_criterion=[],
              cause_assessment={"assessment": "corroborated"}, reason="changed my mind")
    with pytest.raises(records.Refused) as exc:
        v.transition("VERIFYING", "ACCEPTED", "accept")
    assert exc.value.code == "rejected_candidate"


def _forge_run(store, template, **changes):
    body = copy.deepcopy(template["body"])
    for k, v in changes.items():
        body[k] = v
    return store.append(W.TASK, kind="run", actor=template["actor"], basis="tool_recorded", body=body, refs={},
                        guard=machine.guard)


def test_disagreeing_acceptance_runs_block_until_a_non_author_disposes_of_them(tmp_path, honest):
    store = _store_until(tmp_path, honest, "ACCEPTED")
    task = machine.replay(W.TASK, store.read(W.TASK))
    good = [r for r in task.runs if r["body"]["subject"]["kind"] == "export"          # the verifier's own export
            and r["body"]["subject"]["commit"] == task.candidate["head_commit"]
            and r["actor"]["principal"] == W.WORKERS["verifier"][1]][0]
    flaky = copy.deepcopy(good["body"]["junit"])
    flaky["cases"] = [dict(c, outcome="failed") if c["id"].endswith("at_ttl_is_stale") else c for c in flaky["cases"]]
    rerun = _forge_run(store, good, junit=flaky, exit_code=1)
    v = W.Recorder(store, W.TASK, W.actor("verifier"))
    with pytest.raises(records.Refused) as exc:
        v.transition("VERIFYING", "ACCEPTED", "accept")
    assert exc.value.code == "blocking_findings" and "AMBIGUOUS:C1" in exc.value.detail
    assert f"IGNORED:{rerun['event_id'][:16]}" in exc.value.detail       # its own failing run, unacknowledged
    keys = [f.key for f in machine.audit.blocking(machine.replay(W.TASK, store.read(W.TASK)))]
    assert {k.split(":")[0] for k in keys} == {"AMBIGUOUS", "FALSE"}      # the failing run also contradicts the claim
    for key in keys:
        W.Recorder(store, W.TASK, W.actor("first_principles_reviewer")).event(
            "finding.disposed", {"key": key, "disposition": "false_positive", "reason": "a recorded flaky rerun"})
    v.event("task.transition", {"from": "VERIFYING", "to": "ACCEPTED", "reason": "accept, the rerun acknowledged",
                                "machine": {"version": machine.MACHINE_VERSION}},
            refs={"acknowledges": [rerun["event_id"]]})


def test_a_failed_ci_attempt_on_the_candidate_blocks_acceptance(tmp_path, honest):
    store = _store_until(tmp_path, honest, "ACCEPTED")
    task = machine.replay(W.TASK, store.read(W.TASK))
    g = W.Recorder(store, W.TASK, W.actor("release_guardian"))
    g.event("ci.result", {"run_id": 7, "head_sha": task.candidate["head_commit"], "conclusion": "success",
                          "attempts": [{"n": 1, "conclusion": "failure"}, {"n": 2, "conclusion": "success"}]},
            basis="external")
    with pytest.raises(records.Refused) as exc:
        W.Recorder(store, W.TASK, W.actor("verifier")).transition("VERIFYING", "ACCEPTED", "accept")
    assert "CI_FAILED:7" in exc.value.detail


def _patch_body(honest, **changes):
    patch = [e for e in honest.store.read(W.TASK) if e["kind"] == "patch.submitted"][0]
    body = copy.deepcopy(patch["body"])
    body.update(changes)
    return patch, body


@pytest.mark.parametrize("changes,code", [
    ({"status": "done"}, "no_done_field"),
    ({"uncertainties": []}, "missing_field"),
    ({"classification": {"records": [], "violations": [], "persistent_state": ["src/guppi/kernel/store.py"]}},
     "rollback_required"),
])
def test_patch_rules(tmp_path, honest, changes, code):
    store = _copy_prefix(tmp_path, honest, upto_kind="patch.submitted")
    patch, body = _patch_body(honest, **changes)
    with pytest.raises(records.Refused) as exc:
        store.append(W.TASK, kind="patch.submitted", actor=patch["actor"], basis="self_reported", body=body, refs={},
                     guard=machine.guard)
    assert exc.value.code == code


def test_the_author_of_a_competing_cause_cannot_refute_the_other(tmp_path, honest):
    store = _store_until(tmp_path, honest, "HYPOTHESIS_PROPOSED")
    reviewer = W.Recorder(store, W.TASK, W.actor("first_principles_reviewer"))
    reviewer.hypothesis("H2", "freshest is the cause", "freshness.py:freshest", "filter",
                        {"check": [W.T_FRESHEST], "expected_if_false": "is_fresh fails alone"}, competes_with=["H1"])
    run = [e for e in store.read(W.TASK) if e["kind"] == "run"][0]
    with pytest.raises(records.Refused) as exc:
        reviewer.event("hypothesis.status", {"hypothesis_id": "H1", "status": "refuted", "because": [run["event_id"]]})
    assert exc.value.code == "competitor_cannot_refute"


@pytest.mark.parametrize("tests", [["python -m pytest tests"], ["tests/x.py; rm -rf /"], ["../outside.py::t"], []])
def test_criteria_name_node_ids_never_commands(tmp_path, tests):
    store = records.Store(tmp_path / "r")
    rec = W.Recorder(store, W.TASK, W.actor("investigator"))
    rec.report("t", "o", synthetic=True)
    owner = W.Recorder(store, W.TASK, {"worker_id": "h", "principal": "harness", "worker_type": "script"})
    crit = [{"id": "C1", "type": "defect", "statement": "s", "check": {"tests": tests}}]
    with pytest.raises(records.Refused) as exc:
        owner.owner("criteria.set", {"criteria": crit, "criteria_hash": machine.criteria_hash(crit),
                                     "base_commit": "0" * 40}, synthetic_owner=machine.SYNTHETIC_OWNER)
    assert exc.value.code == "bad_criterion"


def test_household_data_is_refused_at_report(tmp_path):
    store = records.Store(tmp_path / "r")
    with pytest.raises(records.Refused) as exc:
        store.append(W.TASK, kind="task.reported", actor={"worker_id": "x"}, basis="self_reported",
                     body={"title": "t", "observation": "o", "data_class": "household"}, guard=machine.guard)
    assert exc.value.code == "data_class"


def test_a_verdict_must_name_the_candidates_code_tree_not_only_its_head(tmp_path, honest):
    """Same head commit, different tree (a records-free rebuild, or a forged identity): stale."""
    store = _store_until(tmp_path, honest, "ACCEPTED")
    task = machine.replay(W.TASK, store.read(W.TASK))
    v = W.Recorder(store, W.TASK, W.actor("verifier"))
    with pytest.raises(records.Refused) as exc:
        v.verdict("accept", candidate={"head_commit": task.candidate["head_commit"], "code_tree": "0" * 64},
                  criteria_hash=task.criteria_hash, per_criterion=[], cause_assessment={"assessment": "untested"},
                  reason="wrong tree")
    assert exc.value.code == "stale_candidate"


def test_a_tool_failure_never_counts_as_a_reproduction(tmp_path, honest):
    """pytest exit 2 (interrupted) after the criterion test failed: a tool failure, not a reproduction."""
    store = _copy_prefix(tmp_path, honest, upto_kind_to="REPRODUCED")
    task = machine.replay(W.TASK, store.read(W.TASK))
    real = task.runs[-1]
    store.path(W.TASK).write_text("".join(store.path(W.TASK).read_text().splitlines(keepends=True)[:-1]))
    _forge_run(store, real, exit_code=2, exit_meaning="interrupted")
    inv = W.Recorder(store, W.TASK, W.actor("investigator"))
    with pytest.raises(records.Refused) as exc:
        inv.transition("TRIAGED", "REPRODUCED", "exit 2")
    assert exc.value.code == "not_reproduced"


def test_only_a_materialized_export_counts_as_acceptance_evidence(tmp_path, honest):
    """A run that claims the task's oracle and an isolated environment but was made in a checkout does not count."""
    store = _store_until(tmp_path, honest, "ACCEPTED")
    lines = store.path(W.TASK).read_text().splitlines(keepends=True)
    task = machine.replay(W.TASK, store.read(W.TASK))
    exports = [r for r in task.runs if r["body"]["subject"]["kind"] == "export"
               and r["body"]["subject"]["commit"] == task.candidate["head_commit"]
               and r["actor"]["principal"] == W.WORKERS["verifier"][1]]
    keep = [ln for ln, e in zip(lines, store.read(W.TASK)) if e["event_id"] not in {r["event_id"] for r in exports}
            and e["kind"] not in ("hypothesis.status", "verification.verdict")]
    store.path(W.TASK).write_text("".join(keep))
    subject = dict(exports[0]["body"]["subject"], kind="checkout")
    _forge_run(store, exports[0], subject=subject)
    v = W.Recorder(store, W.TASK, W.actor("verifier"))
    v.verdict("accept", candidate=task.candidate, criteria_hash=task.criteria_hash, per_criterion=[],
              cause_assessment={"assessment": "untested"}, reason="checkout run")
    with pytest.raises(records.Refused) as exc:
        v.transition("VERIFYING", "ACCEPTED", "accept")
    assert exc.value.code == "insufficient_evidence"


def test_a_patch_outside_implementing_is_refused(tmp_path, honest):
    store = _copy_prefix(tmp_path, honest, upto_kind_to="IMPLEMENTING")
    patch, body = _patch_body(honest)
    with pytest.raises(records.Refused) as exc:
        store.append(W.TASK, kind="patch.submitted", actor=patch["actor"], basis="self_reported", body=body, refs={},
                     guard=machine.guard)
    assert exc.value.code == "patch_outside_implementing"


def test_merged_needs_an_observation_whose_tree_check_matches(tmp_path, honest):
    store = _copy_prefix(tmp_path, honest, upto_kind="merge.observed")
    guardian = W.Recorder(store, W.TASK, W.actor("release_guardian"))
    with pytest.raises(records.Refused) as exc:
        guardian.transition("APPROVED", "MERGED", "merged")
    assert exc.value.code == "merge_not_observed"
    merge = [e for e in honest.store.read(W.TASK) if e["kind"] == "merge.observed"][0]
    body = copy.deepcopy(merge["body"])
    body["tree_check"] = {"matches": False, "problem": "the merged tree differs from a clean merge of the approved head"}
    guardian.event("merge.observed", body, basis="external")
    with pytest.raises(records.Refused) as exc:
        guardian.transition("APPROVED", "MERGED", "merged")
    assert exc.value.code == "merge_not_effective" and "not shown to be exactly the approved change" in exc.value.detail
    guardian.event("merge.observed", merge["body"], basis="external")       # the correct observation still takes effect
    guardian.transition("APPROVED", "MERGED", "merged")
