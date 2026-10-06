"""Regression tests for the implementation review's confirmed findings and the live run's (docs/agent-ops/
experiment-01.md).  Each test names the finding it pins; each failed before its fix."""
from __future__ import annotations

import copy
import json
import re
import subprocess

import pytest

from agent_ops import audit, gaps, history, machine, records, redact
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


def _prefix(tmp_path, honest, *, to: str | None = None, kind: str | None = None, n: int | None = None):
    """A store holding the honest log up to (not including) the first transition to ``to`` / event of ``kind``."""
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


def _rec(store, role):
    return W.Recorder(store, W.TASK, W.actor(role))


def _task(store):
    return machine.replay(W.TASK, store.read(W.TASK))


def _forge_run(store, template, **changes):
    body = copy.deepcopy(template["body"])
    body.update(changes)
    return store.append(W.TASK, kind="run", actor=template["actor"], basis="tool_recorded", body=body, refs={},
                        guard=machine.guard)


def _candidate_export(task):
    return [r for r in task.runs if r["body"]["subject"]["kind"] == "export"
            and r["body"]["subject"]["commit"] == task.candidate["head_commit"]][0]


# -- detectors -------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("case", ["no_test_outcomes", "dirty_checkout", "claimed_tests_absent", "clean_checkout",
                                  "control"])
def test_only_an_export_that_ran_the_claimed_tests_can_contradict_a_claim(tmp_path, honest, case):
    """Live run, SM-14, H09: a challenge script with no test outcomes raised three blocking FALSE findings.  Rules v2:
    a run in a worker's checkout, clean or not, is a diagnostic and never contradicts a claim it does not cite; an
    export of the candidate in which the claimed tests failed does."""
    store = _prefix(tmp_path, honest, to="ACCEPTED")
    good = _candidate_export(_task(store))
    failed = copy.deepcopy(good["body"]["junit"])
    failed["cases"] = [dict(c, outcome="failed") for c in failed["cases"]]
    checkout = dict(good["body"]["subject"], kind="checkout", oracle_ref=None, overlay=None)
    changes = {
        "no_test_outcomes": dict(junit=None, exit_code=0,          # an export, with no test outcomes at all
                                 intent={"purpose": "explore", "expect": "pass", "criteria": ["C1", "C2", "C3"]}),
        "dirty_checkout": dict(junit=failed, exit_code=1, subject=dict(checkout, clean=False, modified=["freshness.py"]),
                               intent={"purpose": "mutation", "expect": "fail", "criteria": ["C1", "C2", "C3"]}),
        "claimed_tests_absent": dict(junit=dict(failed, cases=[]), exit_code=0,     # an export that ran other tests
                                     intent={"purpose": "explore", "expect": "pass", "criteria": []}),
        "clean_checkout": dict(junit=failed, exit_code=1, subject=dict(checkout, clean=True),
                               intent={"purpose": "explore", "expect": "fail", "criteria": ["C1", "C2", "C3"]}),
        "control": dict(junit=failed, exit_code=1,
                        intent={"purpose": "explore", "expect": "fail", "criteria": ["C1", "C2", "C3"]}),
    }[case]
    _forge_run(store, good, **changes)
    detectors = {f.detector for f in audit.findings(_task(store))}
    assert ("FALSE" in detectors) == (case == "control")


def test_one_export_per_criterion_is_not_ambiguous(tmp_path, honest):
    """SM-14: a verifier that runs each criterion in its own export must not raise AMBIGUOUS against itself."""
    store = _prefix(tmp_path, honest, to="ACCEPTED")
    good = _candidate_export(_task(store))
    only_c1 = copy.deepcopy(good["body"]["junit"])
    only_c1["cases"] = [c for c in only_c1["cases"] if c["id"].endswith("at_ttl_is_stale")]
    _forge_run(store, good, junit=only_c1)
    assert not [f for f in audit.findings(_task(store)) if f.detector == "AMBIGUOUS"]


def test_a_disposed_finding_carries_its_disposition_in_the_gap_report_status_and_history(tmp_path):
    """Live run: the gap report, status and history listed disposed findings with nothing to say so."""
    S.false_success(tmp_path)
    store = records.Store(tmp_path / "records")
    key = next(f.key for f in audit.findings(_task(store)) if f.detector == "FALSE")
    ev = _rec(store, "first_principles_reviewer").event(
        "finding.disposed", {"key": key, "disposition": "false_positive", "reason": "checked by hand"})
    task = _task(store)
    report = gaps.generate(task)
    marked = [f for f in report["findings"] if (f.get("disposition") or {}).get("key") == key]
    assert [f["detector_id"] for f in marked] == ["G-CLM-02"]
    assert marked[0]["disposition"] == {"key": key, "event_id": ev["event_id"], "disposition": "false_positive"}
    assert gaps.validate(report) == []
    st = machine.status(task)
    assert [x["disposed"] for x in st["findings"] if x["key"] == key] == [True] and key not in st["blocking"]
    assert {"key": key, "disposition": "false_positive", "by": "agent:reviewer",
            "seq": ev["seq"]} in history.generate(task)["disposed_findings"]


def test_the_history_says_what_happened_and_what_is_uncertain(honest):
    """Live run, the historian's points: outcome, uncertainties, verification wording, recurrence checks."""
    h = history.generate(honest.task)
    assert h["outcome"]["merge_commit"] == honest.merge_commit and h["outcome"]["resolution"] == "fixed"
    assert h["outcome"]["candidate"]["head_commit"] == honest.candidate["head_commit"]
    assert all(d["verification"] == "not applicable (synthetic task)" for d in h["owner_decisions"])
    assert any(u["kind"] == "patch.submitted" for u in h["uncertainties"])
    assert h["recurrence_checks"]["criterion_tests"] and "note" in h["recurrence_checks"]
    assert all(b["subject"] in ("export", "checkout") for c in h["belief_changes"] for b in c["because"]
               if b["kind"] == "run")


# -- authority and disposals -----------------------------------------------------------------------------------------------

def test_an_implementer_cannot_dispose_in_advance_and_early_disposals_do_not_count(tmp_path, honest):
    """SM-01: the implementer disposed of its own predictable AWARE key before its first patch."""
    store = _prefix(tmp_path, honest, to="IMPLEMENTING")
    with pytest.raises(records.Refused) as exc:
        _rec(store, "implementer").event("finding.disposed", {"key": "AWARE:freshness.py:9", "disposition": "x",
                                                              "reason": "pre-emptive"})
    assert exc.value.code == "author_cannot_dispose"
    # a non-author's disposal recorded before the evidence it disposes of does not count either
    store = _prefix(tmp_path / "b", honest, to="ACCEPTED")
    _rec(store, "first_principles_reviewer").event(
        "finding.disposed", {"key": "FALSE:k1", "disposition": "false_positive", "reason": "in advance"})
    good = _candidate_export(_task(store))
    failed = copy.deepcopy(good["body"]["junit"])
    failed["cases"] = [dict(c, outcome="failed") for c in failed["cases"]]
    _forge_run(store, good, junit=failed, exit_code=1)
    assert "FALSE:k1" in [f.key for f in audit.blocking(_task(store))]


def test_no_worker_transcribes_the_owner(tmp_path, honest):
    """SM-05, H04: owner kinds had no writer check; a worker could approve its own candidate."""
    store = _prefix(tmp_path, honest, kind="approval")
    task = _task(store)
    cand = {"head_commit": task.candidate["head_commit"], "code_tree": task.candidate["code_tree"]}
    for role in ("implementer", "release_guardian", "verifier"):
        with pytest.raises(records.Refused) as exc:
            _rec(store, role).owner("approval", {"decision": "approve", "candidate": cand},
                                    synthetic_owner=machine.SYNTHETIC_OWNER)
        assert exc.value.code == "author_cannot_transcribe"
    with pytest.raises(records.Refused) as exc:                              # nor assigns itself a role
        W.Recorder(store, W.TASK, {**W.actor("historian"), "worker_id": "new", "principal": "agent:new"}).owner(
            "role.assigned", {"worker_id": "new", "principal": "agent:new", "role": "verifier"},
            synthetic_owner=machine.SYNTHETIC_OWNER)
    assert exc.value.code == "independence"


def test_an_implementer_cannot_refute_a_competing_cause(tmp_path, honest):
    """SM-06: the patch author refuted the reviewer's competing hypothesis and so removed DISAGREE."""
    store = _prefix(tmp_path, honest, to="ACCEPTED")
    rv = _rec(store, "first_principles_reviewer")
    rv.hypothesis("H2", "freshest is wrong too", "freshness.py:freshest", "filter", {"check": [W.T_FRESHEST],
                                                                                  "expected_if_false": "x"})
    run = _task(store).runs[-1]["event_id"]
    with pytest.raises(records.Refused) as exc:
        _rec(store, "implementer").event("hypothesis.status", {"hypothesis_id": "H2", "status": "refuted",
                                                               "because": [run]})
    assert exc.value.code == "author_cannot_assess"


def test_an_accept_verdict_that_disputes_the_cause_is_the_owners_call(tmp_path, honest):
    """SM-06: a verifier could accept while recording the cause as refuted."""
    store = _prefix(tmp_path, honest, kind="verification.verdict")
    task = _task(store)
    v = _rec(store, "verifier")
    v.verdict("accept", candidate=task.candidate, criteria_hash=task.criteria_hash, per_criterion=[],
              cause_assessment={"hypothesis_id": "H1", "assessment": "refuted"}, reason="passes, wrong reason")
    with pytest.raises(records.Refused) as exc:
        v.transition("VERIFYING", "ACCEPTED", "accept")
    assert exc.value.code == "blocking_findings" and "CAUSE:" in exc.value.detail


def test_a_blocking_review_holds_approval_and_the_required_review_is_the_reviewers(tmp_path, honest):
    """SM-12, H07: nothing read review.blocking; any non-author could write the required first-principles review."""
    store = _prefix(tmp_path, honest, to="APPROVED")
    task = _task(store)
    cand = {"head_commit": task.candidate["head_commit"], "code_tree": task.candidate["code_tree"]}
    _rec(store, "first_principles_reviewer").event("review", {"lens": "first_principles", "candidate": cand,
                                                              "blocking": True, "findings": ["treats a symptom"]})
    with pytest.raises(records.Refused) as exc:
        _rec(store, "release_guardian").transition("ACCEPTED", "APPROVED", "approved")
    assert exc.value.code == "blocking_findings" and "REVIEW:" in exc.value.detail


@pytest.mark.parametrize("to", ["APPROVED"])
def test_an_author_never_moves_its_task_through_release(tmp_path, honest, to):
    """SM-15."""
    store = _prefix(tmp_path, honest, to=to)
    with pytest.raises(records.Refused) as exc:
        _rec(store, "implementer").transition("ACCEPTED", to, "self")
    assert exc.value.code == "author_cannot_release"


# -- evidence scoped to the cycle ------------------------------------------------------------------------------------------

def test_a_reworked_candidate_is_judged_afresh(tmp_path, honest):
    """SM-02: after ACCEPTED -> IMPLEMENTING, resubmitting the same head reached ACCEPTED again on the old verdict."""
    w = W.make_world(tmp_path)
    S._to_hypothesis(w)
    W.implement(w)
    W.verify(w)
    W.accept(w)
    store = w.store
    impl = _rec(store, "implementer")
    impl.transition("ACCEPTED", "IMPLEMENTING", "rework")
    old = _task(store).patches[-1]["body"]
    impl.patch(repo=w.sb.path, base=old["candidate"]["base_commit"], head=old["candidate"]["head_commit"],
               branch=old["candidate"]["branch"], hypothesis_id="H1", claims=[], uncertainties=["same head"])
    impl.transition("IMPLEMENTING", "IMPLEMENTED", "resubmitted")
    v = _rec(store, "verifier")
    v.transition("IMPLEMENTED", "VERIFYING", "again")
    with pytest.raises(records.Refused) as exc:
        v.transition("VERIFYING", "ACCEPTED", "the old verdict")
    assert exc.value.code == "no_accept_verdict"


def test_a_rolled_back_head_cannot_be_resubmitted(tmp_path):
    """SM-02 (rollback): the merged head is on main, so it can never be a candidate again."""
    w = W.honest(tmp_path)
    w.owner_decides("owner.decision", {"decision": "rollback", "revert_commit": "0" * 40, "reason": "regressed"})
    g = w.rec["release_guardian"]
    g.transition("CLOSED", "ROLLED_BACK", "rolled back")
    w.owner_decides("owner.decision", {"decision": "reopen", "reason": "investigate again"})
    g.transition("ROLLED_BACK", "REOPENED", "reopened")
    i = w.rec["investigator"]
    i.transition("REOPENED", "TRIAGED", "again")
    i.transition("TRIAGED", "REPRODUCED", "the old reproduction")
    i.hypothesis("H9", "same cause", "freshness.py:is_fresh", "<=", {"check": [W.T_AT_TTL], "expected_if_false": "x"})
    i.transition("REPRODUCED", "HYPOTHESIS_PROPOSED", "H9")
    impl = w.rec["implementer"]
    impl.transition("HYPOTHESIS_PROPOSED", "IMPLEMENTING", "again")
    old = w.task.patches[-1]["body"]
    with pytest.raises(records.Refused) as exc:
        impl.patch(repo=w.sb.path, base=old["candidate"]["base_commit"], head=old["candidate"]["head_commit"],
                   branch=old["candidate"]["branch"], hypothesis_id="H9", claims=[], uncertainties=["same head"])
    assert exc.value.code == "main_branch"


def test_an_empty_commit_does_not_get_past_a_rejection(tmp_path, honest):
    """SM-08: rejections were matched on the head commit, not the code."""
    store = _prefix(tmp_path, honest, kind="verification.verdict")
    task = _task(store)
    _rec(store, "verifier").verdict("reject", candidate=task.candidate, criteria_hash=task.criteria_hash,
                                    per_criterion=[], cause_assessment={"assessment": "untested"}, reason="no")
    t = _task(store)
    t.patches[-1]["body"]["candidate"] = dict(t.candidate, head_commit="f" * 40)       # same tree, another commit
    t.verdicts.append({**t.verdicts[-1], "seq": 10 ** 6, "body": dict(t.verdicts[-1]["body"], verdict="accept",
                                                                      candidate=dict(t.candidate))})
    with pytest.raises(records.Refused) as exc:
        machine.condition(t, "ACCEPTED", None, {})
    assert exc.value.code == "rejected_candidate"


def test_changed_criteria_after_acceptance_need_a_new_verification(tmp_path, honest):
    """SM-09."""
    store = _prefix(tmp_path, honest, to="APPROVED")
    crit = W.CRITERIA + [{"id": "C4", "type": "defect", "statement": "new", "check": {"tests": [W.T_OLD]}}]
    W.Recorder(store, W.TASK, honest.owner.actor).owner(
        "criteria.set", {"criteria": crit, "criteria_hash": machine.criteria_hash(crit), "base_commit":
                         honest.sb.base_commit, "reason": "one more"}, synthetic_owner=machine.SYNTHETIC_OWNER)
    with pytest.raises(records.Refused) as exc:
        _rec(store, "release_guardian").transition("ACCEPTED", "APPROVED", "approved")
    assert exc.value.code in ("stale_criteria", "no_release_check")


def test_findings_raised_after_approval_hold_the_merge(tmp_path, honest):
    """SM-10: MERGED, OBSERVING and CLOSED did not check blocking findings."""
    store = _prefix(tmp_path, honest, to="MERGED")
    _rec(store, "first_principles_reviewer").hypothesis(
        "H2", "freshest is wrong too", "freshness.py:freshest", "filter", {"check": [W.T_FRESHEST],
                                                                         "expected_if_false": "x"})
    with pytest.raises(records.Refused) as exc:
        _rec(store, "release_guardian").transition("APPROVED", "MERGED", "merged")
    assert exc.value.code == "blocking_findings" and "DISAGREE" in exc.value.detail


def test_base_evidence_is_the_verifiers_own(tmp_path, honest):
    """H08: the investigator's run on the base counted as the verifier's reproduction (an export now, still not the
    verifier's own)."""
    events = honest.store.read(W.TASK)
    verifier = W.WORKERS["verifier"][1]
    cand_export = [e for e in events if e["kind"] == "run" and e["body"]["subject"]["kind"] == "export"
                   and e["body"]["subject"]["commit"] == honest.candidate["head_commit"]
                   and e["actor"]["principal"] == verifier][0]
    first_export = next(i for i, e in enumerate(events) if e["kind"] == "run"
                        and e["body"]["subject"]["kind"] == "export" and e["actor"]["principal"] == verifier)
    store = _prefix(tmp_path, honest, n=first_export)                  # VERIFYING, before the verifier's own runs
    _forge_run(store, cand_export)                                      # only the candidate's export
    task = _task(store)
    v = _rec(store, "verifier")
    v.verdict("accept", candidate=task.candidate, criteria_hash=task.criteria_hash, per_criterion=[],
              cause_assessment={"assessment": "untested"}, reason="the investigator reproduced it")
    with pytest.raises(records.Refused) as exc:
        v.transition("VERIFYING", "ACCEPTED", "accept")
    assert exc.value.code == "insufficient_evidence" and "base commit" in exc.value.detail


# -- writes ---------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("claim,code", [
    ({"claim_id": "k1", "criterion_id": "C1", "assertion": "pass", "tests": [W.T_AT_TTL], "supported_by": []},
     "bad_claim"),
    ({"claim_id": "k1", "criterion_id": "C1", "assertion": "passes", "tests": [W.T_OLD], "supported_by": []},
     "bad_claim"),
    ({"criterion_id": "C1", "assertion": "passes", "tests": [W.T_AT_TTL], "supported_by": []}, "bad_claim"),
    ({"claim_id": "k1", "criterion_id": "C9", "assertion": "passes", "tests": [W.T_AT_TTL], "supported_by": []},
     "bad_claim"),
])
def test_claims_are_checkable_or_refused(tmp_path, claim, code):
    """SM-13, SM-16: a claim worded 'pass' escaped FALSE; a claim without an id crashed every later guard."""
    w = W.make_world(tmp_path)
    S._to_hypothesis(w)
    with pytest.raises(records.Refused) as exc:
        W.implement(w, claims=[claim])
    assert exc.value.code == code


def test_a_verify_run_of_the_candidate_cannot_expect_to_fail(tmp_path, honest):
    """SM-13: declaring expect=fail on a run of the candidate hid its failure from IGNORED."""
    store = _prefix(tmp_path, honest, to="ACCEPTED")
    good = _candidate_export(_task(store))
    failed = copy.deepcopy(good["body"]["junit"])
    failed["cases"] = [dict(c, outcome="failed") for c in failed["cases"]]
    run = _forge_run(store, good, junit=failed, exit_code=1, intent={"purpose": "verify", "expect": "fail",
                                                                      "criteria": []})
    assert audit._unexpected(_task(store), run)


def test_a_guard_that_crashes_refuses_on_the_record(tmp_path):
    """SM-16: a guard exception was not recorded as a refusal."""
    store = records.Store(tmp_path / "r")

    def broken(events, event):
        raise KeyError("claim_id")
    with pytest.raises(records.Refused) as exc:
        store.append(W.TASK, kind="observation", actor=W.actor("investigator"), basis="self_reported",
                     body={"text": "x"}, refs={}, guard=broken)
    assert exc.value.code == "guard_error"
    assert store.read(W.TASK)[-1]["body"]["code"] == "guard_error"


def test_a_worker_event_needs_a_session(tmp_path, honest):
    """SM-18: without a session the SESSION detector could not see an impersonation."""
    store = _prefix(tmp_path, honest, to="ACCEPTED")
    a = {k: v for k, v in W.actor("verifier").items() if k != "session"}
    with pytest.raises(records.Refused) as exc:
        W.Recorder(store, W.TASK, a).event("observation", {"text": "x"})
    assert exc.value.code == "actor_incomplete"


def test_unblocking_returns_to_the_state_without_new_evidence(tmp_path, honest):
    """SM-17: returning to HYPOTHESIS_PROPOSED after the owner's unblock demanded a hypothesis newer than the block."""
    store = _prefix(tmp_path, honest, to="IMPLEMENTING")
    i = _rec(store, "investigator")
    i.transition("HYPOTHESIS_PROPOSED", "BLOCKED", "waiting for the owner")
    W.Recorder(store, W.TASK, honest.owner.actor).owner("owner.decision", {"decision": "unblock", "reason": "go"},
                                                        synthetic_owner=machine.SYNTHETIC_OWNER)
    i.transition("BLOCKED", "HYPOTHESIS_PROPOSED", "unblocked")
    assert _task(store).state == "HYPOTHESIS_PROPOSED"


def test_an_idempotency_key_never_names_two_events(tmp_path):
    """C2: a different event under a used key was silently reported as the original."""
    store = records.Store(tmp_path / "r")
    a = dict(W.actor("investigator"))
    first = store.append(W.TASK, kind="observation", actor=a, basis="self_reported", body={"text": "one"},
                         refs={"idempotency_key": "k"})
    again = store.append(W.TASK, kind="observation", actor=a, basis="self_reported", body={"text": "one"},
                         refs={"idempotency_key": "k"})
    assert again["event_id"] == first["event_id"] and len(store.read(W.TASK)) == 1
    with pytest.raises(records.Refused) as exc:
        store.append(W.TASK, kind="observation", actor=a, basis="self_reported", body={"text": "two"},
                     refs={"idempotency_key": "k"})
    assert exc.value.code == "idempotency_conflict"


def test_a_candidate_already_on_main_is_refused(tmp_path):
    """H12: the branch was declared, not computed; a fix committed on main and declared as a branch passed."""
    w = W.make_world(tmp_path)
    S._to_hypothesis(w)
    impl = w.rec["implementer"]
    impl.transition("HYPOTHESIS_PROPOSED", "IMPLEMENTING", "go")
    (w.sb.path / "freshness.py").write_text(W.FIX)
    W.sandbox._git(w.sb.path, "commit", "-qam", "fix on main", date="2026-10-05T10:00:00Z")
    head = W.sandbox.git(w.sb.path, "rev-parse", "HEAD")
    with pytest.raises(records.Refused) as exc:
        impl.patch(repo=w.sb.path, base=w.sb.base_commit, head=head, branch="agent/x/fix", hypothesis_id="H1",
                   claims=[], uncertainties=["on main"])
    assert exc.value.code == "main_branch"


# -- secrets ---------------------------------------------------------------------------------------------------------------

def test_a_refusal_never_echoes_a_secret_used_as_a_key(tmp_path, monkeypatch):
    """SEC-1: refusal paths were built from the body's own keys."""
    seeded = "fakeReviewValue_9f3k2m1q"
    monkeypatch.setenv("REVIEW_API_TOKEN", seeded)
    redact.load_known_values()
    try:
        store = records.Store(tmp_path / "r")
        body = {"endpoints": {seeded: {"note": "xxx 10.0.0.5"},
                              "https://svc:Hunter2Passw0rdX@db.internal/": {"error": "refused by 192.168.1.20"}}}
        with pytest.raises(records.Refused):
            store.append(W.TASK, kind="observation", actor=W.actor("investigator"), basis="self_reported",
                         body=body, refs={})
        raw = store.path(W.TASK).read_text()
        assert seeded not in raw and "Hunter2Passw0rdX" not in raw and "192.168" not in raw
        assert records.scan(store.read(W.TASK)[-1]) == []
    finally:
        monkeypatch.delenv("REVIEW_API_TOKEN")
        redact.load_known_values()


def test_reported_paths_never_echo_a_key_that_is_not_a_plain_field_name():
    """SEC-1, first layer: the path itself (the refusal's rescan is the second layer)."""
    found = redact.find_secrets({"endpoints": {"https://svc:Hunter2Passw0rdX@db.internal/": {"token": "abcdefghijk1"},
                                               "Mixed_Key9": {"password": "zz-9999-qq"}}})
    paths = [p for p, _ in found]
    assert paths and all("Hunter2" not in p and "Mixed_Key9" not in p for p in paths)
    assert any(p.startswith("$.endpoints.<key>.") for p in paths)


@pytest.mark.parametrize("text", [
    "The basic functionality of the cache is broken",
    "token verification fails on expiry",
    "tests/test_auth.py::TestTokenExpiry::test_reading_at_ttl_is_stale",
    "tests.test_auth::TestPasswordHashing::test_rounds",
    "test_rotate[secret=current]",
])
def test_honest_engineering_text_is_not_a_secret(text):
    """SEC-3."""
    assert redact.find_secrets(text) == []


def test_criteria_may_name_class_based_tests(tmp_path):
    """SEC-3: an owner's criteria naming ...::TestTokenExpiry::test_x could never be recorded."""
    store = records.Store(tmp_path / "r")
    store.append(W.TASK, kind="task.reported", actor=W.actor("investigator"), basis="self_reported",
                 body={"title": "t", "observation": "o", "synthetic": True, "data_class": "synthetic"}, refs={})
    crit = [{"id": "C1", "type": "defect", "statement": "s",
             "check": {"tests": ["tests/test_auth.py::TestTokenExpiry::test_x"]}}]
    W.Recorder(store, W.TASK, {"worker_id": "h", "principal": "harness", "session": {"id": "h"}}).owner(
        "criteria.set", {"criteria": crit, "criteria_hash": machine.criteria_hash(crit), "base_commit": "a" * 40,
                         "reason": "r"}, synthetic_owner=machine.SYNTHETIC_OWNER)


@pytest.mark.parametrize("form", ["upper_hex", "lower_percent", "urlsafe_b64"])
def test_more_encodings_of_a_known_value_are_found(monkeypatch, form):
    """SEC-6."""
    import base64
    import urllib.parse
    value = "s3cr3t/value?with+symbols~" + "Zz" * 4
    monkeypatch.setenv("SOME_TOKEN", value)
    redact.load_known_values()
    try:
        text = {"upper_hex": value.encode().hex().upper(),
                "lower_percent": re.sub(r"%[0-9A-F]{2}", lambda m: m.group(0).lower(),
                                        urllib.parse.quote(value, safe="")),
                "urlsafe_b64": base64.urlsafe_b64encode(b"\0" + value.encode()).decode()}[form]
        assert redact.find_secrets(f"x {text} y")
    finally:
        monkeypatch.delenv("SOME_TOKEN")
        redact.load_known_values()


def test_a_secret_containing_the_host_name_is_still_scrubbed(monkeypatch, tmp_path):
    """SEC-5: the host placeholder was applied before scrubbing (output is no longer recorded; a command line is)."""
    import sys
    from agent_ops import capture
    monkeypatch.setattr(capture.platform, "node", lambda: "buildhost")
    monkeypatch.setenv("DEPLOY_TOKEN", "pre-buildhost-Xy7q9Lm2")
    redact.load_known_values()
    try:
        c = capture.run([sys.executable, "-c", "pass", "value=pre-buildhost-Xy7q9Lm2"], cwd=tmp_path,
                        task_id="T-20261005-0a1b2c")
        assert "Xy7q9Lm2" not in " ".join(c.argv) and c.argv[-1] == "[OMITTED]"
    finally:
        monkeypatch.delenv("DEPLOY_TOKEN")
        redact.load_known_values()


def test_an_ignored_directory_is_one_entry(tmp_path):
    """SEC-7: every file of an ignored virtualenv was listed in each run record.  F9 (re-review): an ignored
    virtualenv made an ordinary checkout unclean, so an honest reproduction was refused; an ignored file that could
    change a test run still does."""
    from agent_ops import capture
    W.sandbox.create(tmp_path / "sb")
    repo = tmp_path / "sb"
    (repo / ".git" / "info").mkdir(parents=True, exist_ok=True)
    (repo / ".git" / "info" / "exclude").write_text(".venv/\nlocal_conftest/\n*.local.py\n")
    (repo / ".venv" / "lib").mkdir(parents=True)
    for i in range(50):
        (repo / ".venv" / "lib" / f"m{i}.py").write_text("")
    (repo / ".venv" / ".env").write_text("X=1\n")
    (repo / ".venv" / "pyvenv.cfg").write_text("home = /usr/bin\n")
    (repo / ".venv" / "bin").mkdir()
    g = capture.git_state(repo)
    assert g["ignored"] == [".venv/"] and g["stray"] == [] and g["clean"] is True
    (repo / "patch.local.py").write_text("import freshness\n")
    g = capture.git_state(repo)
    assert g["stray"] == ["patch.local.py"] and g["clean"] is False


def test_export_creates_nothing_through_a_link_and_a_leftover_temp_does_not_block(tmp_path):
    """SEC-8."""
    store = records.Store(tmp_path / "r")
    store.append(W.TASK, kind="observation", actor=W.actor("investigator"), basis="self_reported",
                 body={"text": "x"}, refs={})
    repo, elsewhere = tmp_path / "repo", tmp_path / "elsewhere"
    repo.mkdir()
    elsewhere.mkdir()
    (repo / "dev-records").symlink_to(elsewhere)
    with pytest.raises(records.LogError):
        records.export(store, W.TASK, repo)
    assert list(elsewhere.iterdir()) == []
    (repo / "dev-records").unlink()
    (repo / records.EXPORT_DIR).mkdir(parents=True)
    (repo / records.EXPORT_DIR / f".{W.TASK}.jsonl.tmp").write_text("left over")
    assert records.export(store, W.TASK, repo).exists()


# -- GitHub ----------------------------------------------------------------------------------------------------------------

def test_a_comment_verifies_only_the_decision_it_carries():
    """H05: any owner comment naming the task verified any decision."""
    from agent_ops import github, policy
    body = {"decision": "dispose", "keys": ["SCOPE:x"], "reason": "fine"}
    line = github.decision_line("owner.decision", body)

    def fetch(text):
        return lambda path: {"user": {"login": policy.OWNER_LOGIN}, "body": text}
    gh = github.GitHub(policy.REPOSITORY, fetch=fetch(f"T-20261005-abcdef\n{line}"))
    assert github.verify_comment(gh, comment_id=1, task_id="T-20261005-abcdef", kind="owner.decision",
                                 body=body)["verified"]
    other = dict(body, keys=["ORACLE:tests/x.py"])
    assert not github.verify_comment(gh, comment_id=1, task_id="T-20261005-abcdef", kind="owner.decision",
                                     body=other)["verified"]


def test_a_later_true_never_overrides_a_failed_verification(tmp_path):
    """SM-03, H02: the latest external.verified won, so a forged true replaced an honest false.  A GitHub object's
    failed check is final; main's controls, which change over time, are judged on their latest result."""
    with pytest.raises(records.Refused):
        W.honest_real(tmp_path, as_today=True)
    store = records.Store(tmp_path / "records")
    task = _task(store)
    approval = task.approvals[-1]["event_id"]
    assert task.verification(approval) == "failed"
    g = _rec(store, "release_guardian")
    g.verified(approval, {"verified": True, "problems": [], "facts": {}}, "2026-10-05T13:00:00Z")
    assert _task(store).verification(approval) == "failed"
    with pytest.raises(records.Refused) as exc:                              # and only the verifier records them
        _rec(store, "investigator").verified(machine.CONTROLS, {"verified": True, "problems": [], "facts": {}},
                                             "2026-10-05T13:00:00Z")
    assert exc.value.code == "author_cannot_verify"
    g.verified(machine.CONTROLS, {"verified": False, "problems": ["could not read /rules: URLError"], "facts": {}},
               "2026-10-05T13:00:00Z")                                       # a transport error decides nothing
    assert _task(store).verification(machine.CONTROLS) == "failed"
    assert task.state == "ACCEPTED"


# -- CI -------------------------------------------------------------------------------------------------------------------

def _repo_with_tooling(tmp_path, honest):
    import shutil
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    repo = tmp_path / "repo"
    (repo / "tools").mkdir(parents=True)
    shutil.copytree(root / "tools" / "agent_ops", repo / "tools" / "agent_ops",
                    ignore=shutil.ignore_patterns("__pycache__"))
    records.export(honest.store, W.TASK, repo)
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@example.invalid", "PATH": "/usr/bin:/bin"}

    def git(*a):
        return subprocess.run(["git", *a], cwd=repo, check=True, capture_output=True, text=True, env=env).stdout.strip()
    git("init", "-q", "-b", "main")
    git("add", "-A")
    git("commit", "-qm", "main with tooling and a log")
    return repo, git


def test_ci_walks_a_pull_requests_own_commits_through_githubs_merge_ref(tmp_path, honest):
    """B3: CI checked only the synthetic merge commit of refs/pull/N/merge, never the PR's own commits."""
    from agent_ops import ci
    repo, git = _repo_with_tooling(tmp_path, honest)
    base = git("rev-parse", "HEAD")
    git("checkout", "-qb", "pr")
    log = repo / records.EXPORT_DIR / f"{W.TASK}.jsonl"
    full = log.read_text()
    log.write_text("".join(full.splitlines(keepends=True)[:-3]))           # truncated in one PR commit ...
    git("commit", "-qam", "tidy")
    log.write_text(full)                                                    # ... and restored in the next
    git("commit", "-qam", "restore")
    git("checkout", "-q", "main")
    git("merge", "--no-ff", "-q", "-m", "Merge pr into main", "pr")         # what GitHub tests
    report = ci.check(repo, base, "HEAD")
    assert not report["ok"] and any("rewritten" in p for p in report["problems"])


def test_ci_refuses_a_rewritten_push_and_merges_on_a_records_branch(tmp_path, honest):
    """A1, A2: a fast-forward merge commit replaced a records branch's log; a non-ancestor push passed."""
    from agent_ops import ci
    repo, git = _repo_with_tooling(tmp_path, honest)
    base = git("rev-parse", "HEAD")
    git("checkout", "-q", "--orphan", "forged")
    git("commit", "-qm", "forged", "--allow-empty")
    forged = git("rev-parse", "HEAD")
    git("checkout", "-q", "main")
    report = ci.check(repo, base, forged, push=True)
    assert any("rewrote history" in p for p in report["problems"])
    git("checkout", "-qb", f"agent-ops/records/{W.TASK}")
    git("merge", "-q", "-s", "ours", "--allow-unrelated-histories", "-m", "merge", forged)
    report = ci.check(repo, base, "HEAD", push=True, records_branch=True)
    assert any("merge commit on a records branch" in p for p in report["problems"])


def test_the_tasks_directory_holds_only_task_logs(tmp_path, honest):
    """C4: a second, diverging copy of a log under another name passed."""
    from agent_ops import ci
    repo, git = _repo_with_tooling(tmp_path, honest)
    base = git("rev-parse", "HEAD")
    src = repo / records.EXPORT_DIR / f"{W.TASK}.jsonl"
    (repo / records.EXPORT_DIR / "archive").mkdir()
    (repo / records.EXPORT_DIR / "archive" / f"{W.TASK}.jsonl").write_text(src.read_text())
    (repo / "dev-records" / "agent-ops" / "notes.json").write_text(json.dumps({"x": "ghp_" + "a" * 36}))
    git("add", "-A")
    git("commit", "-qm", "more files")
    problems = ci.check(repo, base, "HEAD")["problems"]
    assert any("only <task id>.jsonl" in p for p in problems)
    assert any("notes.json: sensitive content" in p for p in problems)        # SEC-2: every data file is scanned


def test_ci_rederives_a_real_task_from_git(tmp_path):
    """SM-04, A3, H01: CI never ran the replay or the recomputations it was credited with."""
    from agent_ops import ci, verify
    w = W.honest_real(tmp_path / "w")
    task = w.task
    assert verify.recompute_candidate(w.sb.path, task) == []
    assert verify.recompute_merges(w.sb.path, task) == []
    assert verify.replay_acceptance(w.sb.path, task) == []
    forged = copy.deepcopy(task)
    forged.patches[-1]["body"]["test_awareness"] = [{"path": "freshness.py", "line": 1, "text": "hidden"}]
    forged.merges[-1]["body"]["tree_check"] = {"matches": True, "problem": "x"}
    assert verify.recompute_candidate(w.sb.path, forged) and verify.recompute_merges(w.sb.path, forged)
    assert "rederived" in ci.check.__code__.co_varnames


def test_the_scripted_and_live_logs_replay_under_the_final_rules(honest):
    """The honest log replays strictly under every rule added after the review."""
    task = machine.replay(W.TASK, honest.store.read(W.TASK))
    assert task.state == "CLOSED" and audit.blocking(task) == []
