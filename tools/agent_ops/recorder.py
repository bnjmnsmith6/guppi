"""The recorder: how a worker writes to a task's log.  It computes every fact a worker must not declare.

* ``run`` executes a command itself in the worker's checkout and records the outcome (``tool_recorded``) with the
  subject it ran against: the commit and code tree, and anything modified or stray.
* ``acceptance`` runs criterion tests against a commit materialized from git objects with the oracle of the base
  (``change.materialize``), isolated (``capture.run(isolate=True)``).  Only such runs count as acceptance evidence.
* ``patch`` computes the candidate's identity, the class of every changed file, and test-awareness hits from git.  The
  worker supplies only its hypothesis, claims, uncertainties and rollback notes.
* Every append goes through ``machine.guard``, so a refused event is recorded as ``transition.refused`` and raised.

Owner decisions are written with ``owner``; they must cite the owner's GitHub object (or, in a synthetic task, carry
the synthetic marker).  The recorder never makes one up.
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path
from typing import Any

from . import capture, change, machine
from .records import Store

SCOPE = "freshness-sandbox"


def criterion(cid: str, ctype: str, statement: str, tests: list[str]) -> dict[str, Any]:
    """An acceptance criterion: ``defect`` (fails on the base, must pass on the candidate) or ``preserve`` (passes on
    both), checked by the pytest node ids ``tests``."""
    return {"id": cid, "type": ctype, "statement": statement, "check": {"tests": tests}}


def _repo_name(cwd: Path) -> str | None:
    """The repository a checkout belongs to, named after the directory holding its shared git directory (a worktree
    reports its repository, not itself)."""
    common = capture._git(["rev-parse", "--path-format=absolute", "--git-common-dir"], Path(cwd))
    if not common:
        return None
    p = Path(common)
    return (p.parent.name if p.name == ".git" else p.name.removesuffix(".git")) or None


class Recorder:
    def __init__(self, store: Store, task_id: str, actor: dict[str, Any], *, repo_name: str | None = None):
        self.store = store
        self.task_id = task_id
        self.actor = actor
        self.repo_name = repo_name
        self.extra_refs: dict[str, Any] = {}       # e.g. an idempotency key, added to every event this recorder writes
        self.based_on: str | None = None           # the last event the writer read (stale-view check)

    def as_(self, actor: dict[str, Any]) -> "Recorder":
        return Recorder(self.store, self.task_id, actor, repo_name=self.repo_name)

    def _repo(self, cwd: Path | None) -> dict[str, Any] | None:
        if cwd is None:
            return None
        g = capture.git_state(cwd)
        return {"name": self.repo_name or _repo_name(cwd), "branch": g["branch"], "worktree_id": Path(cwd).name,
                "head_commit": g["head_commit"]}

    def event(self, kind: str, body: dict[str, Any], *, basis: str = "self_reported", refs: dict[str, Any] | None = None,
              origin: dict[str, Any] | None = None, cwd: Path | None = None) -> dict[str, Any]:
        return self.store.append(self.task_id, kind=kind, actor=self.actor, basis=basis, body=body,
                                 refs={**self.extra_refs, **(refs or {})}, origin=origin, repo=self._repo(cwd),
                                 guard=machine.guard, based_on=self.based_on)

    # -- the kinds a worker writes ----------------------------------------------------------------------------------

    def report(self, title: str, observation: str, *, detection: dict[str, Any] | None = None, synthetic: bool = False,
               origin: dict[str, Any] | None = None, repository_root: str | None = None) -> dict[str, Any]:
        return self.event("task.reported", {"title": title, "observation": observation, "detection": detection,
                                            "synthetic": synthetic,
                                            "data_class": "synthetic" if synthetic else "repository",
                                            "repository_root": repository_root}, origin=origin)

    def transition(self, frm: str, to: str, reason: str, **extra: Any) -> dict[str, Any]:
        return self.event("task.transition", {"from": frm, "to": to, "reason": reason,
                                              "machine": {"version": machine.MACHINE_VERSION}, **extra})

    def hypothesis(self, hid: str, claim: str, location: str, mechanism: str, falsifier: dict[str, Any], *,
                   competes_with: list[str] | None = None, assumptions: list[str] | None = None) -> dict[str, Any]:
        """``falsifier`` = {check: the tests or observation that would show it false, expected_if_false}."""
        return self.event("hypothesis", {"hypothesis_id": hid, "claim": claim,
                                         "cause": {"location": location, "mechanism": mechanism},
                                         "falsifier": falsifier, "competes_with": competes_with or [],
                                         "assumptions": assumptions or []})

    def run(self, argv: list[str], *, cwd: Path, purpose: str, expect: str, criteria: list[str] | None = None,
            junit: bool = True, acknowledges: list[str] | None = None) -> dict[str, Any]:
        """Run ``argv`` in the worker's own checkout ``cwd``, as it is, and record it.  Such a run is evidence of what
        happened in that checkout; it never counts as acceptance evidence."""
        c = capture.run(argv, cwd=cwd, task_id=self.task_id, junit=junit)
        g = c.git
        subject = {"kind": "checkout", "commit": g["head_commit"],
                   "code_tree": change.code_tree_hash(cwd, g["head_commit"]) if g["head_commit"] else None,
                   "oracle_ref": None, "overlay": None, "stray": g["stray"], "modified": g["modified"],
                   "clean": g["clean"] is True}
        if g.get("stray_count", 0) > len(g["stray"]):
            subject["stray_count"] = g["stray_count"]
        if g.get("ignored"):
            subject["ignored"] = g["ignored"]
            if g["ignored_count"] > len(g["ignored"]):
                subject["ignored_count"] = g["ignored_count"]
        return self._record_run(c, subject, purpose, expect, criteria, acknowledges, cwd)

    def acceptance(self, *, repo: Path, commit: str, oracle_ref: str, tests: list[str], purpose: str = "verify",
                   expect: str = "pass", criteria: list[str] | None = None,
                   acknowledges: list[str] | None = None) -> dict[str, Any]:
        """Run pytest node ids ``tests`` against ``commit`` judged by the oracle of ``oracle_ref``: the tree is
        materialized from git objects into a fresh directory with no ``.git`` (``change.materialize``), and pytest runs
        isolated (``python -I``, allow-listed environment, no network where available)."""
        with tempfile.TemporaryDirectory(prefix="agentops-acceptance-") as tmp:
            dest = Path(tmp) / "tree"
            info = change.materialize(repo, commit, dest, oracle_ref)
            argv = [sys.executable, "-I", "-m", "pytest", "-q", "-p", "no:cacheprovider", *tests]
            c = capture.run(argv, cwd=dest, task_id=self.task_id, junit=True, isolate=True)
        subject = {"kind": "export", "commit": info["candidate"], "code_tree": change.code_tree_hash(repo, info["candidate"]),
                   "oracle_ref": info["oracle_ref"], "overlay": {"restored": info["restored"], "removed": info["removed"]},
                   "stray": [], "modified": [], "clean": True}
        return self._record_run(c, subject, purpose, expect, criteria, acknowledges, None)

    def _record_run(self, c: capture.Captured, subject: dict[str, Any], purpose: str, expect: str,
                    criteria: list[str] | None, acknowledges: list[str] | None, cwd: Path | None) -> dict[str, Any]:
        body = {"intent": {"purpose": purpose, "expect": expect, "criteria": criteria or []}, "subject": subject,
                "argv": c.argv, "exit_code": c.exit_code, "exit_meaning": c.exit_meaning, "timed_out": c.timed_out,
                "error": c.error, "started_at": c.started_at, "ended_at": c.ended_at, "duration_ms": c.duration_ms,
                "stdout": {"sha256": c.stdout_sha256, "bytes": c.stdout_bytes, "tail": c.stdout_tail},
                "stderr": {"sha256": c.stderr_sha256, "bytes": c.stderr_bytes, "tail": c.stderr_tail},
                "redactions": c.redactions, "junit": c.junit, "env": c.env, "confinement": c.confinement,
                "env_dropped_count": len(c.env_dropped)}
        refs = {"acknowledges": acknowledges} if acknowledges else {}
        return self.event("run", body, basis="tool_recorded", refs=refs, cwd=cwd)

    def patch(self, *, repo: Path, base: str, head: str, branch: str, hypothesis_id: str,
              claims: list[dict[str, Any]], uncertainties: list[str], rollback: dict[str, Any] | None = None,
              acknowledges: list[str] | None = None) -> dict[str, Any]:
        ident = change.candidate_identity(repo, base, head)
        cls = change.classify(repo, ident["base_commit"], ident["head_commit"])
        body = {"hypothesis_id": hypothesis_id,
                "candidate": {**ident, "branch": branch, "on_main": change.on_main(repo, ident["head_commit"])},
                "classification": cls["summary"],
                "files": [{"path": f["path"], "status": f["status"], "class": f["class"]} for f in cls["files"]],
                "test_awareness": change.test_awareness(repo, ident["base_commit"], ident["head_commit"]),
                "claims": claims, "uncertainties": uncertainties,
                "rollback": rollback or {"persistent_state": False, "instructions": "revert the merge commit"}}
        refs = {"acknowledges": acknowledges} if acknowledges else {}
        return self.event("patch.submitted", body, refs=refs)

    def verdict(self, verdict: str, *, candidate: dict[str, Any], criteria_hash: str, per_criterion: list[dict[str, Any]],
                cause_assessment: dict[str, Any], reason: str, challenges: list[str] | None = None,
                uncertainties: list[str] | None = None, acknowledges: list[str] | None = None) -> dict[str, Any]:
        return self.event("verification.verdict", {
            "verdict": verdict, "candidate": {"head_commit": candidate["head_commit"], "code_tree": candidate["code_tree"]},
            "criteria_hash": criteria_hash, "per_criterion": per_criterion, "cause_assessment": cause_assessment,
            "reason": reason, "challenges": challenges or [], "uncertainties": uncertainties or []},
            refs={"acknowledges": acknowledges} if acknowledges else {})

    def merge(self, *, repo: Path, merge_commit: str, approved_head: str, merge_method: str, reason: str,
              github: dict[str, Any] | None = None, synthetic_owner: str | None = None) -> dict[str, Any]:
        """Transcribe the owner's merge, with the tree-equivalence check computed here from git (CI recomputes it)."""
        check = change.merge_matches(repo, merge_commit, approved_head)
        return self.owner("merge", {"merge_commit": merge_commit, "approved_head": approved_head,
                                    "merge_method": merge_method, "tree_check": check,
                                    "deployment_state": "not_applicable", "reason": reason},
                          github=github, synthetic_owner=synthetic_owner)

    def verified(self, subject: str, result: dict[str, Any], verified_at: str) -> dict[str, Any]:
        """Record the result of a GitHub verification (github.py) of an owner decision, a CI result, or main's
        controls (``machine.CONTROLS``): the release guardian's step.  CI runs offline and does not re-check it; a
        failed result is final for that GitHub object (a new decision is a new object)."""
        return self.event("external.verified", {"subject": subject, "verified": result["verified"],
                                                "problems": result["problems"], "facts": result["facts"],
                                                "verified_at": verified_at}, basis="external")

    # -- owner decisions (transcribed, never made) -------------------------------------------------------------------

    def owner(self, kind: str, body: dict[str, Any], *, github: dict[str, Any] | None = None,
              synthetic_owner: str | None = None) -> dict[str, Any]:
        """Transcribe an owner decision.  ``github`` = {type, id, ...} names the owner's GitHub object; a synthetic
        task passes ``synthetic_owner`` instead (it must be ``machine.SYNTHETIC_OWNER``)."""
        if github is not None:
            from . import policy
            body = {**body, "decided_by": {"login": policy.OWNER_LOGIN}}
            refs = {"github": github}
        else:
            body = {**body, "decided_by": {"login": synthetic_owner}}
            refs = {"synthetic": True}
        return self.event(kind, body, basis="external", refs=refs)
