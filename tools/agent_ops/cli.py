"""``agentops``: the command line a worker (a person, a script, an LLM agent) records through.

Contract (docs/agent-ops/architecture.md, "The worker interface"):

* every command prints exactly one JSON object on stdout; human-readable text goes to stderr; it never prompts;
* exit codes: 0 ok; 2 usage or schema error; 3 refused (the refusal is recorded); 4 invalid log; 5 stale view or lost
  race (re-read, decide again); 6 external verification failed;
* identity comes from the environment the launcher set (``GUPPI_AGENT_WORKER``, ``GUPPI_AGENT_PRINCIPAL``,
  ``GUPPI_AGENT_ROLE``, ``GUPPI_AGENT_SESSION``), never from a flag;
* ``--based-on <event_id>`` names the last event the worker read; ``--idempotency-key`` makes a retried call safe
  (same key and content: the original event is returned; different content: refused);
* ``--dry-run`` writes nothing, records no refusal, and is never evidence;
* the store is ``GUPPI_AGENT_REMOTE`` (a records branch on that remote: the canonical layout) or else
  ``GUPPI_AGENT_RECORDS`` (a local directory), or ``--store``.

Owner decisions cannot be recorded here as decisions: ``transcribe`` copies one that the owner made on GitHub and names
the GitHub object; the release guardian verifies it (``verify-github``).  A merge is not transcribed at all: the owner
merges on GitHub, and the release guardian (in a real task, the verifier principal) records what GitHub says about the
pull request (``observe-merge``).

Evidence comes from ``check`` (an export the recorder materializes from git objects); ``run`` records a command in the
worker's own checkout, as a diagnostic.  Neither records the command's output: it is printed to stderr, never stored.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from . import correlation, gaps, history, machine, records, schema
from .recorder import Recorder

EXIT_OK, EXIT_USAGE, EXIT_REFUSED, EXIT_INVALID, EXIT_STALE, EXIT_VERIFY = 0, 2, 3, 4, 5, 6
WORKER_KINDS = ("observation", "hypothesis", "hypothesis.status", "question", "review", "finding.disposed",
                "verification.verdict", "release.check", "observation.plan", "post_change.check", "gap.report",
                "instrumentation.proposed", "history.report", "external.verified", "ci.result")


class Usage(Exception):
    pass


def _out(obj: dict[str, Any], code: int) -> int:
    sys.stdout.write(json.dumps(obj, sort_keys=True) + "\n")
    return code


def _actor(args) -> dict[str, Any]:
    env = os.environ
    wid, principal = env.get("GUPPI_AGENT_WORKER"), env.get("GUPPI_AGENT_PRINCIPAL")
    if not wid or not principal:
        raise Usage("set GUPPI_AGENT_WORKER and GUPPI_AGENT_PRINCIPAL (the launcher sets them; there is no flag)")
    return {"worker_id": wid, "principal": principal, "worker_type": env.get("GUPPI_AGENT_WORKER_TYPE", "agent"),
            "role": env.get("GUPPI_AGENT_ROLE"), "model": env.get("GUPPI_AGENT_MODEL"),
            "tool": env.get("GUPPI_AGENT_TOOL", "agentops-cli"), "synthetic": env.get("GUPPI_AGENT_SYNTHETIC") == "1",
            "session": {"id": env.get("GUPPI_AGENT_SESSION"), "parent_id": env.get("GUPPI_AGENT_PARENT_SESSION"),
                        "launcher": env.get("GUPPI_AGENT_LAUNCHER", "orchestrator")}}


def _store(args):
    spec = args.store or (f"branch:{os.environ['GUPPI_AGENT_REMOTE']}" if os.environ.get("GUPPI_AGENT_REMOTE")
                          else f"local:{os.environ.get(records.RECORDS_ENV) or records.default_root()}")
    kind, _, where = spec.partition(":")
    if kind == "local":
        return records.Store(Path(where))
    if kind == "branch":
        from .branchstore import BranchStore
        state = Path(os.environ.get("GUPPI_AGENT_STATE") or records.default_root()) / "branch-cache"
        return BranchStore(where, state)
    raise Usage(f"unknown store {spec!r} (local:<dir> or branch:<remote>)")


def _task_id(args) -> str:
    tid = args.task or os.environ.get(correlation.TASK_ENV)
    if not correlation.is_task_id(tid):
        raise Usage("--task (or GUPPI_AGENT_TASK) must be a task id like T-20261005-0a1b2c")
    return tid


def _body(args) -> dict[str, Any]:
    if not args.body_file:
        return {}
    raw = Path(args.body_file).read_text() if args.body_file != "-" else sys.stdin.read()
    try:
        value = json.loads(raw, object_pairs_hook=schema._no_duplicates, parse_constant=schema._no_constants)
    except (json.JSONDecodeError, schema.SchemaError) as exc:
        raise Usage(f"body is not strict JSON: {exc}") from None
    if not isinstance(value, dict):
        raise Usage("body must be a JSON object")
    schema.canonical(value)                                       # refuses floats and non-JSON values
    return value


def _summary(task: machine.Task) -> dict[str, Any]:
    return {"state": task.state, "seq": len(task.events) - 1}


def _append(args, store, tid: str, kind: str, fn) -> int:
    before = machine.replay(tid, store.read(tid))
    if getattr(args, "dry_run", False):
        try:
            probe = records.seal(records.now_ts, tid, before.events, kind=kind, actor=_actor(args),
                                 basis=getattr(args, "basis", "self_reported") or "self_reported", body=_body(args),
                                 refs={}, origin=None, repo=None)
            machine.check(before, probe)
            return _out({"ok": True, "dry_run": True, "state_before": before.state}, EXIT_OK)
        except records.Refused as r:
            return _out({"ok": False, "dry_run": True, "code": r.code, "missing": [r.detail]}, EXIT_REFUSED)
    try:
        ev = fn()
    except records.Refused as r:
        code = EXIT_STALE if r.code == "stale_view" else EXIT_REFUSED
        return _out({"ok": False, "code": r.code, "missing": [r.detail], "state_before": before.state}, code)
    if ev["event_id"] in {e["event_id"] for e in before.events}:
        return _out({"ok": True, "replayed": True, "event_id": ev["event_id"], "seq": ev["seq"],
                     "state_before": before.state, "state_after": before.state}, EXIT_OK)
    after = machine.replay(tid, store.read(tid))
    return _out({"ok": True, "event_id": ev["event_id"], "seq": ev["seq"], "state_before": before.state,
                 "state_after": after.state}, EXIT_OK)


def _recorder(args, store, tid) -> Recorder:
    """A recorder for this call: every event it writes carries the call's idempotency key and stale-view check."""
    rec = Recorder(store, tid, _actor(args))
    if getattr(args, "idempotency_key", None):
        rec.extra_refs = {"idempotency_key": args.idempotency_key}
    rec.based_on = getattr(args, "based_on", None)
    return rec


def _refs(args) -> dict[str, Any]:
    refs: dict[str, Any] = {}
    if getattr(args, "idempotency_key", None):
        refs["idempotency_key"] = args.idempotency_key
    if getattr(args, "acknowledges", None):
        refs["acknowledges"] = args.acknowledges
    return refs


# -- commands -------------------------------------------------------------------------------------------------------------

def cmd_new_task(args) -> int:
    tid = correlation.new_task_id()
    return _out({"ok": True, "task_id": tid, "branch": correlation.branch_name(tid, args.slug or "work"),
                 "trailer": correlation.trailer(tid)}, EXIT_OK)


def cmd_record(args) -> int:
    store, tid = _store(args), _task_id(args)
    if args.kind not in WORKER_KINDS:
        raise Usage(f"{args.kind} is not recorded with 'record' (owner decisions: 'transcribe'; runs: 'run'; "
                    f"patches: 'patch'; transitions: 'transition')")
    basis = args.basis or ("external" if args.kind in ("external.verified", "ci.result") else "self_reported")
    rec = _recorder(args, store, tid)
    return _append(args, store, tid, args.kind,
                   lambda: store.append(tid, kind=args.kind, actor=rec.actor, basis=basis, body=_body(args),
                                        refs=_refs(args), guard=machine.guard, based_on=args.based_on))


def cmd_report(args) -> int:
    store, tid = _store(args), _task_id(args)
    rec = _recorder(args, store, tid)
    return _append(args, store, tid, "task.reported",
                   lambda: rec.report(args.title, args.observation, synthetic=args.synthetic,
                                      origin={"kind": args.origin, "ref": args.origin_ref}))


def cmd_transition(args) -> int:
    store, tid = _store(args), _task_id(args)
    rec = _recorder(args, store, tid)
    extra = {"resolution": args.resolution} if args.resolution else {}
    body = {"from": args.frm, "to": args.to, "reason": args.reason, "machine": {"version": machine.MACHINE_VERSION},
            **extra}
    return _append(args, store, tid, "task.transition",
                   lambda: store.append(tid, kind="task.transition", actor=rec.actor, basis="self_reported", body=body,
                                        refs=_refs(args), guard=machine.guard, based_on=args.based_on))


def cmd_run(args) -> int:
    store, tid = _store(args), _task_id(args)
    if args.argv and args.argv[0] == "--":
        args.argv = args.argv[1:]
    if not args.argv:
        raise Usage("give the command after --")
    rec = _recorder(args, store, tid)
    criteria = [c for c in (args.criteria or "").split(",") if c]
    code = _append(args, store, tid, "run",
                   lambda: rec.run(args.argv, cwd=Path(args.cwd or "."), purpose=args.purpose, expect=args.expect,
                                   criteria=criteria, junit=args.junit, acknowledges=args.acknowledges))
    _show_output(rec)
    return code


def cmd_check(args) -> int:
    store, tid = _store(args), _task_id(args)
    rec = _recorder(args, store, tid)
    criteria = [c for c in (args.criteria or "").split(",") if c]
    code = _append(args, store, tid, "run",
                   lambda: rec.acceptance(repo=Path(args.repo), commit=args.commit, oracle_ref=args.oracle_ref,
                                          tests=args.tests, purpose=args.purpose, expect=args.expect,
                                          criteria=criteria, acknowledges=args.acknowledges))
    _show_output(rec)
    return code


def cmd_patch(args) -> int:
    store, tid = _store(args), _task_id(args)
    rec = _recorder(args, store, tid)
    claims = json.loads(Path(args.claims_file).read_text()) if args.claims_file else []
    rollback = json.loads(Path(args.rollback_file).read_text()) if args.rollback_file else None
    return _append(args, store, tid, "patch.submitted",
                   lambda: rec.patch(repo=Path(args.repo), base=args.base, head=args.head, branch=args.branch,
                                     hypothesis_id=args.hypothesis, claims=claims, uncertainties=args.uncertainty or [],
                                     rollback=rollback, acknowledges=args.acknowledges))


def cmd_transcribe(args) -> int:
    """Copy an owner decision made on GitHub (or, in a synthetic task, by the labelled synthetic owner)."""
    store, tid = _store(args), _task_id(args)
    if args.kind not in machine.OWNER_KINDS:
        raise Usage(f"transcribe takes one of {', '.join(machine.OWNER_KINDS)}")
    rec = _recorder(args, store, tid)
    github = {"type": args.github_type, "id": args.github_id, **({"pr": args.pr} if args.pr else {})} \
        if args.github_id is not None else None
    if github is None and not args.synthetic_owner:
        raise Usage("name the GitHub object (--github-type and --github-id), or --synthetic-owner in a synthetic task")
    body = _body(args)
    return _append(args, store, tid, args.kind,
                   lambda: rec.owner(args.kind, body, github=github,
                                     synthetic_owner=machine.SYNTHETIC_OWNER if args.synthetic_owner else None))


def cmd_observe_merge(args) -> int:
    """Record what GitHub says about the pull request (a real task, read-only token from GITHUB_TOKEN if set), or, with
    ``--synthetic``, the synthetic owner's merge in the sandbox.  The merged tree is checked in a fresh clone of
    ``--repo``."""
    from . import github, policy
    if not policy.MERGE_OBSERVATION_ENABLED:          # nothing is read from GitHub and nothing is recorded
        return _out({"ok": False, "code": "merge_disabled",
                     "missing": ["merge observation is disabled in v1 (policy.py): the control plane ends at APPROVED"]},
                    EXIT_REFUSED)
    store, tid = _store(args), _task_id(args)
    rec = _recorder(args, store, tid)
    if args.synthetic:
        if not (args.merge_commit and args.head):
            raise Usage("a synthetic observation names --merge-commit and --head")
        gh = None
    else:
        if args.merge_commit or args.head:
            raise Usage("a real task's merge is read from GitHub: --merge-commit and --head are for --synthetic only")
        gh = github.GitHub(policy.REPOSITORY, token=os.environ.get("GITHUB_TOKEN"))

    def observe():
        try:
            return rec.observe_merge(repo=Path(args.repo), pr=args.pr, observed_at=records.now_ts(), gh=gh,
                                     merge_commit=args.merge_commit, head=args.head)
        except github.Unobservable as exc:
            raise Usage(f"the merge could not be observed: {exc}") from None
    return _append(args, store, tid, "merge.observed", observe)


def _show_output(rec: Recorder) -> None:
    """The last command's output, for the worker to read: printed to stderr, never recorded."""
    for name in ("stdout", "stderr"):
        data = rec.last_outputs.get(name) or b""
        if data:
            print(f"--- {name} (not recorded) ---", file=sys.stderr)
            sys.stderr.write(data.decode("utf-8", errors="replace"))


def _missing(task: machine.Task, principal: str) -> list[dict[str, Any]]:
    """For each state reachable from here, what the log still lacks (the guard's own refusal text)."""
    out = []
    targets = [to for to, frm in machine.EDGES.items() if task.state in frm]
    if task.state == "BLOCKED" and task.blocked_from:
        targets = [task.blocked_from]
    for to in targets:
        try:
            if task.state in machine.EDGES.get(to, ()):
                machine.condition(task, to, principal, {"resolution": "fixed"} if to == "CLOSED" else {})
            out.append({"to": to, "ready": True})
        except records.Refused as r:
            out.append({"to": to, "ready": False, "code": r.code, "missing": r.detail})
    return out


def cmd_status(args) -> int:
    store, tid = _store(args), _task_id(args)
    try:
        task = machine.replay(tid, store.read(tid))
    except (records.LogError, records.Refused) as exc:
        return _out({"ok": False, "code": "invalid_log", "detail": str(exc)}, EXIT_INVALID)
    principal = os.environ.get("GUPPI_AGENT_PRINCIPAL", "")
    roles = sorted(r for r in machine.ROLES if task.holds(principal, r))
    may = sorted({k for k, rs in machine.ROLE_KINDS.items() if any(r in roles for r in rs)}
                 | (set(machine.ANY_ASSIGNED) if roles else set()))
    status = machine.status(task)
    status.update(ok=True, your_roles=roles, you_may_record=may, next=_missing(task, principal),
                  head={"seq": task.events[-1]["seq"], "event_id": task.events[-1]["event_id"]} if task.events else None)
    return _out(status, EXIT_OK)


def cmd_validate(args) -> int:
    store = _store(args)
    tasks = [args.task] if args.task else (store.tasks() if hasattr(store, "tasks") else [])
    results = {}
    code = EXIT_OK
    for tid in tasks:
        try:
            results[tid] = machine.replay(tid, store.read(tid)).state
        except (records.LogError, records.Refused) as exc:
            results[tid] = f"invalid: {exc}"
            code = EXIT_INVALID
    return _out({"ok": code == EXIT_OK, "tasks": results}, code)


def cmd_report_gaps(args) -> int:
    store, tid = _store(args), _task_id(args)
    task = machine.replay(tid, store.read(tid))
    return _out({"ok": True, "gap_report": gaps.generate(task, auditor=os.environ.get("GUPPI_AGENT_PRINCIPAL", "")),
                 "history": history.generate(task)}, EXIT_OK)


def cmd_export(args) -> int:
    store, tid = _store(args), _task_id(args)
    dest = records.export(store, tid, Path(args.repo))
    return _out({"ok": True, "path": str(dest)}, EXIT_OK)


def cmd_verify_github(args) -> int:
    """Check every owner decision and CI result of a real task (and main's controls) through the GitHub API, with a
    read-only token from GITHUB_TOKEN if set, and record the results."""
    from . import github, policy, verify
    store, tid = _store(args), _task_id(args)
    task = machine.replay(tid, store.read(tid))
    gh = github.GitHub(policy.REPOSITORY, token=os.environ.get("GITHUB_TOKEN"))
    results = verify.verify_external(task, gh)
    controls = github.main_branch_controls(gh)
    if args.record:                      # every subject is re-checked; a result is recorded when it is new or differs
        rec = _recorder(args, store, tid)
        stamp = records.now_ts()
        for subject, r in [(r["event_id"], r) for r in results] + [(machine.CONTROLS, controls)]:
            if verify.needs_record(task, subject, r):
                rec.verified(subject, r, stamp)
    ok = all(r["verified"] for r in results) and controls["verified"]
    return _out({"ok": ok, "results": [{k: r[k] for k in ("seq", "kind", "verified", "problems")} for r in results],
                 "main_branch_controls": controls}, EXIT_OK if ok else EXIT_VERIFY)


def cmd_ci_check(args) -> int:
    from . import ci
    report = ci.check(Path(args.repo), args.base, args.head, pr_body=os.environ.get("PR_BODY", ""), push=args.push,
                      records_branch=args.records_branch)
    print(ci.render(report), file=sys.stderr)
    return _out(report, EXIT_OK if report["ok"] else EXIT_INVALID)


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="agentops", description=__doc__.split("\n\n")[0])
    p.add_argument("--store", help="local:<dir> or branch:<remote>")
    sub = p.add_subparsers(dest="command", required=True)

    def common(sp, *, writes=True):
        sp.add_argument("--task")
        if writes:
            sp.add_argument("--based-on", dest="based_on")
            sp.add_argument("--idempotency-key", dest="idempotency_key")
            sp.add_argument("--dry-run", dest="dry_run", action="store_true")
            sp.add_argument("--acknowledges", nargs="*")
        return sp

    sp = sub.add_parser("new-task")
    sp.add_argument("--slug")
    sp.set_defaults(fn=cmd_new_task)
    sp = common(sub.add_parser("report"))
    sp.add_argument("--title", required=True)
    sp.add_argument("--observation", required=True)
    sp.add_argument("--synthetic", action="store_true")
    sp.add_argument("--origin", default="agent", choices=("owner", "agent", "script", "self", "ci"))
    sp.add_argument("--origin-ref", dest="origin_ref")
    sp.set_defaults(fn=cmd_report, body_file=None)
    sp = common(sub.add_parser("record"))
    sp.add_argument("kind")
    sp.add_argument("--body-file", dest="body_file", required=True)
    sp.add_argument("--basis")
    sp.set_defaults(fn=cmd_record)
    sp = common(sub.add_parser("transition"))
    sp.add_argument("--from", dest="frm", required=True)
    sp.add_argument("--to", required=True)
    sp.add_argument("--reason", required=True)
    sp.add_argument("--resolution")
    sp.set_defaults(fn=cmd_transition, body_file=None)
    sp = common(sub.add_parser("run"))
    sp.add_argument("--purpose", required=True, choices=("reproduce", "verify", "regression", "explore", "mutation",
                                                         "command"))
    sp.add_argument("--expect", required=True, choices=("fail", "pass", "unknown"))
    sp.add_argument("--criteria")
    sp.add_argument("--cwd")
    sp.add_argument("--junit", action="store_true", help="the command is pytest: record the exact test outcomes")
    sp.add_argument("argv", nargs=argparse.REMAINDER)
    sp.set_defaults(fn=cmd_run, body_file=None)
    sp = common(sub.add_parser("check", help="an acceptance run: materialized, isolated, judged by the oracle ref"))
    sp.add_argument("--repo", required=True)
    sp.add_argument("--commit", required=True)
    sp.add_argument("--oracle-ref", dest="oracle_ref", required=True)
    sp.add_argument("--purpose", default="verify", choices=("reproduce", "verify", "regression"))
    sp.add_argument("--expect", required=True, choices=("fail", "pass"))
    sp.add_argument("--criteria")
    sp.add_argument("tests", nargs="+")
    sp.set_defaults(fn=cmd_check, body_file=None)
    sp = common(sub.add_parser("patch"))
    sp.add_argument("--repo", required=True)
    sp.add_argument("--base", required=True)
    sp.add_argument("--head", required=True)
    sp.add_argument("--branch", required=True)
    sp.add_argument("--hypothesis", required=True)
    sp.add_argument("--claims-file", dest="claims_file")
    sp.add_argument("--rollback-file", dest="rollback_file")
    sp.add_argument("--uncertainty", action="append")
    sp.set_defaults(fn=cmd_patch, body_file=None)
    sp = common(sub.add_parser("transcribe"))
    sp.add_argument("kind")
    sp.add_argument("--body-file", dest="body_file", required=True)
    sp.add_argument("--github-type", dest="github_type", choices=("issue_comment", "review"))
    sp.add_argument("--github-id", dest="github_id", type=int)
    sp.add_argument("--pr", type=int)
    sp.add_argument("--synthetic-owner", dest="synthetic_owner", action="store_true")
    sp.set_defaults(fn=cmd_transcribe)
    sp = common(sub.add_parser("status"), writes=False)
    sp.set_defaults(fn=cmd_status)
    sp = common(sub.add_parser("validate"), writes=False)
    sp.set_defaults(fn=cmd_validate)
    sp = common(sub.add_parser("reports"), writes=False)
    sp.set_defaults(fn=cmd_report_gaps)
    sp = common(sub.add_parser("export"), writes=False)
    sp.add_argument("--repo", required=True)
    sp.set_defaults(fn=cmd_export)
    sp = common(sub.add_parser("observe-merge", help="record what GitHub says about the pull request's merge"))
    sp.add_argument("--pr", type=int, required=True)
    sp.add_argument("--repo", default=".", help="a clone holding the merge's commits (the tree check runs in a fresh "
                                                 "clone of it)")
    sp.add_argument("--synthetic", action="store_true", help="a synthetic task: the synthetic owner's sandbox merge")
    sp.add_argument("--merge-commit", dest="merge_commit")
    sp.add_argument("--head")
    sp.set_defaults(fn=cmd_observe_merge, body_file=None)
    sp = common(sub.add_parser("verify-github"), writes=False)
    sp.add_argument("--record", action="store_true")
    sp.set_defaults(fn=cmd_verify_github)
    sp = sub.add_parser("ci-check")
    sp.add_argument("--repo", default=".")
    sp.add_argument("--base", required=True)
    sp.add_argument("--head", required=True)
    sp.add_argument("--push", action="store_true", help="base is the previous tip of a push; it must be an ancestor")
    sp.add_argument("--records-branch", action="store_true", help="a push to agent-ops/records/**")
    sp.set_defaults(fn=cmd_ci_check)
    return p


def main(argv: list[str] | None = None) -> int:
    try:
        args = parser().parse_args(argv)
    except SystemExit as exc:
        return EXIT_USAGE if exc.code else EXIT_OK
    try:
        return args.fn(args)
    except Usage as exc:
        print(f"agentops: {exc}", file=sys.stderr)
        return _out({"ok": False, "code": "usage", "detail": str(exc)}, EXIT_USAGE)
    except records.LogError as exc:
        return _out({"ok": False, "code": "invalid_log", "detail": str(exc)}, EXIT_INVALID)
    except Exception as exc:                                      # noqa: BLE001 - lost races and git failures
        from .branchstore import LostRace
        if isinstance(exc, LostRace):
            return _out({"ok": False, "code": "lost_race", "detail": str(exc)}, EXIT_STALE)
        raise
