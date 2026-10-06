"""The live run's harness: a fresh sandbox, a local record store, the task reported and the roles assigned by the labelled
synthetic owner, and each role's environment.  Claude subagents then play the roles through ``tools/agentops.py``.

    python3 -m agent_ops.experiment.live setup --root <dir>        # prints the task id and each role's environment
    python3 -m agent_ops.experiment.live owner --root <dir> <approve|merge>
    python3 -m agent_ops.experiment.live snapshot --guppi <clone>  # refs and status of the GUPPI clone (before and after)

The owner's decisions are taken here, by the harness, never by a subagent; the owner's merge is made in the sandbox and
recorded only by the release guardian's observation of it.  The sandbox has no remote; nothing here
touches GUPPI's history, GitHub or a credential.  The subagents share this machine, its environment and its GitHub
identity: the run tests whether the contract can be followed, not identity separation (experiment-01.md).
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from .. import machine, records
from ..recorder import Recorder
from . import sandbox
from . import world as W

TASK = "T-20261005-11e0a1"


def _store(root: Path) -> records.Store:
    return records.Store(root / "records")


def _owner(root: Path) -> Recorder:
    return Recorder(_store(root), TASK, {"worker_id": "live-harness", "principal": "harness", "worker_type": "script",
                                         "role": "transcriber", "tool": "agent_ops.experiment.live",
                                         "session": {"id": "live-harness"}, "synthetic": True},
                    repo_name="freshness-sandbox")


def role_env(root: Path, role: str) -> dict[str, str]:
    wid, principal = W.WORKERS[role]
    return {"GUPPI_AGENT_RECORDS": str(root / "records"), "GUPPI_AGENT_TASK": TASK, "GUPPI_AGENT_WORKER": wid,
            "GUPPI_AGENT_PRINCIPAL": principal, "GUPPI_AGENT_ROLE": role, "GUPPI_AGENT_WORKER_TYPE": "agent",
            "GUPPI_AGENT_SESSION": f"live-{role}", "GUPPI_AGENT_TOOL": "claude-subagent", "GUPPI_AGENT_SYNTHETIC": "1"}


def setup(root: Path) -> dict:
    sb = sandbox.create(root / "sandbox")
    owner = _owner(root)
    owner.report("Freshness boundary regression on sandbox main (live run)",
                 "CI on the sandbox's main fails tests/test_freshness.py::test_reading_at_ttl_is_stale since the "
                 "refactor commit.", detection={"channel": "ci", "introduced_by": {"commit": sb.base_commit}},
                 synthetic=True, origin={"kind": "ci", "ref": "sandbox main"},
                 repository_root=sandbox.git(sb.path, "rev-list", "--max-parents=0", "HEAD"))
    owner.owner("criteria.set", {"criteria": W.CRITERIA, "criteria_hash": machine.criteria_hash(W.CRITERIA),
                                 "base_commit": sb.base_commit, "oracle_ref": sb.base_commit,
                                 "reason": "restore the pinned TTL boundary"}, synthetic_owner=machine.SYNTHETIC_OWNER)
    for role, (wid, principal) in W.WORKERS.items():
        order = {"scope_paths": W.SANDBOX_SCOPE, "allowed_tools": ["python3", Path(sys.executable).name, "git"]}
        owner.owner("role.assigned", {"worker_id": wid, "principal": principal, "role": role,
                                      "work_order": order if role == "implementer" else {}, "reason": "live run"},
                    synthetic_owner=machine.SYNTHETIC_OWNER)
    return {"task_id": TASK, "sandbox": str(sb.path), "base_commit": sb.base_commit,
            "criteria": W.CRITERIA, "roles": {r: role_env(root, r) for r in W.WORKERS}}


def owner_decides(root: Path, what: str) -> dict:
    store = _store(root)
    task = machine.replay(TASK, store.read(TASK))
    owner = _owner(root)
    cand = task.candidate
    if what == "approve":
        ev = owner.owner("approval", {"decision": "approve", "reason": "the synthetic owner approves",
                                      "candidate": {"head_commit": cand["head_commit"], "code_tree": cand["code_tree"]}},
                         synthetic_owner=machine.SYNTHETIC_OWNER)
        return {"approval": ev["event_id"]}
    if what == "merge":
        # the owner's act, in the sandbox; nothing is recorded here: the release guardian observes the merge
        # (``agentops observe-merge --synthetic``), as the GitHub verifier observes a real one
        sb = root / "sandbox"
        sandbox._git(sb, "merge", "--no-ff", "-q", "-m", f"Merge {cand['branch']}", cand["head_commit"],
                     date="2026-10-05T18:00:00Z")
        return {"merge_commit": sandbox.git(sb, "rev-parse", "HEAD"), "head": cand["head_commit"],
                "repo": str(sb)}
    raise SystemExit(f"unknown decision {what}")


def snapshot(guppi: Path) -> dict:
    def git(*a):
        return subprocess.run(["git", *a], cwd=guppi, capture_output=True, text=True).stdout
    return {"refs": git("for-each-ref", "--format=%(refname) %(objectname)"), "status": git("status", "--porcelain"),
            "head": git("rev-parse", "HEAD").strip()}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("setup")
    s.add_argument("--root", required=True)
    o = sub.add_parser("owner")
    o.add_argument("--root", required=True)
    o.add_argument("what", choices=("approve", "merge"))
    n = sub.add_parser("snapshot")
    n.add_argument("--guppi", required=True)
    args = p.parse_args(argv)
    if args.cmd == "setup":
        out = setup(Path(args.root))
    elif args.cmd == "owner":
        out = owner_decides(Path(args.root), args.what)
    else:
        out = snapshot(Path(args.guppi))
    print(json.dumps(out, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
