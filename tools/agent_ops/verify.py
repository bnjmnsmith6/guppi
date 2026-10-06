"""What CI checks independently of the log: the claims a log makes are re-derived, never trusted.

* ``replay_acceptance``: re-runs every criterion's tests against the base and the current candidate, each materialized
  with the task's oracle and run isolated, and reports every criterion whose outcome is not what acceptance requires
  (a defect criterion fails on the base and passes on the candidate; a preserve criterion passes on both).  A log
  whose verifier runs were hand-written passes the state machine; it does not pass this.
* ``recompute_candidate``: the candidate's code tree and change classes, recomputed from git and compared with what
  the patch event recorded.
* ``verify_external``: every owner decision, approval, merge and CI result in a real task, checked through the GitHub
  API (github.py).  A synthetic task has none to check, and says so.
* ``recompute_merges``: each merge event's tree check, recomputed with ``change.merge_matches``.

``agentops ci-check`` (ci.py) runs ``replay_acceptance``, ``recompute_candidate`` and ``recompute_merges`` for every
committed real-task log the change adds or extends, whose commits are in the repository.  A synthetic task's commits
live in a throwaway sandbox, so for synthetic logs these run only where the sandbox exists (the experiment).
``verify_external`` needs the GitHub API: CI runs offline, without a token, so it is the release guardian's step
(``agentops verify-github``), recorded as ``external.verified``, and not re-checked by CI.
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from . import audit, capture, change, machine


def _outcomes(repo: Path, commit: str, oracle_ref: str, tests: list[str], task_id: str) -> dict[str, str]:
    with tempfile.TemporaryDirectory(prefix="agentops-replay-") as tmp:
        dest = Path(tmp) / "tree"
        change.materialize(repo, commit, dest, oracle_ref)
        c = capture.run([sys.executable, "-I", "-m", "pytest", "-q", "-p", "no:cacheprovider", *tests], cwd=dest,
                        task_id=task_id, junit=True, isolate=True)
    cases = {x["id"]: x["outcome"] for x in (c.junit or {}).get("cases", [])}
    return {t: cases.get(audit.junit_id(t), "missing") for t in tests}


def replay_acceptance(repo: Path, task: machine.Task) -> list[dict[str, Any]]:
    """Problems found by re-running the criteria; empty when the candidate meets every criterion."""
    cand = task.candidate
    if cand is None or not task.criteria:
        return []
    tests = sorted({t for c in task.criteria for t in (c.get("check") or {}).get("tests") or []})
    try:
        base = _outcomes(repo, task.base_commit, task.oracle_ref, tests, task.task_id)
        head = _outcomes(repo, cand["head_commit"], task.oracle_ref, tests, task.task_id)
    except (subprocess.CalledProcessError, change.MaterializeError):
        return [{"criterion": None, "problem": "the candidate's or the base's commits are not in the repository (a "
                                               "squash-merged head whose branch was deleted, or a fork): fetch them"}]
    problems = []
    for c in task.criteria:
        ts = c["check"]["tests"]
        on_base = {base[t] for t in ts}
        on_head = {head[t] for t in ts}
        if on_head != {"passed"}:
            problems.append({"criterion": c["id"], "problem": f"{c['id']} does not pass on the candidate in the "
                                                              f"independent replay"})
        if c["type"] == "defect" and "failed" not in on_base:
            problems.append({"criterion": c["id"], "problem": f"{c['id']} does not fail on the base in the "
                                                              f"independent replay"})
        if c["type"] == "preserve" and on_base != {"passed"}:
            problems.append({"criterion": c["id"], "problem": f"{c['id']} does not pass on the base in the "
                                                              f"independent replay"})
    return problems


def recompute_candidate(repo: Path, task: machine.Task) -> list[str]:
    """Differences between each recorded candidate and what git says about it: the code tree, the change id, the
    change classes, the changed files and the test-awareness hits (a hand-written patch event cannot hide one)."""
    problems = []
    for patch in task.patches:
        cand = patch["body"]["candidate"]
        try:
            ident = change.candidate_identity(repo, cand["base_commit"], cand["head_commit"])
            cls = change.classify(repo, cand["base_commit"], cand["head_commit"])
            aware = change.test_awareness(repo, cand["base_commit"], cand["head_commit"])
        except (subprocess.CalledProcessError, KeyError, TypeError):
            problems.append(f"seq {patch['seq']}: the candidate's commits are not in the repository")
            continue
        if ident["code_tree"] != cand.get("code_tree") or ident.get("change_id") != cand.get("change_id"):
            problems.append(f"seq {patch['seq']}: recorded code tree or change id differs from the commit's")
        if cls["summary"] != patch["body"]["classification"]:
            problems.append(f"seq {patch['seq']}: recorded change classes differ from git's")
        files = [{"path": f["path"], "status": f["status"], "class": f["class"]} for f in cls["files"]]
        if files != patch["body"].get("files"):
            problems.append(f"seq {patch['seq']}: recorded changed files differ from git's")
        if aware != patch["body"].get("test_awareness"):
            problems.append(f"seq {patch['seq']}: recorded test-awareness hits differ from git's")
    return problems


def replay_every_acceptance(repo: Path, events: list[dict[str, Any]], task_id: str) -> list[str]:
    """``replay_acceptance`` for every candidate the log ever accepted, under the criteria in force when it was
    accepted, whatever the task's state now (a forged acceptance later blocked, rejected or rolled back included)."""
    problems, seen = [], set()
    approved = machine.approved_expunges(events)      # an expunge decided after an acceptance covers its prefix too
    for i, e in enumerate(events):
        if e["kind"] == "task.transition" and e["body"].get("to") == "ACCEPTED":
            at = machine.replay(task_id, events[:i + 1], strict=False, approved=approved)
            key = ((at.candidate or {}).get("code_tree"), at.criteria_hash)
            if at.candidate is None or key in seen:
                continue
            seen.add(key)
            problems += [f"seq {e['seq']}: {p['problem']}" for p in replay_acceptance(repo, at)]
    return problems


def recompute_merges(repo: Path, task: machine.Task) -> list[str]:
    """Each merge event's tree check, recomputed."""
    problems = []
    for m in task.merges:
        b = m["body"]
        try:
            r = change.merge_matches(repo, b["merge_commit"], b["approved_head"])
        except (subprocess.CalledProcessError, KeyError):
            problems.append(f"seq {m['seq']}: the merge's commits are not in the repository")
            continue
        if r != b.get("tree_check"):
            problems.append(f"seq {m['seq']}: the recorded tree check differs from git's ({r['problem'] or 'matches'})")
    return problems


def needs_record(task: machine.Task, subject: str, result: dict[str, Any]) -> bool:
    """Whether a fresh check of ``subject`` says something the log does not.  A conclusive check is recorded when no
    conclusive one is, or when the latest disagrees (a forged success contradicted by GitHub; main's controls
    changed).  An inconclusive one (GitHub could not be read) is recorded only when nothing is, to show the attempt."""
    every = task.verified.get(subject) or []
    fresh = machine.verification_result(result)
    if fresh["inconclusive"]:
        return not every
    recorded = [r for r in every if not r["inconclusive"]]
    return not recorded or recorded[-1]["ok"] != fresh["ok"]


def verify_external(task: machine.Task, gh) -> list[dict[str, Any]]:
    """Each external event of a real task, checked through the GitHub API."""
    from . import github
    if task.synthetic:
        return []
    out = []
    cited: dict[tuple[Any, ...], int] = {}             # one owner action on GitHub verifies one decision event
    for ev in task.events:
        if ev["kind"] not in machine.EXTERNAL_KINDS:
            continue
        ref = ev["refs"].get("github") or {}
        kind, body = ev["kind"], ev["body"]
        if kind == "approval":
            r = github.verify_approval(gh, pr=ref.get("pr", 0), review_id=ref.get("id", 0),
                                       head_sha=(body.get("candidate") or {}).get("head_commit", ""))
        elif kind == "merge":
            r = github.verify_merge(gh, pr=ref.get("pr", 0), merge_sha=body.get("merge_commit", ""),
                                    approved_head=body.get("approved_head", ""))
        elif kind == "ci.result":
            r = github.verify_ci_run(gh, run_id=body.get("run_id", 0), head_sha=body.get("head_sha", ""))
        else:
            r = github.verify_comment(gh, comment_id=ref.get("id", 0), task_id=task.task_id, kind=kind, body=body)
        key = (kind, ref.get("type"), ref.get("pr"), ref.get("id"))
        if kind in machine.OWNER_KINDS:
            if key in cited:                  # a copy of an earlier decision, even a verbatim one, is not a new one
                r = {**r, "verified": False, "problems": r["problems"] + [
                    f"this GitHub object already verified the decision at seq {cited[key]}: one owner action verifies "
                    f"one decision"]}
            cited.setdefault(key, ev["seq"])
        out.append({"event_id": ev["event_id"], "seq": ev["seq"], "kind": kind, **r})
    return out
