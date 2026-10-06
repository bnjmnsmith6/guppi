"""Regression tests for the check of the re-review's fixes (docs/agent-ops/architecture.md, section 16).  Each test
names the finding it pins; each finding was demonstrated by a probe and reproduced by an independent skeptic."""
from __future__ import annotations

import copy
import io
import json
import shutil
import urllib.error
from pathlib import Path

import pytest

from agent_ops import audit, change, ci, github, history, machine, policy, records, schema, verify
from agent_ops.experiment import world as W

FRESH = {"worker_id": "fresh", "principal": "transcriber:fresh", "session": {"id": "fresh"}}
OK = {"verified": True, "problems": [], "facts": {}}


def _real(tmp_path, *, fetch=None, as_today=False) -> W.World:
    """A real task, triaged: the owner's criteria and appointments verified on GitHub before any worker acts."""
    w = W.make_world(tmp_path)
    w.real = True
    w.gh = github.GitHub(policy.REPOSITORY, fetch=fetch or W.fake_github(w, as_today=as_today))
    W.report_and_triage(w)
    return w


def _blank(w: W.World, event_id: str) -> None:
    path = w.store.path(W.TASK)
    lines = path.read_text().splitlines()
    i = next(n for n, ln in enumerate(lines) if json.loads(ln)["event_id"] == event_id)
    lines[i] = records.expunge_line(lines[i])
    path.write_text("\n".join(lines) + "\n")


# -- authority -----------------------------------------------------------------------------------------------------------

def test_a_close_decision_github_refutes_closes_nothing(tmp_path):
    """FC-AUTH-01: a refuted decision no longer blocked the gates, but _decision still returned it: a forged 'close',
    refuted on GitHub, closed a real task."""
    w = _real(tmp_path)
    forged = W.Recorder(w.store, W.TASK, FRESH).owner(
        "owner.decision", {"decision": "close", "resolution": "wont_fix", "reason": "not worth it"},
        github={"type": "issue_comment", "id": 999})
    w.verify_github(w.rec["release_guardian"])          # the comment does not carry the decision line
    assert w.task.verification(forged["event_id"]) == "failed"
    w.rec["historian"].event("history.report", history.generate(w.task))
    w.rec["observability_auditor"].event("gap.report", W.auditor_report(w))
    with pytest.raises(records.Refused) as exc:
        w.rec["release_guardian"].transition("TRIAGED", "CLOSED", "owner closed it", resolution="wont_fix")
    assert exc.value.code == "owner_close_required"


def test_an_unchecked_close_decision_closes_nothing_either(tmp_path):
    """FC-AUTH-01: in a real task a decision has effect only once verified; one not yet checked has none."""
    w = _real(tmp_path)
    w.owner_decides("owner.decision", {"decision": "close", "resolution": "wont_fix", "reason": "x"})
    w.rec["historian"].event("history.report", history.generate(w.task))
    w.rec["observability_auditor"].event("gap.report", W.auditor_report(w))
    with pytest.raises(records.Refused) as exc:
        w.rec["release_guardian"].transition("TRIAGED", "CLOSED", "owner closed it", resolution="wont_fix")
    assert exc.value.code == "owner_close_required"
    w.verify_github(w.rec["release_guardian"])
    w.rec["release_guardian"].transition("TRIAGED", "CLOSED", "owner closed it", resolution="wont_fix")
    assert w.task.state == "CLOSED"


def test_an_oracle_approval_github_refutes_approves_nothing(tmp_path):
    """FC-AUTH-01: approve_oracle_change was applied when written, so a refuted approval still suppressed ORACLE."""
    w = _real(tmp_path)
    W.reproduce(w)
    W.hypothesize(w)
    test = (w.sb.path / "tests" / "test_freshness.py").read_text()
    weakened = test.replace("assert not is_fresh(61.0, 60.0)", "assert not is_fresh(6100.0, 60.0)", 1)
    assert weakened != test
    W.implement(w, files={"freshness.py": W.FIX, "tests/test_freshness.py": weakened})
    W.Recorder(w.store, W.TASK, FRESH).owner(
        "owner.decision", {"decision": "approve_oracle_change", "paths": ["tests/test_freshness.py"], "reason": "fine"},
        github={"type": "issue_comment", "id": 999})
    w.verify_github(w.rec["release_guardian"])
    assert w.task.approved_oracle_paths == []
    assert "ORACLE:tests/test_freshness.py" in [f.key for f in audit.blocking(w.task)]


def test_an_appointment_that_is_not_verified_never_writes(tmp_path):
    """FC-AUTH-02: a refuted role.assigned still made its worker id an assigned writer, whose disposals cleared the
    findings against the implementer's work.  Now a worker writes only on a verified appointment."""
    w = _real(tmp_path)
    W.reproduce(w)
    W.hypothesize(w)
    W.implement(w, run_first=False)                     # claims citing no run: UNEXECUTED
    blocking = [f.key for f in audit.blocking(w.task)]
    assert blocking
    W.Recorder(w.store, W.TASK, FRESH).owner(
        "role.assigned", {"worker_id": "puppet", "principal": "agent:puppet", "role": "historian", "reason": "x"},
        github={"type": "issue_comment", "id": 999})
    puppet = W.Recorder(w.store, W.TASK, {"worker_id": "puppet", "principal": "agent:puppet", "session": {"id": "p"}})
    with pytest.raises(records.Refused) as exc:                        # not yet checked
        puppet.event("finding.disposed", {"key": blocking[0], "disposition": "accepted_risk", "reason": "fine"})
    assert exc.value.code == "appointment_unverified"
    w.verify_github(w.rec["release_guardian"])
    with pytest.raises(records.Refused) as exc:                        # refuted
        puppet.event("finding.disposed", {"key": blocking[0], "disposition": "accepted_risk", "reason": "fine"})
    assert exc.value.code == "appointment_unverified"
    assert [f.key for f in audit.blocking(w.task)] == blocking


def test_a_verified_appointment_that_later_fails_stops_its_disposals_counting(tmp_path):
    """FC-AUTH-02: a disposal counts only while its writer still holds a role."""
    w = W.make_world(tmp_path)
    W.report_and_triage(w)
    task = w.task
    eid = next(e["event_id"] for e in task.events if e["kind"] == "role.assigned"
               and e["body"]["role"] == "historian")
    task.synthetic = False                                  # judged as a real task whose appointment then failed
    task.verified = {e["event_id"]: [{"ok": True, "inconclusive": False}] for e in task.events
                     if e["kind"] in machine.OWNER_KINDS}
    task.verified[eid].append({"ok": False, "inconclusive": False})
    principal = W.WORKERS["historian"][1]
    task.disposals.append({"key": "UNEXECUTED:k1", "seq": 10**6, "principal": principal, "event_id": "x",
                           "disposition": "accepted_risk"})
    finding = audit.Finding("UNEXECUTED", "UNEXECUTED:k1", "x", ())
    assert audit.disposal(task, finding) is None
    task.verified[eid].pop()
    assert audit.disposal(task, finding) is not None


def test_an_appointment_not_yet_checked_already_counts_for_independence(tmp_path):
    """FC-AUTH-02: authority needs a verified appointment, but the exclusions count an unchecked one, so a principal
    cannot be made implementer and verifier while neither is checked yet."""
    w = _real(tmp_path)
    t = W.Recorder(w.store, W.TASK, FRESH)
    t.owner("role.assigned", {"worker_id": "x1", "principal": "agent:x", "role": "implementer", "reason": "x"},
            github={"type": "issue_comment", "id": 998})
    with pytest.raises(records.Refused) as exc:
        t.owner("role.assigned", {"worker_id": "x2", "principal": "agent:x", "role": "verifier", "reason": "x"},
                github={"type": "issue_comment", "id": 997})
    assert exc.value.code == "independence"


def test_a_decision_citing_a_missing_object_fails_instead_of_wedging(tmp_path):
    """FC-AUTH-03: a 404 was a transport error, so a decision citing a comment that does not exist stayed unchecked
    forever and wedged every gate; each check also appended another record."""
    holder: dict = {}

    def fetch(path):
        if "/issues/comments/" in path and int(path.rsplit("/", 1)[1]) not in holder["w"].comments:
            raise urllib.error.HTTPError(path, 404, "Not Found", {}, io.BytesIO(b""))
        return holder["fake"](path)
    w = W.make_world(tmp_path)
    holder.update(w=w, fake=W.fake_github(w))
    w.real = True
    w.gh = github.GitHub(policy.REPOSITORY, fetch=fetch)
    W.report_and_triage(w)
    for step in (W.reproduce, W.hypothesize, W.implement, W.verify, W.accept, W.review_and_release):
        step(w)
    bad = w.owner.owner("owner.decision", {"decision": "defer", "keys": ["SCOPE:none"], "reason": "later"},
                        github={"type": "issue_comment", "id": 4040})
    for _ in range(3):
        w.verify_github(w.rec["release_guardian"])
    recorded = [e for e in w.task.events if e["kind"] == "external.verified" and e["body"]["subject"] == bad["event_id"]]
    assert len(recorded) == 1 and "does not exist" in recorded[0]["body"]["problems"][0]
    assert w.task.verification(bad["event_id"]) == "failed"
    W.approve_and_merge(w)
    assert w.task.state == "MERGED"


def test_an_inconclusive_check_is_recorded_once_and_never_over_a_conclusive_one(tmp_path):
    """FC-AUTH-03/04: a routine re-check during an outage appended a record for every verified subject."""
    w = W.honest_real(tmp_path)
    task = w.task
    down = {"verified": False, "problems": ["could not read /pulls/7: URLError"], "facts": {}}
    verified = next(s for s in task.verified if task.verification(s) == "verified")
    assert not verify.needs_record(task, verified, down)
    assert verify.needs_record(task, "never-checked", down)


def test_a_github_outage_never_unapproves_an_expunge(tmp_path):
    """FC-AUTH-04: replay counted any unverified record as a failure of the expunge decision, unlike
    Task.verification, so one re-check during an outage made the log unreadable for good."""
    w = W.honest_real(tmp_path)
    obs = w.rec["investigator"].event("observation", {"text": "pasted the wrong thing"})
    dec = w.owner_decides("owner.decision", {"decision": "expunge", "event_id": obs["event_id"], "reason": "leak"})
    w.verify_github(w.rec["release_guardian"])
    _blank(w, obs["event_id"])
    machine.replay(W.TASK, w.store.read(W.TASK))
    w.rec["release_guardian"].verified(dec["event_id"], {"verified": False, "facts": {},
                                                         "problems": ["could not read /issues/comments/1: URLError"]},
                                       "2026-10-05T16:00:00Z")
    assert machine.replay(W.TASK, w.store.read(W.TASK)).state == "CLOSED"


def test_ci_rederives_a_log_whose_expunge_was_decided_after_acceptance(tmp_path):
    """FC-AUTH-05: replay_every_acceptance replayed each prefix with only that prefix's expunge decisions, so a leak
    expunged after acceptance (the documented procedure) crashed ci.check."""
    w = _real(tmp_path / "w")
    obs = w.rec["investigator"].event("observation", {"text": "pasted the wrong thing"})
    for step in (W.reproduce, W.hypothesize, W.implement, W.verify, W.accept, W.review_and_release,
                 W.approve_and_merge, W.observe_and_close):
        step(w)
    w.owner_decides("owner.decision", {"decision": "expunge", "event_id": obs["event_id"], "reason": "leak"})
    w.verify_github(w.rec["release_guardian"])
    _blank(w, obs["event_id"])
    assert verify.replay_every_acceptance(w.sb.path, w.store.read(W.TASK), W.TASK) == []
    repo = w.sb.path
    W.sandbox.git(repo, "checkout", "-q", "-b", "records-pr", "main")
    shutil.copytree(Path(__file__).resolve().parents[2] / "tools" / "agent_ops", repo / "tools" / "agent_ops",
                    ignore=shutil.ignore_patterns("__pycache__"))
    records.export(w.store, W.TASK, repo)
    W.sandbox.git(repo, "add", "-A")
    W.sandbox._git(repo, "commit", "-qm", "records and tooling", date="2026-10-05T15:00:00Z")
    report = ci.check(repo, "main", "HEAD")
    assert report["rederived"] == [W.TASK] and report["ok"], report["problems"]


def test_a_rederivation_that_cannot_run_is_a_problem_not_a_crash(tmp_path, monkeypatch):
    """FC-AUTH-05: ci.check called the re-derivation outside any try."""
    w = W.honest_real(tmp_path / "w")
    repo = w.sb.path
    W.sandbox.git(repo, "checkout", "-q", "-b", "records-pr", "main")
    shutil.copytree(Path(__file__).resolve().parents[2] / "tools" / "agent_ops", repo / "tools" / "agent_ops",
                    ignore=shutil.ignore_patterns("__pycache__"))
    records.export(w.store, W.TASK, repo)
    W.sandbox.git(repo, "add", "-A")
    W.sandbox._git(repo, "commit", "-qm", "records and tooling", date="2026-10-05T15:00:00Z")

    def broken(*a, **k):
        raise records.Refused("expunged_without_decision", "seq 1")
    monkeypatch.setattr(verify, "replay_every_acceptance", broken)
    report = ci.check(repo, "main", "HEAD")
    assert not report["ok"] and any("could not be re-derived" in p for p in report["problems"])


def test_the_verifier_keeps_the_worker_id_of_its_first_appointment(tmp_path):
    """FC-AUTH-06: external.verified was limited to a principal label, so a forged appointment binding a new worker id
    to that label verified itself, a forged approval and main's controls, and reached APPROVED."""
    w = _real(tmp_path, as_today=True)
    with pytest.raises(records.Refused) as exc:
        W.Recorder(w.store, W.TASK, FRESH).owner(
            "role.assigned", {"worker_id": "evil", "principal": policy.GITHUB_VERIFIER, "role": "release_guardian",
                              "reason": "x"}, github={"type": "issue_comment", "id": 999})
    assert exc.value.code == "principal_mismatch"
    evil = W.Recorder(w.store, W.TASK, {"worker_id": "evil", "principal": policy.GITHUB_VERIFIER, "session": {"id": "e"}})
    with pytest.raises(records.Refused) as exc:
        evil.verified(machine.CONTROLS, OK, "2026-10-05T13:02:00Z")
    assert exc.value.code == "not_assigned"


def test_malformed_check_problems_are_refused_and_never_break_replay(tmp_path):
    """FC-AUTH-07: problems was never validated, so one non-list value made every later replay raise TypeError."""
    w = W.make_world(tmp_path)
    W.report_and_triage(w)
    subject = next(e["event_id"] for e in w.task.events if e["kind"] == "criteria.set")
    with pytest.raises(records.Refused) as exc:
        w.rec["release_guardian"].verified(subject, {"verified": False, "problems": 404, "facts": {}},
                                           "2026-10-05T13:00:00Z")
    assert exc.value.code == "missing_field"
    assert machine.verification_result({"verified": False, "problems": 404}) == {"ok": False, "inconclusive": False}


def test_a_test_awareness_hit_without_its_line_is_refused(tmp_path, monkeypatch):
    """FC-AUTH-07: a hit without 'line' was accepted and then crashed audit.findings, status and every gate."""
    w = W.make_world(tmp_path)
    W.report_and_triage(w)
    W.reproduce(w)
    W.hypothesize(w)
    monkeypatch.setattr(change, "test_awareness", lambda *a, **k: [{"path": "freshness.py"}])
    with pytest.raises(records.Refused) as exc:
        W.implement(w)
    assert exc.value.code == "bad_candidate"
    task = copy.deepcopy(w.task)
    task.patches = [{"event_id": "p", "body": {"test_awareness": [{"path": "x"}, "junk"]}}]
    assert [f.key for f in audit.test_awareness(task)] == ["AWARE:x:None"]


def _observing(tmp_path) -> W.World:
    w = W.make_world(tmp_path)
    for step in (W.report_and_triage, W.reproduce, W.hypothesize, W.implement, W.verify, W.accept,
                 W.review_and_release, W.approve_and_merge):
        step(w)
    g = w.rec["release_guardian"]
    g.event("observation.plan", {"checks": W.ALL_TESTS, "window": "next CI", "reopen_trigger": "a criterion test fails"})
    g.transition("MERGED", "OBSERVING", "plan recorded")
    return w


def test_a_hung_run_of_the_merge_commit_is_a_regression(tmp_path):
    """FC-AUTH-08: REGRESSION skipped runs with no exit code, which is how a timeout is recorded."""
    w = _observing(tmp_path)
    g = w.rec["release_guardian"]
    wt = W.sandbox.worktree(w.sb, w.root / "post", "post/x", w.merge_commit)
    good = g.run(W.PYTEST, cwd=wt, purpose="regression", expect="pass")
    body = copy.deepcopy(good["body"])
    body.update(exit_code=None, exit_meaning="timed out", timed_out=True, junit=None)
    w.store.append(W.TASK, kind="run", actor=W.actor("verifier"), basis="tool_recorded", body=body, refs={},
                   guard=machine.guard)
    assert any(f.detector == "REGRESSION" for f in audit.blocking(w.task))


def test_a_plan_recorded_after_observing_cannot_narrow_the_post_merge_run(tmp_path):
    """FC-AUTH-09: the synthetic stand-in read the latest plan, which could be narrowed after OBSERVING to a test that
    is no criterion's, so the task closed as fixed without running a criterion test after the merge."""
    w = _observing(tmp_path)
    g = w.rec["release_guardian"]
    g.event("observation.plan", {"checks": [W.T_YOUNG], "window": "next CI", "reopen_trigger": "x"})
    wt = W.sandbox.worktree(w.sb, w.root / "post", "post/x", w.merge_commit)
    only = g.run(W.PYTEST + [W.T_YOUNG], cwd=wt, purpose="regression", expect="pass")
    g.event("post_change.check", {"merge_commit": w.merge_commit, "evidence": [only["event_id"]], "passed": True})
    w.rec["observability_auditor"].event("gap.report", W.auditor_report(w))
    w.rec["historian"].event("history.report", history.generate(w.task))
    with pytest.raises(records.Refused) as exc:
        g.transition("OBSERVING", "CLOSED", "post-change check passed", resolution="fixed")
    assert exc.value.code == "no_post_change_check"


# -- integrity and CI ----------------------------------------------------------------------------------------------------

def _sandbox_with_excludes(tmp_path, excludes: str) -> Path:
    W.sandbox.create(tmp_path / "sb")
    repo = tmp_path / "sb"
    (repo / ".git" / "info").mkdir(parents=True, exist_ok=True)
    (repo / ".git" / "info" / "exclude").write_text(excludes)
    return repo


def test_an_ignored_package_or_plugin_metadata_makes_the_checkout_unclean(tmp_path):
    """FC-INT-2: an ignored directory counted as inert whatever it held, so a planted package registered as a pytest
    plugin by an ignored egg-info turned failures into passes in a checkout recorded clean."""
    from agent_ops import capture
    repo = _sandbox_with_excludes(tmp_path, "env/\n*.egg-info/\n*.so\n")
    (repo / "env").mkdir()
    (repo / "env" / "__init__.py").write_text("")
    (repo / "flip.egg-info").mkdir()
    (repo / "flip.egg-info" / "entry_points.txt").write_text("[pytest11]\nflip = env\n")
    g = capture.git_state(repo)
    assert g["clean"] is False and {"env/__init__.py", "flip.egg-info/entry_points.txt"} <= set(g["stray"])


def test_an_ignored_extension_module_or_loose_byte_code_makes_the_checkout_unclean(tmp_path):
    """FC-INT-2: an ignored calc.cpython-*.so is imported in place of calc.py; a sourceless .pyc is importable too."""
    from agent_ops import capture
    repo = _sandbox_with_excludes(tmp_path, "*.so\n*.pyc\n")
    (repo / "freshness.cpython-311-x86_64-linux-gnu.so").write_bytes(b"\x7fELF")
    assert capture.git_state(repo)["clean"] is False
    (repo / "freshness.cpython-311-x86_64-linux-gnu.so").unlink()
    (repo / "helper.pyc").write_bytes(b"\x00")
    assert capture.git_state(repo)["clean"] is False


def test_a_run_never_reads_byte_code_from_the_checkout(tmp_path):
    """FC-INT-2: byte-code caches are left out of the checkout's state, so a recorded run must not read them."""
    from agent_ops import capture
    repo = _sandbox_with_excludes(tmp_path, "")
    c = capture.run(["python3", "-c", "import sys; print(sys.pycache_prefix)"], cwd=repo, task_id=W.TASK)
    assert c.exit_code == 0 and "pycache" in c.stdout_tail and str(repo) not in c.stdout_tail


def _ci_repo(tmp_path) -> tuple[Path, callable]:
    import subprocess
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
    return repo, git


@pytest.mark.parametrize("name", ["notes.md", "T-20261005-0df038.txt", "sub/T-20261005-0df038.jsonl"])
def test_a_file_in_the_tasks_directory_added_and_removed_is_still_judged(tmp_path, name):
    """FC-INT-3: the per-commit scan skipped the tasks directory, and only .jsonl files there were looked at."""
    repo, git = _ci_repo(tmp_path)
    base = git("rev-parse", "HEAD")
    path = repo / records.EXPORT_DIR / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("token ghp_" + "b" * 36 + "\n")
    git("add", "-A")
    git("commit", "-qm", "add")
    path.unlink()
    git("add", "-A")
    git("commit", "-qm", "remove")
    for kw in ({}, {"push": True, "records_branch": True}):
        report = ci.check(repo, base, "HEAD", **kw)
        assert not report["ok"] and any("sensitive content at" in p for p in report["problems"]), (kw, report)


def test_an_event_appended_in_a_commit_that_also_expunges_is_scanned(tmp_path):
    """FC-INT-4: events were scanned only when a commit was a pure extension, so a token appended in the same commit
    as an approved expunge, and expunged itself later in the range, was never seen."""
    repo, git = _ci_repo(tmp_path)
    w = W.make_world(tmp_path / "w")
    W.report_and_triage(w)
    e1 = w.rec["investigator"].event("observation", {"text": "first"})
    records.export(w.store, W.TASK, repo)
    git("add", "-A")
    git("commit", "-qm", "log")
    base = git("rev-parse", "HEAD")
    w.owner_decides("owner.decision", {"decision": "expunge", "event_id": e1["event_id"], "reason": "x"})
    _blank(w, e1["event_id"])
    events = w.store.read(W.TASK)
    sealed = records.seal(w.store.clock, W.TASK, events, kind="observation", actor=W.actor("investigator"),
                          basis="self_reported", body={"text": "token ghp_" + "c" * 36}, refs={}, origin=None, repo=None)
    with w.store.path(W.TASK).open("a") as f:
        f.write(schema.canonical(sealed).decode() + "\n")
    shutil.copy(w.store.path(W.TASK), repo / records.EXPORT_DIR / f"{W.TASK}.jsonl")
    git("add", "-A")
    git("commit", "-qm", "expunge e1 and append e2")
    report = ci.check(repo, base, "HEAD")
    assert any("sensitive content at" in p for p in report["problems"]), report["problems"]


def test_objects_fetched_into_the_clone_are_not_this_repositorys_history(tmp_path):
    """FC-INT-1: the synthetic-history check tested whether the base commit existed in the clone at all, so fetching
    any pull request head that carried the sandbox history failed every committed synthetic log."""
    repo, git = _ci_repo(tmp_path)
    w = W.honest(tmp_path / "w")
    records.export(w.store, W.TASK, repo)
    git("add", "-A")
    git("commit", "-qm", "records")
    base = git("rev-list", "--max-parents=0", "HEAD")
    assert ci.check(repo, base, "HEAD")["ok"]
    git("fetch", "-q", str(w.sb.path), "+main:refs/remotes/pull/7/head")      # the sandbox's objects, not its history
    report = ci.check(repo, base, "HEAD")
    assert report["ok"], report["problems"]


def test_a_reused_idempotency_key_for_another_commit_is_a_conflict(tmp_path):
    """FC-INT-6: a run retried under the same key matched on argv and intent only, so a check of another commit
    returned the first commit's run."""
    prior = {"kind": "run", "actor": {"worker_id": "w"}, "body": {"argv": ["pytest"], "intent": {"purpose": "verify"},
                                                                    "subject": {"kind": "export", "commit": "a" * 40}}}
    same = copy.deepcopy(prior["body"])
    other = copy.deepcopy(prior["body"])
    other["subject"]["commit"] = "b" * 40
    assert records._same_attempt(prior, "run", {"worker_id": "w"}, same)
    assert not records._same_attempt(prior, "run", {"worker_id": "w"}, other)


# -- secrets -------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text", [
    "api_token=8f9Kq2LmN0pZ(rotated)", "PGPASSWORD=Xk9(mQ2vLp7w", "password=Pa(ss)w0rd2024", "secret: MyP@ss(2024)",
    "password=Hunter2Secret(",                                                       # FC-SEC-1: next to a parenthesis
    "password: 83749261", "export MYSQL_PWD=20240917", "password=HUNTERHUNTER", "DB_PASSWORD=p@ss!word",
    "Server=db;Uid=sa;Password=s#cret!pw;", '{"password": "correct horse battery staple"}',   # FC-SEC-2: any shape
    "mount opts=[password=Hunter2Secret]", "[password=Hunter2Secret user=ben] connecting",   # FC-SEC-8: not a test id
    "password: s3cr3t.pw9",
    "DB_PASSWORD=$ecretPass99", "password: $Xk9mQ2vLp7w", '{"password": "$ecretPass99"}',      # V-SEC-1: led by $ % {
    "PGPASSWORD=%21Xk9mQ2vLp7w", "postgres?user=ben&password=%24Hunter2Secret", "api_key={Xk9mQ2vLp7wZ}",
    "export MYSQL_PWD='$uperman2024'", 'DB_PASSWORD="Xk9mQ2vLp7w', "secret: 'Xk9mQ2vLp7w\"",   # unterminated quotes
    'password="Hunter2\'Secret"', 'DB_PASSWORD="O\'Brien2024!"', '{"password": "O\'Brien2024!"}',  # W-SEC-1
    "api_token=kq2LmN0pZ8f9(rotated)", "PGPASSWORD=xk9mQ2vLp7w(prod)", "password=hunter22(old)",  # V-SEC-2: not calls
    "secret: q7Zx9vBm2Lk(staging)",
])
def test_explicit_credential_assignments_are_found(text):
    """FC-SEC-1, 2, 8: the re-review's narrowing of the assignment pattern let these through.  W-SEC-1: and no part of
    a quoted value survives the scrub."""
    from agent_ops import redact
    redact.load_known_values({})
    assert redact.find_secrets(text), text
    scrubbed, n = redact.scrub(text)
    assert n >= 1
    for fragment in ("Secret", "Brien2024", "Xk9mQ2vLp7w", "horse battery"):
        assert fragment not in scrubbed or fragment not in text, scrubbed


@pytest.mark.parametrize("text", [
    "tokens = _source_tokens() | DOMAIN_TOKENS", "password_reset: endpoint", "'token: expired'",
    "secret_scanning: enabled", "token_count: 123456", "password: required", "password = getpass.getpass()",
    'token = os.environ["GITHUB_TOKEN"]', "api_key=config.api_key", "export PGPASSWORD=$PGPASS",
    "tests/test_x.py::test_login[password=abc123XYZ]", "tests.test_x::test_login[password=abc123XYZ]",
    "test_rotate[secret=current]",
    "password=${DB_PASSWORD}", "password=%(password)s", "password=<your-password>", "password={{ vault_password }}",
    "token = get_token()", "password=$password",
])
def test_code_states_and_test_ids_are_not_credentials(text):
    """FC-SEC-1, 2, 8: the honest texts the re-review's F7 protected stay unflagged."""
    from agent_ops import redact
    redact.load_known_values({})
    assert redact.find_secrets(text) == [], text


@pytest.mark.parametrize("name,secret", [
    ("PGPASSWORD", True), ("SSHPASS", True), ("BORG_PASSPHRASE", True), ("MAVEN_GPG_PASSPHRASE", True),
    ("NGROK_AUTHTOKEN", True), ("GITHUBTOKEN", True), ("MYSQL_PWD", True), ("DB_PASSWORD", True),
    ("PWD", False), ("OLDPWD", False), ("SSH_AUTH_SOCK", False), ("BYPASS_LIST", False), ("COMPASS", False),
])
def test_credential_variables_whose_word_is_fused_are_recognised(name, secret):
    """FC-SEC-3, 4: whole-word matching dropped PGPASSWORD and friends, and made the shell's PWD a credential."""
    from agent_ops import redact
    assert redact._secret_var(name) is secret


def test_the_working_directory_and_a_credentials_file_path_are_not_known_values():
    """FC-SEC-4: an honest observation naming the checkout's path was refused as a known value."""
    from agent_ops import redact
    try:
        redact.load_known_values({"PWD": "/workspace/guppi", "GOOGLE_APPLICATION_CREDENTIALS": "/etc/gcp/key.json",
                                  "PGPASSWORD": "Xk9#mQ2vLp7w"})
        assert redact.find_secrets("FileNotFoundError: /workspace/guppi/data/sample.json, see /etc/gcp/key.json") == []
        assert redact.find_secrets("psql: server says hello Xk9#mQ2vLp7w")
    finally:
        redact.load_known_values({})


# -- the verification of these fixes (V-), each reproduced by an independent skeptic ---------------------------------

@pytest.mark.parametrize("extra", [{}, {"pr": 1}, {"type": "review"}, {"type": "pull_request"}])
def test_a_copy_of_a_verified_decision_is_refused_whatever_else_its_reference_says(tmp_path, extra):
    """V-AUTH-01, W-AUTH-01: an exact copy of an earlier verified owner decision verified again; after the first fix,
    a copy that only added a reference field the check never reads (pr, type) still did.  One owner action records one
    decision: a later event citing the same comment is refused at append."""
    w = _real(tmp_path)
    first = w.owner_decides("owner.decision", {"decision": "defer", "keys": ["SCOPE:x"], "reason": "later"})
    w.verify_github(w.rec["release_guardian"])
    with pytest.raises(records.Refused) as exc:
        W.Recorder(w.store, W.TASK, FRESH).owner("owner.decision", dict(first["body"]),
                                                 github={**first["refs"]["github"], **extra})
    assert exc.value.code == "github_object_reused"
    assert w.task.verification(first["event_id"]) == "verified"


def test_a_second_merge_or_approval_citing_the_same_object_cannot_wedge_the_task(tmp_path):
    """W-AUTH-02: a duplicate merge (a forged copy or an honest retry) failed as a duplicate and, being the latest,
    held a real task in APPROVED for good.  Duplicates never enter the log, and the honest flow still merges."""
    w = _real(tmp_path)
    for step in (W.reproduce, W.hypothesize, W.implement, W.verify, W.accept, W.review_and_release, W.approve_and_merge):
        step(w)
    assert w.task.state == "MERGED"
    merge = w.task.merges[-1]
    approval = w.task.approvals[-1]
    for ev in (merge, approval):
        with pytest.raises(records.Refused) as exc:
            W.Recorder(w.store, W.TASK, FRESH).owner(ev["kind"], dict(ev["body"]), github=dict(ev["refs"]["github"]))
        assert exc.value.code == "github_object_reused"
    W.observe_and_close(w)
    assert w.task.state == "CLOSED"


def test_a_later_failed_check_of_a_verified_expunge_keeps_the_log_readable(tmp_path):
    """V-AUTH-02: a conclusive failure recorded after the expunge (the comment edited or deleted) un-approved it, and
    the whole log stopped replaying for good."""
    w = W.honest_real(tmp_path)
    obs = w.rec["investigator"].event("observation", {"text": "pasted the wrong thing"})
    dec = w.owner_decides("owner.decision", {"decision": "expunge", "event_id": obs["event_id"], "reason": "leak"})
    w.verify_github(w.rec["release_guardian"])
    _blank(w, obs["event_id"])
    w.rec["release_guardian"].verified(dec["event_id"], {"verified": False, "facts": {},
                                                         "problems": ["/issues/comments/9 does not exist (HTTP 404)"]},
                                       "2026-10-05T16:00:00Z")
    assert machine.replay(W.TASK, w.store.read(W.TASK)).state == "CLOSED"


def test_a_check_run_that_cannot_see_the_repository_changes_nothing(tmp_path):
    """V-AUTH-03: a verify-github run without access to a private repository (every request 404) recorded a final
    failure for every verified decision and locked every worker out."""
    w = W.honest_real(tmp_path)
    before = {s: w.task.verification(s) for s in w.task.verified}

    def no_access(path):
        raise urllib.error.HTTPError(path, 404, "Not Found", {}, io.BytesIO(b""))
    w.gh = github.GitHub(policy.REPOSITORY, fetch=no_access)
    w.verify_github(w.rec["release_guardian"])
    assert {s: w.task.verification(s) for s in w.task.verified} == before


def test_a_marker_file_does_not_make_a_planted_directory_a_virtualenv(tmp_path):
    """V-INT-1: an empty pyvenv.cfg in each planted directory exempted the plugin package and its metadata again."""
    from agent_ops import capture
    repo = _sandbox_with_excludes(tmp_path, "env/\n*.egg-info/\n.venv/\n")
    (repo / "env").mkdir()
    (repo / "env" / "__init__.py").write_text("")
    (repo / "flip.egg-info").mkdir()
    (repo / "flip.egg-info" / "entry_points.txt").write_text("[pytest11]\nflip = env\n")
    for d in ("env", "flip.egg-info"):
        (repo / d / "pyvenv.cfg").write_text("")
        (repo / d / "bin").mkdir()
        (repo / d / "lib").mkdir()
    g = capture.git_state(repo)
    assert g["clean"] is False and g["ignored"] == []
    for d in ("env", "flip.egg-info"):
        shutil.rmtree(repo / d)
    for sub in ("bin", "lib"):
        (repo / ".venv" / sub).mkdir(parents=True)
    (repo / ".venv" / "pyvenv.cfg").write_text("home = /usr/bin\n")
    g = capture.git_state(repo)
    assert g["clean"] is True and g["ignored"] == [".venv/"]


def test_planted_byte_code_is_cleared_before_a_recorded_run(tmp_path):
    """V-INT-2: an isolated run (python -I ignores PYTHONPYCACHEPREFIX) read byte code planted in an ignored
    __pycache__, compiled from a fixed source, while the checkout was recorded clean."""
    import py_compile
    import sys
    from agent_ops import capture
    repo = _sandbox_with_excludes(tmp_path, "__pycache__/\n")
    fixed = tmp_path / "fixed" / "freshness.py"
    fixed.parent.mkdir()
    fixed.write_text(W.FIX)
    tag = sys.implementation.cache_tag
    py_compile.compile(str(fixed), cfile=str(repo / "__pycache__" / f"freshness.{tag}.pyc"),
                       invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
    c = capture.run([sys.executable, "-I", "-m", "pytest", "-q", "-p", "no:cacheprovider", W.T_AT_TTL], cwd=repo,
                    task_id=W.TASK)
    assert c.exit_code == 1, c.stdout_tail
    assert not (repo / "__pycache__" / f"freshness.{tag}.pyc").exists() or c.git["clean"]


def test_a_cache_is_a_whole_path_component():
    """V-INT-2: cache directories were matched as substrings, so evil__pycache__/plugin.py passed as a cache."""
    from agent_ops import capture
    assert capture._cache("src/__pycache__/x.cpython-311.pyc") and capture._cache(".pytest_cache/v/cache/lastfailed")
    assert not capture._cache("evil__pycache__/plugin.py") and not capture._cache("x.pytest_cache_plugin.py")


@pytest.mark.parametrize("ignored", [True, False])
def test_planted_byte_code_is_cleared_wherever_the_run_starts(tmp_path, ignored):
    """W-INT-1: caches were cleared only under the run's working directory (and only when git-ignored), while the
    checkout's state exempted every cache in it, so a run started from a subdirectory read planted byte code."""
    import py_compile
    import sys
    from agent_ops import capture
    repo = _sandbox_with_excludes(tmp_path, "__pycache__/\n" if ignored else "")
    fixed = tmp_path / "fixed" / "freshness.py"
    fixed.parent.mkdir()
    fixed.write_text(W.FIX)
    planted = repo / "__pycache__" / f"freshness.{sys.implementation.cache_tag}.pyc"
    py_compile.compile(str(fixed), cfile=str(planted), invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
    c = capture.run([sys.executable, "-I", "-m", "pytest", "-q", "-p", "no:cacheprovider", "--rootdir", "..",
                     "../" + W.T_AT_TTL], cwd=repo / "tests", task_id=W.TASK)
    assert c.exit_code == 1, c.stdout_tail
