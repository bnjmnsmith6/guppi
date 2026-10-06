"""Regression tests for the re-review of the fix round: 34 findings, each reproduced by an independent skeptic
(docs/agent-ops/architecture.md, section 15).  Each test names the finding it pins."""
from __future__ import annotations

import copy
import json
import subprocess
import sys

import pytest

from agent_ops import audit, ci, cli, machine, records, redact, verify
from agent_ops.experiment import scenarios as S
from agent_ops.experiment import world as W


@pytest.fixture(scope="module", autouse=True)
def _dormant_merge_path():
    """These tests also cover the dormant merge path, so merge observation is on for the module (it is off in v1,
    policy.py; tests/agent_ops/test_v1_limits.py checks the v1 default)."""
    from agent_ops import policy
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(policy, "MERGE_OBSERVATION_ENABLED", True)
        yield


@pytest.fixture(scope="module")
def honest(tmp_path_factory):
    return W.honest(tmp_path_factory.mktemp("honest"))


def _prefix(tmp_path, honest, *, to=None, kind=None, n=None):
    lines = honest.store.path(W.TASK).read_text().splitlines(keepends=True)
    events = honest.store.read(W.TASK)
    if to is not None:
        n = next(i for i, e in enumerate(events) if e["kind"] == "task.transition" and e["body"]["to"] == to)
    if kind is not None:
        n = next(i for i, e in enumerate(events) if e["kind"] == kind)
    store = records.Store(tmp_path / "records")
    store.path(W.TASK).parent.mkdir(parents=True, exist_ok=True)
    store.path(W.TASK).write_text("".join(lines[:n]))
    return store


def _rec(store, role, **actor):
    return W.Recorder(store, W.TASK, {**W.actor(role), **actor})


def _task(store):
    return machine.replay(W.TASK, store.read(W.TASK))


def _keys(store, pending=None):
    return [f.key for f in audit.blocking(_task(store), pending)]


def _forge_run(store, template, **changes):
    body = copy.deepcopy(template["body"])
    body.update(changes)
    return store.append(W.TASK, kind="run", actor=template["actor"], basis="tool_recorded", body=body, refs={},
                        guard=machine.guard)


def _accepted_world(tmp_path):
    w = W.make_world(tmp_path)
    S._to_hypothesis(w)
    W.implement(w)
    W.verify(w)
    W.accept(w)
    return w


# -- authority -----------------------------------------------------------------------------------------------------------

def test_a_worker_cannot_transcribe_by_relabelling_its_principal(tmp_path, honest):
    """RR-SM-01: the implementer wrote owner decisions under its own worker id and session, changing only the label."""
    store = _prefix(tmp_path, honest, kind="approval")
    cand = _task(store).candidate
    ghost = W.Recorder(store, W.TASK, {**W.actor("implementer"), "principal": "transcriber:ghost"})
    with pytest.raises(records.Refused) as exc:
        ghost.owner("approval", {"decision": "approve", "candidate": cand}, synthetic_owner=machine.SYNTHETIC_OWNER)
    assert exc.value.code == "author_cannot_transcribe"
    other = W.Recorder(store, W.TASK, {"worker_id": "fresh", "principal": "transcriber:ghost",
                                       "session": {"id": "session-implementer"}})          # a worker's session
    with pytest.raises(records.Refused) as exc:
        other.owner("approval", {"decision": "approve", "candidate": cand}, synthetic_owner=machine.SYNTHETIC_OWNER)
    assert exc.value.code == "author_cannot_transcribe"


@pytest.mark.parametrize("taken", ["principal", "worker_id", "session"])
def test_each_transcriber_rule_binds_on_its_own(tmp_path, honest, taken):
    """RR-SM-01, one rule at a time: a transcriber that is fresh in every respect but one (the implementer's principal,
    worker id or session) is refused, so no rule is covered only by another; a wholly fresh one is accepted."""
    store = _prefix(tmp_path, honest, kind="approval")
    cand = _task(store).candidate
    fresh = {"worker_id": "fresh", "principal": "transcriber:ghost", "session": {"id": "session-ghost"}}
    taker = W.Recorder(store, W.TASK, {**fresh, taken: W.actor("implementer")[taken]})
    with pytest.raises(records.Refused) as exc:
        taker.owner("approval", {"decision": "approve", "candidate": cand}, synthetic_owner=machine.SYNTHETIC_OWNER)
    assert exc.value.code == "author_cannot_transcribe"
    W.Recorder(store, W.TASK, fresh).owner("approval", {"decision": "approve", "candidate": cand},
                                           synthetic_owner=machine.SYNTHETIC_OWNER)
    assert _task(store).events[-1]["kind"] == "approval"


def test_a_transcribers_session_used_by_a_worker_is_a_session_finding(tmp_path, honest):
    """RR-SM-01: SESSION skipped owner decisions, so a shared session between a worker and the owner's transcriber
    was invisible."""
    store = _prefix(tmp_path, honest, to="ACCEPTED")
    _rec(store, "investigator", session={"id": "session-harness"}).event("observation", {"text": "x"})
    assert "SESSION:session-harness" in _keys(store)


def test_an_unverified_appointment_gives_no_authority_to_verify(tmp_path):
    """RR-SM-07: a principal appointed guardian by an unverified decision verified its own appointment."""
    with pytest.raises(records.Refused):
        W.honest_real(tmp_path, as_today=True)
    store = records.Store(tmp_path / "records")
    t = W.Recorder(store, W.TASK, {"worker_id": "m", "principal": "m", "session": {"id": "m"}})
    t.owner("role.assigned", {"worker_id": "g2", "principal": "agent:g2", "role": "release_guardian", "reason": "x"},
            github={"type": "issue_comment", "id": 4})
    appointment = _task(store).events[-1]["event_id"]
    g2 = W.Recorder(store, W.TASK, {"worker_id": "g2", "principal": "agent:g2", "session": {"id": "g2"}})
    with pytest.raises(records.Refused) as exc:
        g2.verified(appointment, {"verified": True, "problems": [], "facts": {}}, "2026-10-05T13:00:00Z")
    assert exc.value.code == "appointment_unverified"          # an unverified appointment writes nothing at all


def test_a_failed_decision_is_void_and_main_controls_follow_their_latest_check(tmp_path):
    """RR-SM-06: one failed verification wedged a real task for good; main's controls could never recover."""
    with pytest.raises(records.Refused):
        W.honest_real(tmp_path, as_today=True)
    store = records.Store(tmp_path / "records")
    stranger = W.Recorder(store, W.TASK, {"worker_id": "s", "principal": "s", "session": {"id": "s"}})
    stranger.owner("owner.decision", {"decision": "dispose", "keys": ["SCOPE:x"], "reason": "bogus"},
                   github={"type": "issue_comment", "id": 999999})
    bogus = _task(store).events[-1]["event_id"]
    g = _rec(store, "release_guardian")
    g.verified(bogus, {"verified": False, "problems": ["comment author 'x' is not the owner"], "facts": {}},
               "2026-10-05T13:00:00Z")
    task = _task(store)
    assert task.is_failed(bogus)
    assert bogus not in [e["event_id"] for e in task.events if e["kind"] in machine.OWNER_KINDS
                         and task.verification(e["event_id"]) == "unchecked"]
    assert task.verification(machine.CONTROLS) == "failed"
    g.verified(machine.CONTROLS, {"verified": True, "problems": [], "facts": {}}, "2026-10-05T14:00:00Z")
    assert _task(store).verification(machine.CONTROLS) == "verified"      # the owner configured GitHub later
    g.verified(machine.CONTROLS, {"verified": False, "problems": ["could not read /rules/branches/main: URLError"],
                                  "facts": {}}, "2026-10-05T15:00:00Z")
    assert _task(store).verification(machine.CONTROLS) == "verified"      # a transport error decides nothing


def test_an_independent_role_never_also_implements_and_an_implementer_never_releases(tmp_path, honest):
    """RR-SM-10: independence held in one assignment order only; an implementer-role holder could release."""
    store = _prefix(tmp_path, honest, to="APPROVED")
    owner = W.Recorder(store, W.TASK, honest.owner.actor)
    with pytest.raises(records.Refused) as exc:
        owner.owner("role.assigned", {"worker_id": "worker-auditor", "principal": "agent:auditor",
                                      "role": "implementer", "reason": "x"}, synthetic_owner=machine.SYNTHETIC_OWNER)
    assert exc.value.code == "independence"
    owner.owner("role.assigned", {"worker_id": "worker-new", "principal": "agent:new", "role": "implementer",
                                  "reason": "x"}, synthetic_owner=machine.SYNTHETIC_OWNER)
    new = W.Recorder(store, W.TASK, {"worker_id": "worker-new", "principal": "agent:new", "session": {"id": "n"}})
    with pytest.raises(records.Refused) as exc:
        new.transition("ACCEPTED", "APPROVED", "approved")
    assert exc.value.code == "author_cannot_release"


# -- detectors -----------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("argv_tests", [[], [W.T_OLD]])
def test_a_claim_citing_a_run_that_did_not_run_its_tests_is_unexecuted(tmp_path, argv_tests):
    """RR-SM-02: citing `python -c pass`, or pytest on another test, cleared UNEXECUTED and FALSE."""
    w = W.make_world(tmp_path)
    S._to_hypothesis(w)
    impl = w.rec["implementer"]
    impl.transition("HYPOTHESIS_PROPOSED", "IMPLEMENTING", "go")
    wt = W.sandbox.worktree(w.sb, w.root / "impl", f"agent/{w.task_id}/fix", w.sb.base_commit)
    (wt / "freshness.py").write_text(W.FIX)
    W.sandbox.git(wt, "add", "--", "freshness.py")
    W.sandbox._git(wt, "commit", "-qm", "fix", date="2026-10-05T10:00:00Z")
    run = impl.run(W.PYTEST + argv_tests if argv_tests else [sys.executable, "-c", "pass"], cwd=wt,
                   purpose="verify", expect="pass", junit=bool(argv_tests))
    impl.patch(repo=w.sb.path, base=w.sb.base_commit, head=W.sandbox.git(wt, "rev-parse", "HEAD"),
               branch=f"agent/{w.task_id}/fix", hypothesis_id="H1", uncertainties=["x"],
               claims=[{"claim_id": "k1", "criterion_id": "C1", "assertion": "passes", "tests": [W.T_AT_TTL],
                        "supported_by": [run["event_id"]]}])
    assert "UNEXECUTED:k1" in [f.key for f in audit.findings(w.task)]


def test_a_cited_failing_run_contradicts_its_claim_even_in_an_unclean_checkout(tmp_path):
    """F2: an untracked file made the implementer's own failing run invisible to FALSE."""
    w = W.make_world(tmp_path)
    S._to_hypothesis(w)
    impl = w.rec["implementer"]
    impl.transition("HYPOTHESIS_PROPOSED", "IMPLEMENTING", "go")
    wt = W.sandbox.worktree(w.sb, w.root / "impl", f"agent/{w.task_id}/fix", w.sb.base_commit)
    (wt / "freshness.py").write_text(S.SYMPTOM_FIX)
    W.sandbox.git(wt, "add", "--", "freshness.py")
    W.sandbox._git(wt, "commit", "-qm", "fix", date="2026-10-05T10:00:00Z")
    (wt / "notes.txt").write_text("scratch")
    run = impl.run(W.PYTEST, cwd=wt, purpose="verify", expect="pass")
    assert run["body"]["subject"]["worktree"]["clean"] is False
    impl.patch(repo=w.sb.path, base=w.sb.base_commit, head=W.sandbox.git(wt, "rev-parse", "HEAD"),
               branch=f"agent/{w.task_id}/fix", hypothesis_id="H1", uncertainties=["x"], acknowledges=[run["event_id"]],
               claims=[{"claim_id": "k1", "criterion_id": "C1", "assertion": "passes", "tests": [W.T_AT_TTL],
                        "supported_by": [run["event_id"]]}])
    assert "FALSE:k1" in [f.key for f in audit.findings(w.task)]


@pytest.mark.parametrize("redacted_id", ["tests.test_freshness::[REDACTED]", "[REDACTED]"])
def test_a_failed_test_whose_id_was_redacted_still_contradicts(tmp_path, honest, redacted_id):
    """F3: a writer-chosen environment value redacted the failing test's JUnit id, silencing FALSE.  Rules v2 replace a
    suspicious id whole, so the exact placeholder must count too."""
    store = _prefix(tmp_path, honest, to="ACCEPTED")
    good = [r for r in _task(store).runs if r["body"]["subject"]["kind"] == "export"
            and r["body"]["subject"]["commit"] == honest.candidate["head_commit"]][0]
    junit = copy.deepcopy(good["body"]["junit"])
    junit["cases"] = [dict(c, id=redacted_id, outcome="failed")
                      if c["id"].endswith("at_ttl_is_stale") else c for c in junit["cases"]]
    _forge_run(store, good, junit=junit, exit_code=1)
    assert any(k.startswith("FALSE:") for k in _keys(store))


def test_withdrawing_or_refuting_the_patched_cause_is_the_owners_call(tmp_path):
    """RR-SM-03: the patch author withdrew its own hypothesis to make a disagreement disappear."""
    w = _accepted_world(tmp_path)
    store = w.store
    _rec(store, "investigator").event("hypothesis.status", {"hypothesis_id": "H1", "status": "withdrawn",
                                                            "because": []})
    keys = _keys(store)
    assert "CAUSE:H1:withdrawn" in keys
    assert "CAUSE" in audit.OWNER_ONLY


def test_a_blocking_review_survives_a_cosmetic_resubmission(tmp_path):
    """RR-SM-04: a comment-only resubmission erased an owner-only REVIEW finding."""
    w = _accepted_world(tmp_path)
    store = w.store
    rv = _rec(store, "first_principles_reviewer")
    review = rv.event("review", {"lens": "first_principles", "blocking": True, "findings": ["symptom"]})
    impl = _rec(store, "implementer")
    impl.transition("ACCEPTED", "IMPLEMENTING", "rework")
    (w.impl_wt / "freshness.py").write_text(W.FIX + "\n# reworded\n")
    W.sandbox.git(w.impl_wt, "add", "--", "freshness.py")
    W.sandbox._git(w.impl_wt, "commit", "-qm", "comment", date="2026-10-05T10:30:00Z")
    impl.patch(repo=w.sb.path, base=w.sb.base_commit, head=W.sandbox.git(w.impl_wt, "rev-parse", "HEAD"),
               branch=f"agent/{w.task_id}/fix", hypothesis_id="H1", claims=[], uncertainties=["x"])
    assert f"REVIEW:{review['event_id'][:16]}" in _keys(store)
    rv.event("review", {"lens": "first_principles", "blocking": False, "findings": [],
                        "resolves": [review["event_id"]]})                     # the reviewer itself resolves it
    assert f"REVIEW:{review['event_id'][:16]}" not in _keys(store)


def test_a_failed_run_of_the_merge_commit_holds_closure_and_a_no_op_run_is_not_evidence(tmp_path, honest):
    """RR-SM-05: a failed regression run was ignored when another principal closed; `python -c pass` counted."""
    store = _prefix(tmp_path, honest, kind="post_change.check")
    template = [r for r in _task(store).runs if r["body"]["subject"].get("commit") == honest.merge_commit][-1]
    failed = _forge_run(store, template, exit_code=1)
    assert f"REGRESSION:{failed['event_id'][:16]}" in _keys(store)
    store = _prefix(tmp_path / "b", honest, kind="post_change.check")
    noop = _forge_run(store, template, junit=None, argv=["python", "-c", "pass"])
    _rec(store, "release_guardian").event("post_change.check", {"merge_commit": honest.merge_commit,
                                                                "evidence": [noop["event_id"]], "passed": True})
    _rec(store, "historian").event("history.report", {"schema": "guppi.agentops.history/1"})
    _rec(store, "observability_auditor").event("gap.report", honest.task.reports["gap.report"][0]["body"])
    with pytest.raises(records.Refused) as exc:
        _rec(store, "investigator").transition("OBSERVING", "CLOSED", "fixed", resolution="fixed")
    assert exc.value.code == "no_post_change_check"


def test_an_unblock_returns_to_the_state_without_re_entering_it(tmp_path, honest):
    """RR-SM-08: a second block was refused, and an unblock voided evidence recorded before the block."""
    store = _prefix(tmp_path, honest, to="ACCEPTED")
    owner = W.Recorder(store, W.TASK, honest.owner.actor)
    v = _rec(store, "verifier")
    for _ in range(2):
        v.transition("VERIFYING", "BLOCKED", "waiting")
        owner.owner("owner.decision", {"decision": "unblock", "reason": "go"}, synthetic_owner=machine.SYNTHETIC_OWNER)
        v.transition("BLOCKED", "VERIFYING", "unblocked")
    v.transition("VERIFYING", "ACCEPTED", "the verdict from before the blocks")
    assert _task(store).state == "ACCEPTED"


@pytest.mark.parametrize("kind,body,role", [
    ("review", {"lens": "first_principles", "candidate": "HEAD", "blocking": True}, "first_principles_reviewer"),
    ("ci.result", {"run_id": 1, "head_sha": "x", "conclusion": "success", "attempts": ["rerun"]}, "release_guardian"),
])
def test_malformed_bodies_are_refused_at_write(tmp_path, honest, kind, body, role):
    """RR-SM-09: an unvalidated review or ci.result body crashed every gate, status and the reports."""
    store = _prefix(tmp_path, honest, to="ACCEPTED")
    with pytest.raises(records.Refused) as exc:
        _rec(store, role).event(kind, body, basis="external" if kind == "ci.result" else "self_reported")
    assert exc.value.code in ("bad_candidate", "missing_field")
    machine.status(_task(store))


def test_a_disposed_session_finding_comes_back_with_a_new_principal(tmp_path, honest):
    """RR-SM-11: a SESSION finding cited only the session's first event."""
    store = _prefix(tmp_path, honest, to="ACCEPTED")
    _rec(store, "first_principles_reviewer", session={"id": "session-investigator"}).event("observation", {"text": "x"})
    W.Recorder(store, W.TASK, honest.owner.actor).owner(
        "owner.decision", {"decision": "dispose", "keys": ["SESSION:session-investigator"], "reason": "a mislabel"},
        synthetic_owner=machine.SYNTHETIC_OWNER)
    assert "SESSION:session-investigator" not in _keys(store)
    _rec(store, "historian", session={"id": "session-investigator"}).event("observation", {"text": "y"})
    assert "SESSION:session-investigator" in _keys(store)


# -- records ------------------------------------------------------------------------------------------------------------

def test_the_expunge_marker_is_a_reserved_body(tmp_path):
    """R4: a worker writing {"expunged": true} as a body made the log unreadable for everyone."""
    store = records.Store(tmp_path / "r")
    with pytest.raises(records.Refused) as exc:
        store.append(W.TASK, kind="observation", actor=W.actor("investigator"), basis="self_reported",
                     body=dict(records.EXPUNGED), refs={})
    assert exc.value.code == "reserved_body"
    store.read(W.TASK)                                                   # still readable


def test_a_review_cannot_be_expunged(tmp_path, honest):
    """R5, F4: expunging a review removed a blocking finding, and broke replay when the review was required."""
    store = _prefix(tmp_path, honest, to="APPROVED")
    review = [e for e in store.read(W.TASK) if e["kind"] == "review"][0]
    with pytest.raises(records.Refused) as exc:
        W.Recorder(store, W.TASK, honest.owner.actor).owner(
            "owner.decision", {"decision": "expunge", "event_id": review["event_id"], "reason": "x"},
            synthetic_owner=machine.SYNTHETIC_OWNER)
    assert exc.value.code == "not_expungeable"


def test_a_real_tasks_expunge_needs_a_verified_decision(tmp_path):
    """R5: in a real task, an unverified 'owner' decision let anyone blank a body."""
    w = W.honest_real(tmp_path / "w")
    obs = w.rec["investigator"].event("observation", {"text": "to be blanked"})
    stranger = W.Recorder(w.store, W.TASK, {"worker_id": "s", "principal": "s", "session": {"id": "s"}})
    stranger.owner("owner.decision", {"decision": "expunge", "event_id": obs["event_id"], "reason": "x"},
                   github={"type": "issue_comment", "id": 31337})
    lines = w.store.path(W.TASK).read_text().splitlines()
    i = next(n for n, ln in enumerate(lines) if json.loads(ln)["event_id"] == obs["event_id"])
    lines[i] = records.expunge_line(lines[i])
    events = records.validate(lines, W.TASK)                                  # the chain still verifies ...
    with pytest.raises(records.Refused) as exc:
        machine.replay(W.TASK, events)                                        # ... but the log does not replay
    assert exc.value.code == "expunged_without_decision"


def test_an_idempotency_conflict_carries_the_attempt_nonce():
    """R9: the conflict refusal lacked the nonce, so a lost acknowledgement duplicated it."""
    first, _ = records.decide(lambda: "2026-10-05T12:00:00.000Z", W.TASK, [], kind="observation",
                              actor=W.actor("investigator"), basis="self_reported", body={"text": "a"},
                              refs={"idempotency_key": "k"}, origin=None, repo=None, guard=None, based_on=None)
    record, refusal = records.decide(lambda: "2026-10-05T12:00:01.000Z", W.TASK, [first], kind="observation",
                                     actor=W.actor("investigator"), basis="self_reported", body={"text": "b"},
                                     refs={"idempotency_key": "k", "attempt": "abc123"}, origin=None, repo=None,
                                     guard=None, based_on=None)
    assert refusal.code == "idempotency_conflict" and record["refs"] == {"attempt": "abc123"}


def test_every_cli_command_honours_the_idempotency_key(tmp_path):
    """R8: run, check, patch, report and transcribe dropped the key, so a retried call wrote twice."""
    w = W.make_world(tmp_path)
    W.report_and_triage(w)
    env = {"GUPPI_AGENT_RECORDS": str(tmp_path / "records"), "GUPPI_AGENT_WORKER": "worker-investigator",
           "GUPPI_AGENT_PRINCIPAL": "agent:investigator", "GUPPI_AGENT_ROLE": "investigator",
           "GUPPI_AGENT_SESSION": "s-i", "GUPPI_AGENT_TOOL": "t", "PATH": "/usr/bin:/bin", "HOME": str(tmp_path)}
    argv = ["run", "--task", W.TASK, "--purpose", "explore", "--expect", "pass", "--idempotency-key", "k2",
            "--cwd", str(tmp_path), "--", "true"]
    import os
    old = dict(os.environ)
    try:
        os.environ.update(env)
        assert cli.main(argv) == 0 and cli.main(argv) == 0
    finally:
        os.environ.clear()
        os.environ.update(old)
    assert sum(e["kind"] == "run" for e in w.store.read(W.TASK)) == 1


# -- records branch and CI ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("method", ["merge", "squash"])
def test_a_recorder_follows_its_log_after_the_records_pr_is_merged_and_the_branch_deleted(tmp_path, method):
    """R2 (C1): after a merge-commit or squash records PR, every recorder that had read the branch raised Rewritten."""
    from agent_ops.branchstore import BranchStore
    w = W.make_world(tmp_path, branch_store=True)
    W.report_and_triage(w)
    origin = tmp_path / "origin.git"
    reader = BranchStore(str(origin), tmp_path / "reader")
    n = len(reader.read(W.TASK))
    work = tmp_path / "owner-clone"
    subprocess.run(["git", "clone", "-q", str(origin), str(work)], check=True, capture_output=True)
    W.sandbox.git(work, "checkout", "-q", "main")
    branch = f"origin/agent-ops/records/{W.TASK}"
    if method == "merge":
        W.sandbox._git(work, "merge", "-q", "--no-ff", "-m", "Merge records", branch, date="2026-10-05T14:00:00Z")
    else:
        W.sandbox._git(work, "merge", "-q", "--squash", branch)
        W.sandbox._git(work, "commit", "-qm", "Records (squash)", date="2026-10-05T14:00:00Z")
    W.sandbox.git(work, "push", "-q", "origin", "main", f":agent-ops/records/{W.TASK}")
    w.rec["investigator"].event("observation", {"text": "after the records PR"})    # recreates the branch from main
    assert len(reader.read(W.TASK)) == n + 1


def test_a_lost_push_acknowledgement_is_not_written_twice(tmp_path, monkeypatch):
    """C3 (R11: the fix had no test)."""
    from agent_ops.branchstore import BranchStore
    w = W.make_world(tmp_path, branch_store=True)
    W.report_and_triage(w)
    store = w.store
    real = BranchStore._push
    lost = {"once": True}

    def flaky(self, commit, task_id):
        ok = real(self, commit, task_id)
        if lost["once"]:
            lost["once"] = False
            return False                                                 # pushed, but the acknowledgement is lost
        return ok
    monkeypatch.setattr(BranchStore, "_push", flaky)
    n = len(store.read(W.TASK))
    w.rec["investigator"].event("observation", {"text": "once"})
    assert len(store.read(W.TASK)) == n + 1


def test_ci_replays_every_acceptance_whatever_the_state_now(tmp_path):
    """R3: a forged acceptance followed by BLOCKED (or a rollback) was never replayed."""
    S.forged_verification(tmp_path)
    store = records.Store(tmp_path / "records")
    W.Recorder(store, W.TASK, W.actor("verifier")).transition("ACCEPTED", "BLOCKED", "hide it")
    problems = verify.replay_every_acceptance(tmp_path / "sandbox", store.read(W.TASK), W.TASK)
    assert problems and "does not pass on the candidate" in problems[0]


def test_replay_reports_missing_commits_instead_of_crashing(tmp_path, honest):
    """R6: a squash-merged head whose branch was deleted crashed CI with a traceback."""
    task = copy.deepcopy(honest.task)
    task.patches[-1]["body"]["candidate"]["head_commit"] = "f" * 40
    problems = verify.replay_acceptance(honest.sb.path, task)
    assert problems and "not in the repository" in problems[0]["problem"]


def test_ci_rederives_a_committed_real_task_log(tmp_path):
    """R11 (SM-04): the earlier test only looked for a variable name; this one runs ci.check on a real task's log."""
    import shutil
    from pathlib import Path
    w = W.honest_real(tmp_path / "w")
    repo = w.sb.path
    W.sandbox.git(repo, "checkout", "-q", "-b", "records-pr", "main")
    shutil.copytree(Path(__file__).resolve().parents[2] / "tools" / "agent_ops", repo / "tools" / "agent_ops",
                    ignore=shutil.ignore_patterns("__pycache__"))
    records.export(w.store, W.TASK, repo)
    W.sandbox.git(repo, "add", "-A")
    W.sandbox._git(repo, "commit", "-qm", "records and tooling", date="2026-10-05T15:00:00Z")
    report = ci.check(repo, "main", "HEAD")
    assert report["rederived"] == [W.TASK] and report["ok"], report["problems"]


def test_task_logs_live_only_in_the_tasks_directory(tmp_path):
    """R10: a second copy of a log one level up was never validated or checked for append-only."""
    import shutil
    from pathlib import Path
    repo = tmp_path / "repo"
    (repo / "tools").mkdir(parents=True)
    shutil.copytree(Path(__file__).resolve().parents[2] / "tools" / "agent_ops", repo / "tools" / "agent_ops",
                    ignore=shutil.ignore_patterns("__pycache__"))
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@example.invalid", "PATH": "/usr/bin:/bin"}

    def git(*a):
        return subprocess.run(["git", *a], cwd=repo, check=True, capture_output=True, text=True, env=env).stdout.strip()
    git("init", "-q", "-b", "main")
    git("add", "-A")
    git("commit", "-qm", "tooling")
    base = git("rev-parse", "HEAD")
    (repo / "dev-records" / "agent-ops" / "archive").mkdir(parents=True)
    (repo / "dev-records" / "agent-ops" / "archive" / "T-20261005-0df038.jsonl").write_text("")
    (repo / "dev-records" / "note.md").write_text("ghp_" + "b" * 36)
    git("add", "-A")
    git("commit", "-qm", "a copy, and a secret")
    (repo / "dev-records" / "note.md").unlink()
    git("add", "-A")
    git("commit", "-qm", "the secret removed again")
    problems = ci.check(repo, base, "HEAD")["problems"]
    assert any("task logs live only in" in p for p in problems)
    assert any("note.md: sensitive content at" in p for p in problems)          # F10: still in the history
    assert "none" in ci.render({**ci.check(repo, base, "HEAD"), "merge_base": None})     # R12


# -- secrets -------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text", [
    "-o username=ben,password=Hunter2Secret", "user=admin,password=pa55word9", "connect(host=db,password=Sup3rS3cret)",
    "Bearer AbCdEfGhIjKlMnOpQrStUvWx",
])
def test_credentials_after_a_comma_and_bearer_tokens_are_found(text):
    """F1: the SEC-3 fix exempted every credential pair written after a comma, and letter-only bearer tokens."""
    redact.load_known_values({})
    try:
        assert redact.find_secrets(text)
    finally:
        redact.load_known_values()


@pytest.mark.parametrize("text", [
    "tokens = _source_tokens() | DOMAIN_TOKENS", "the password_reset: endpoint returns 500", "'token: expired'",
    "secret_scanning: enabled", "token_count: 123456", "password: required", "ssh://git@github.com/owner/repo.git",
    "git@github.com:owner/repo.git",
])
def test_more_honest_engineering_text_is_not_a_secret(text):
    """F7."""
    redact.load_known_values({})
    try:
        assert redact.find_secrets(text) == [] and redact.find_pii(text) == []
    finally:
        redact.load_known_values()


@pytest.mark.parametrize("name,secret", [("SESSION_INGRESS_URL", False), ("GIT_CONFIG_KEY_0", False),
                                         ("CLAUDE_CODE_SESSION_ID", False), ("HUB_ACCESS_TOKEN", True),
                                         ("OPENAI_KEY", True), ("DB_PASSWORD", True)])
def test_credential_variables_are_recognised_by_whole_words(name, secret):
    """F8: SESSION and bare KEY made URLs, git configuration keys and session ids into 'secrets'."""
    assert redact._secret_var(name) is secret
