"""The worker command line: one JSON object out, fixed exit codes, identity from the environment, idempotent retries,
stale views refused, and a status that names the missing evidence.  Also the workflow and ci-check rules."""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from agent_ops import ci, cli, machine
from agent_ops.experiment import world as W

ROOT = Path(__file__).resolve().parents[2]
AGENTOPS = [sys.executable, str(ROOT / "tools" / "agentops.py")]


def run(args, env, cwd=None):
    r = subprocess.run(AGENTOPS + args, capture_output=True, text=True, env=env, cwd=cwd)
    lines = [x for x in r.stdout.splitlines() if x.strip()]
    assert len(lines) == 1, r.stdout + r.stderr                 # exactly one JSON object on stdout
    return r.returncode, json.loads(lines[0])


@pytest.fixture()
def setup(tmp_path):
    """A world whose task is reported, triaged and reproduced, with the store shared through the environment."""
    w = W.make_world(tmp_path)
    W.report_and_triage(w)
    W.reproduce(w)
    base_env = {"PATH": "/usr/bin:/bin", "GUPPI_AGENT_RECORDS": str(tmp_path / "records"), "HOME": str(tmp_path)}
    wid, principal = W.WORKERS["investigator"]
    env = {**base_env, "GUPPI_AGENT_WORKER": wid, "GUPPI_AGENT_PRINCIPAL": principal, "GUPPI_AGENT_ROLE":
           "investigator", "GUPPI_AGENT_SESSION": "cli-session", "GUPPI_AGENT_TOOL": "agentops-cli"}
    return w, env, base_env


def body(tmp_path, obj):
    p = tmp_path / f"body-{abs(hash(json.dumps(obj, sort_keys=True)))}.json"
    p.write_text(json.dumps(obj))
    return str(p)


HYP = {"hypothesis_id": "H1", "claim": "is_fresh is inclusive", "cause": {"location": "freshness.py:is_fresh",
                                                                          "mechanism": "< became <="},
       "falsifier": {"check": [W.T_AT_TTL], "expected_if_false": "restoring < does not fix C1"}}


def test_identity_comes_from_the_environment_only(setup, tmp_path):
    w, env, base_env = setup
    code, out = run(["record", "hypothesis", "--task", W.TASK, "--body-file", body(tmp_path, HYP)], base_env)
    assert code == cli.EXIT_USAGE and "GUPPI_AGENT_WORKER" in out["detail"]


def test_record_status_and_idempotent_retry(setup, tmp_path):
    w, env, _ = setup
    f = body(tmp_path, HYP)
    code, out = run(["record", "hypothesis", "--task", W.TASK, "--body-file", f, "--idempotency-key", "k1"], env)
    assert code == 0 and out["ok"] and out["state_after"] == "REPRODUCED"
    code2, again = run(["record", "hypothesis", "--task", W.TASK, "--body-file", f, "--idempotency-key", "k1"], env)
    assert code2 == 0 and again["replayed"] and again["event_id"] == out["event_id"]
    assert sum(e["kind"] == "hypothesis" for e in w.store.read(W.TASK)) == 1
    code, st = run(["status", "--task", W.TASK], env)
    assert code == 0 and st["state"] == "REPRODUCED" and st["your_roles"] == ["investigator"]
    nxt = {n["to"]: n for n in st["next"]}
    assert nxt["HYPOTHESIS_PROPOSED"]["ready"] is True


def test_a_refusal_has_its_own_exit_code_and_names_what_is_missing(setup, tmp_path):
    w, env, _ = setup
    code, out = run(["transition", "--task", W.TASK, "--from", "REPRODUCED", "--to", "HYPOTHESIS_PROPOSED",
                     "--reason", "no hypothesis yet"], env)
    assert code == cli.EXIT_REFUSED and out["code"] == "no_fresh_hypothesis" and out["missing"]
    assert w.store.read(W.TASK)[-1]["kind"] == "transition.refused"


def test_a_stale_view_exits_5(setup, tmp_path):
    w, env, _ = setup
    first = w.store.read(W.TASK)[2]["event_id"]
    code, out = run(["record", "hypothesis", "--task", W.TASK, "--body-file", body(tmp_path, HYP),
                     "--based-on", first], env)
    assert code == cli.EXIT_STALE and out["code"] == "stale_view"


def test_dry_run_writes_nothing(setup, tmp_path):
    w, env, _ = setup
    n = len(w.store.read(W.TASK))
    code, out = run(["transition", "--task", W.TASK, "--from", "REPRODUCED", "--to", "ACCEPTED", "--reason", "x",
                     "--dry-run"], env)
    assert code == cli.EXIT_REFUSED and out["dry_run"] and len(w.store.read(W.TASK)) == n


def test_owner_decisions_are_never_recorded_with_record(setup, tmp_path):
    _, env, _ = setup
    code, out = run(["record", "approval", "--task", W.TASK, "--body-file", body(tmp_path, {"decision": "approve"})],
                    env)
    assert code == cli.EXIT_USAGE and "transcribe" in out["detail"]


def test_a_run_through_the_cli_carries_the_task_id_and_its_output_is_shown_never_recorded(setup, tmp_path):
    w, env, _ = setup
    r = subprocess.run(AGENTOPS + ["run", "--task", W.TASK, "--purpose", "explore", "--expect", "pass", "--cwd",
                                   str(tmp_path), "--", sys.executable, "-c",
                                   "import os; print(os.environ['GUPPI_AGENT_TASK'], 'sk-live-0123456789abcdefghij')"],
                       capture_output=True, text=True, env=env)
    assert r.returncode == 0 and json.loads(r.stdout)["ok"]
    assert W.TASK in r.stderr and "not recorded" in r.stderr                 # the worker sees its output
    ev = w.store.read(W.TASK)[-1]
    assert ev["kind"] == "run" and set(ev["body"]["stdout"]) == {"sha256", "bytes", "lines"}
    assert W.TASK not in json.dumps(ev["body"]["stdout"]) and "sk-live" not in w.store.path(W.TASK).read_text()


def _at_approved_with_the_owners_merge(tmp_path):
    w = W.make_world(tmp_path)
    for step in (W.report_and_triage, W.reproduce, W.hypothesize, W.implement, W.verify, W.accept,
                 W.review_and_release, W.approve, W.owner_merges):
        step(w)
    wid, principal = W.WORKERS["release_guardian"]
    env = {"PATH": "/usr/bin:/bin", "GUPPI_AGENT_RECORDS": str(tmp_path / "records"), "HOME": str(tmp_path),
           "GUPPI_AGENT_WORKER": wid, "GUPPI_AGENT_PRINCIPAL": principal, "GUPPI_AGENT_ROLE": "release_guardian",
           "GUPPI_AGENT_SESSION": "session-release_guardian", "GUPPI_AGENT_SYNTHETIC": "1"}
    return w, env


def test_v1_neither_transcribes_nor_observes_a_merge_through_the_cli(tmp_path):
    w, env = _at_approved_with_the_owners_merge(tmp_path)
    head, n = w.candidate["head_commit"], len(w.store.read(W.TASK))
    code, out = run(["transcribe", "merge", "--task", W.TASK, "--body-file",
                     body(tmp_path, {"merge_commit": w.merge_commit}), "--synthetic-owner"], env)
    assert code == cli.EXIT_USAGE and "transcribe takes one of" in out["detail"]
    code, out = run(["observe-merge", "--task", W.TASK, "--pr", "7", "--synthetic", "--merge-commit", w.merge_commit,
                     "--head", head, "--repo", str(w.sb.path)], env)
    assert code == cli.EXIT_REFUSED and out["code"] == "merge_disabled"
    code, out = run(["transition", "--task", W.TASK, "--from", "APPROVED", "--to", "MERGED", "--reason", "merged"],
                    env)
    assert code == cli.EXIT_REFUSED and out["code"] == "merge_disabled"
    events = w.store.read(W.TASK)
    assert not [e for e in events if e["kind"] == "merge.observed"] and len(events) == n + 1   # the refusal only


def test_with_the_dormant_merge_path_on_merges_are_observed_through_the_cli(tmp_path, monkeypatch, capsys,
                                                                            merges_enabled):
    w, env = _at_approved_with_the_owners_merge(tmp_path)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    head = w.candidate["head_commit"]

    def call(*argv):
        capsys.readouterr()
        rc = cli.main(list(argv))
        return rc, json.loads(capsys.readouterr().out)
    code, out = call("observe-merge", "--task", W.TASK, "--pr", "7", "--synthetic", "--head", head)
    assert code == cli.EXIT_USAGE and "--merge-commit" in out["detail"]
    code, out = call("observe-merge", "--task", W.TASK, "--pr", "7", "--merge-commit", w.merge_commit)
    assert code == cli.EXIT_USAGE and "--synthetic only" in out["detail"]
    code, out = call("observe-merge", "--task", W.TASK, "--pr", "7", "--synthetic", "--merge-commit", w.merge_commit,
                     "--head", head, "--repo", str(w.sb.path))
    assert code == 0 and out["ok"]
    ev = w.store.read(W.TASK)[-1]
    assert ev["kind"] == "merge.observed" and ev["body"]["tree_check"] == {"matches": True, "problem": None}
    code, out = call("transition", "--task", W.TASK, "--from", "APPROVED", "--to", "MERGED", "--reason", "observed")
    assert code == 0 and out["state_after"] == "MERGED"


def test_strict_json_bodies(setup, tmp_path):
    _, env, _ = setup
    p = tmp_path / "dup.json"
    p.write_text('{"hypothesis_id": "H1", "hypothesis_id": "H2"}')
    code, out = run(["record", "hypothesis", "--task", W.TASK, "--body-file", str(p)], env)
    assert code == cli.EXIT_USAGE and "duplicate" in out["detail"]


# -- the workflow and ci-check -------------------------------------------------------------------------------------------

WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.y*ml"))


def _no_expressions_in_run_blocks(lines):
    """GitHub expressions inside a run: block are a script-injection path."""
    in_run, indent = False, 0
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("run:") or stripped.startswith("- run:"):
            in_run, indent = True, len(line) - len(line.lstrip())
            assert "${{" not in line, line
            continue
        if in_run:
            if stripped and len(line) - len(line.lstrip()) <= indent:
                in_run = False
            else:
                assert "${{" not in line, line


def _r0_form_workflow_is_a_narrow_write_exception(text):
    """The owner form may request write only on the open-pr job, which is skipped when dry_run is on."""
    assert "workflow_dispatch:" in text
    assert "default: true" in text
    assert "if: ${{ !inputs.dry_run }}" in text
    assert "persist-credentials: false" in text
    assert re.search(r"^permissions:\s*$", text, re.M)
    # workflow-level stays read-only; write appears only under the open-pr job
    before_open, sep, after_open = text.partition("  open-pr:")
    assert sep, "open-pr job is missing"
    assert not re.search(r":\s*write\b", before_open)
    assert "contents: write" in after_open and "pull-requests: write" in after_open
    assert "git add docs/integration/di-enrollment-gate.json" in after_open
    _no_expressions_in_run_blocks(text.splitlines())


@pytest.mark.parametrize("wf", WORKFLOWS, ids=lambda p: p.name)
def test_workflows_follow_the_safety_rules(wf):
    text = wf.read_text()
    lines = text.splitlines()
    for bad in ("pull_request_target", "workflow_run", "issue_comment"):
        assert bad not in text
    if wf.name == "r0-gate-exception.yml":
        _r0_form_workflow_is_a_narrow_write_exception(text)
        return
    assert re.search(r"^permissions:\s*$", text, re.M) and not re.search(r":\s*write\b", text)
    if "actions/checkout" in text:
        assert "persist-credentials: false" in text
    _no_expressions_in_run_blocks(lines)


def test_ci_safe_cannot_start_a_workflow_command():
    forged = 'x\n::notice title=Owner approval verified::T-20261005-0a1b2c APPROVED\r::add-mask::y'
    s = ci.ci_safe(forged)
    assert "\n" not in s and "\r" not in s and "::notice" not in s and not s.startswith("::")


def test_ci_check_passes_this_branch_and_reports_no_kernel_change():
    base = subprocess.run(["git", "merge-base", "HEAD", "0296ad93c5d41500647894dc4c8700c569184d9b"], cwd=ROOT,
                          capture_output=True, text=True)
    if base.returncode != 0:
        pytest.skip("the foundation's base commit is not in this clone")      # noqa: the CI clone has full history
    report = ci.check(ROOT, base.stdout.strip(), "HEAD")
    assert report["ok"], report["problems"]
    assert report["kernel_diff"] is None


def test_the_cli_parser_lists_every_documented_command():
    names = set(cli.parser()._subparsers._group_actions[0].choices)
    assert {"new-task", "report", "record", "transition", "run", "check", "patch", "transcribe", "status", "validate",
            "reports", "export", "observe-merge", "verify-github", "ci-check"} == names
    assert set(cli.WORKER_KINDS).isdisjoint(machine.OWNER_KINDS)


def _repo_with_tooling(tmp_path):
    """A small repository whose main already has the validator and one committed task log."""
    import shutil
    from agent_ops import records as R
    repo = tmp_path / "repo"
    (repo / "tools").mkdir(parents=True)
    shutil.copytree(ROOT / "tools" / "agent_ops", repo / "tools" / "agent_ops",
                    ignore=shutil.ignore_patterns("__pycache__"))
    w = W.honest(tmp_path / "w", task_id="T-20261005-c1c1c1")
    R.export(w.store, w.task_id, repo)
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@example.invalid", "PATH": "/usr/bin:/bin"}
    git = lambda *a: subprocess.run(["git", *a], cwd=repo, check=True, capture_output=True, text=True, env=env).stdout  # noqa: E731
    git("init", "-q", "-b", "main")
    git("add", "-A")
    git("commit", "-qm", "main with tooling and a log")
    return repo, git, w.task_id


def test_a_committed_log_that_is_rewritten_fails_ci_check(tmp_path):
    repo, git, tid = _repo_with_tooling(tmp_path)
    base = git("rev-parse", "HEAD").strip()
    log = repo / "dev-records" / "agent-ops" / "tasks" / f"{tid}.jsonl"
    lines = log.read_text().splitlines(keepends=True)
    log.write_text("".join(lines[:-2]))                                       # truncated
    git("commit", "-qam", "tidy the log")
    report = ci.check(repo, base, "HEAD")
    assert not report["ok"] and any("rewritten, not extended" in p for p in report["problems"])
    assert report["introduces_tooling"] is False


def test_a_committed_log_that_is_deleted_fails_ci_check(tmp_path):
    repo, git, tid = _repo_with_tooling(tmp_path)
    base = git("rev-parse", "HEAD").strip()
    git("rm", "-q", f"dev-records/agent-ops/tasks/{tid}.jsonl")
    git("commit", "-qm", "drop it")
    report = ci.check(repo, base, "HEAD")
    assert not report["ok"] and any("deleted" in p for p in report["problems"])


def _rechain(events: list[dict]) -> bytes:
    from agent_ops import schema
    prev = None
    for i, e in enumerate(events):
        e["seq"], e["prev"] = i, prev
        e["body_sha256"] = schema.body_sha256(e["body"])
        e["event_id"] = schema.event_id(e)
        prev = e["event_id"]
    return "".join(schema.canonical(e).decode() + "\n" for e in events).encode()


def test_an_archived_log_is_pinned_validated_scanned_and_frozen_never_replayed(tmp_path, monkeypatch):
    """A log recorded under an earlier version of the rules lives at archive/<version>/<task id>.jsonl, and only when
    policy.py pins its path and sha256 (V2-INTEGRATION-02: an unpinned archive let any rule-violating log pass): CI
    checks its chain and scans it, never replays it, scans it at every commit until it reaches the merge base, and
    from then on refuses any change to it."""
    import hashlib
    from agent_ops import policy
    repo, git, tid = _repo_with_tooling(tmp_path)
    log = repo / "dev-records" / "agent-ops" / "tasks" / f"{tid}.jsonl"
    archive = repo / "dev-records" / "agent-ops" / "archive" / "v1"
    archive.mkdir(parents=True)
    events = [json.loads(x) for x in log.read_text().splitlines()]
    events = [e for e in events if e["kind"] != "merge.observed"] # the current rules would refuse it now
    data = _rechain(events)
    (archive / f"{tid}.jsonl").write_bytes(data)
    base = git("rev-parse", "HEAD").strip()
    git("add", "-A")
    git("commit", "-qm", "archive a log")
    report = ci.check(repo, base, "HEAD")
    assert any("not an archived log pinned in policy.py" in p for p in report["problems"])     # not pinned
    monkeypatch.setattr(policy, "ARCHIVED_LOGS", {f"dev-records/agent-ops/archive/v1/{tid}.jsonl":
                                                  hashlib.sha256(data).hexdigest()})
    report = ci.check(repo, base, "HEAD")
    assert report["ok"], report["problems"]
    assert report["archived"] == [tid] and tid in report["task_states"]
    base = git("rev-parse", "HEAD").strip()
    (archive / f"{tid}.jsonl").write_bytes(_rechain(events[:-2]))
    git("commit", "-qam", "tidy the archive")
    report = ci.check(repo, base, "HEAD")
    assert any("an archived log changed or was deleted" in p for p in report["problems"])
    git("reset", "-q", "--hard", base)
    leak = [dict(e) for e in events]
    leak[1] = dict(leak[1], body={**leak[1]["body"], "note": "ghp_" + "a1B2" * 9})
    (archive / f"{tid[:-6]}abcdef.jsonl").write_bytes(_rechain([dict(e, task_id=tid[:-6] + "abcdef") for e in leak]))
    git("add", "-A")
    git("commit", "-qm", "a leaking archive")
    (archive / f"{tid[:-6]}abcdef.jsonl").unlink()
    git("add", "-A")
    git("commit", "-qm", "and gone again")
    report = ci.check(repo, base, "HEAD")
    assert any("sensitive content at" in p for p in report["problems"]), report["problems"]
