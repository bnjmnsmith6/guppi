"""``agentops ci-check``: what CI checks on every pull request and every push, offline and without a token.

1. Committed task logs only grow: at every commit of the range (merges and a pull request's own commits included),
   each log is a byte extension of its version at each parent (an owner-approved expunge excepted); every log that
   exists at the merge base is an extension of it at the head; no log is deleted; every log replays without a refusal.
   (In the change that introduces this tooling, logs new to it are judged at its head only.  A push to a records
   branch never gets that exception, may change only task logs, and may hold no merge commit.)  For a push, the
   previous tip must be an ancestor of the new one.
2. Everything under ``dev-records/`` is rescanned for secrets and personal data: task logs event by event, envelope
   included, and every other data file as a whole.
3. ``dev-records/`` holds only regular, non-executable data files (no links, submodules or executables), and the tasks
   directory holds only ``<task id>.jsonl`` files.  A log recorded under an earlier version of the rules lives at
   ``archive/<version>/<task id>.jsonl``, and only when it is pinned by path and sha256 in ``policy.ARCHIVED_LOGS``
   (an owner-reviewed file): it is validated as a chain and scanned event by event, never replayed (the current rules
   would refuse it), and once on the merge base it never changes and is never deleted.
8. A real task's log that the change adds or extends is re-derived from git: the candidate's identity, classes, files
   and test-awareness hits (``verify.recompute_candidate``), each merge's tree check (``verify.recompute_merges``), and,
   once the task is accepted, the criteria re-run against the base and the candidate (``verify.replay_acceptance``).
   Synthetic logs cannot be: their commits live in a sandbox that does not exist in CI.  GitHub facts are not
   re-checked here (no token): see verify.py.
4. The change is classified (control plane, oracle, records, code); control-plane and oracle changes are reported.
5. Task ids named by commit trailers and the PR body agree; a code change never also carries records (except in the
   pull request that introduces this tooling, whose merge base has no validator).
6. Synthetic task logs never cite this repository's own history.
7. The diff of ``src/guppi/kernel`` against the merge base is reported, with no allow-list.

CI runs this with the validator materialized from the merge base, so a pull request cannot relax the checks that
judge it (it can still edit the workflow file itself: only the owner's review stops that).

Everything printed passes through ``ci_safe``: record text cannot start a workflow command or forge an annotation.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path
from typing import Any

from . import change, correlation, policy, records, schema

_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def ci_safe(text: Any, limit: int = 300) -> str:
    """Text that can be printed in a CI log: no control characters, no line break, never starting a workflow command,
    and percent-encoded the way GitHub expects inside an annotation."""
    s = _CONTROL.sub(" ", str(text))[:limit]
    s = s.replace("%", "%25").replace("::", ": :")
    return s.lstrip(":")


def _git(repo: Path, *args: str) -> str:
    return change._git(repo, *args)


def _is_log_path(path: str, tasks_dir: str) -> bool:
    """Whether ``path`` is where a task log lives: ``<tasks dir>/<task id>.jsonl``."""
    if not path.startswith(tasks_dir + "/"):
        return False
    name = path[len(tasks_dir) + 1:]
    return "/" not in name and name.endswith(".jsonl") and correlation.is_task_id(name[:-6])


_ARCHIVED = re.compile(r"v[0-9]{1,3}/(T-[0-9]{8}-[0-9a-f]{6})\.jsonl")


def _archived_tid(path: str, archive_dir: str) -> str | None:
    """The task id of an archived log at ``<archive dir>/<version>/<task id>.jsonl``, else None."""
    if not path.startswith(archive_dir + "/"):
        return None
    m = _ARCHIVED.fullmatch(path[len(archive_dir) + 1:])
    return m.group(1) if m and correlation.is_task_id(m.group(1)) else None


def _exists(repo: Path, rev_path: str) -> bool:
    try:
        change._git(repo, "cat-file", "-e", rev_path)
        return True
    except subprocess.CalledProcessError:
        return False


def _blob(repo: Path, rev: str, path: str) -> bytes | None:
    try:
        return change._git(repo, "cat-file", "blob", f"{rev}:{path}", text=False)
    except subprocess.CalledProcessError:
        return None


def _log_paths(repo: Path, rev: str, tasks_dir: str) -> list[str]:
    try:
        out = _git(repo, "ls-tree", "-r", "--name-only", rev, "--", tasks_dir)
    except subprocess.CalledProcessError:
        return []
    return [p for p in out.splitlines() if p]


def _approved_expunges(data: bytes, tid: str) -> set[str]:
    try:
        return {e["body"].get("event_id") for e in records.validate(records.split_lines(data, tid), tid)
                if e["kind"] == "owner.decision" and e["body"].get("decision") == "expunge"}
    except records.LogError:
        return set()


def _scan_log(path: str, data: bytes) -> list[tuple[str, str]]:
    """Secret and personal-data findings in a log, event by event; a line that is not an event is scanned as text."""
    found: list[tuple[str, str]] = []
    for line in data.decode("utf-8", errors="replace").splitlines():
        try:
            found += records.scan(schema.parse_line(line))
        except schema.SchemaError:
            found += _scan_file(path + ".line", line.encode())
    return found


def _scan_file(path: str, data: bytes) -> list[tuple[str, str]]:
    """Secret and personal-data findings in a committed data file (task logs are scanned event by event)."""
    from . import redact
    text = data.decode("utf-8", errors="replace")
    value: Any = text
    if path.endswith(".json"):
        try:
            value = json.loads(text)
        except ValueError:
            value = text
    return redact.find_secrets(value) + redact.find_pii(value)


def check(repo: Path, base: str, head: str, *, pr_body: str = "", push: bool = False,
          records_branch: bool = False, replay: bool = True) -> dict[str, Any]:
    """``base`` is the pull request's base or, for a push, the previous tip (``push``: it must be an ancestor of
    ``head``, or the push rewrote history).  ``records_branch``: a push to ``agent-ops/records/**``, which may change
    nothing but task logs, never holds a merge commit, and never gets the foundation exception."""
    from . import machine, verify
    problems: list[str] = []
    warnings: list[str] = []
    head = change.resolve(repo, head)
    if push and not _is_ancestor(repo, base, head):
        problems.append("the push rewrote history: the previous tip is not an ancestor of the new one")
    try:
        merge_base = _git(repo, "merge-base", base, head).strip()
    except subprocess.CalledProcessError:
        problems.append("the change shares no history with its base")
        return {"ok": False, "problems": problems, "warnings": warnings, "merge_base": None, "head": head,
                "commits": 0, "task_ids": [], "task_states": {}, "archived": [], "introduces_tooling": False,
                "kernel_diff": None,
                "rederived": [], "classes": {}}
    tasks_dir = records.EXPORT_DIR.as_posix()
    archive_dir = records.ARCHIVE_DIR.as_posix()

    # 3. the shape of dev-records/: regular data files, task logs exactly at tasks/<task id>.jsonl, nothing sensitive
    listing = _git(repo, "ls-tree", "-r", head, "--", "dev-records")
    task_logs, archived = [], []
    for line in listing.splitlines():
        meta, path = line.split("\t", 1)
        mode = meta.split(" ")[0]
        if mode != "100644":
            problems.append(f"{path}: mode {mode}: dev-records holds only regular, non-executable files")
        if not path.endswith((".jsonl", ".json", ".md")):
            problems.append(f"{path}: not a data file")
        if path.startswith(tasks_dir + "/"):
            name = path[len(tasks_dir) + 1:]
            if "/" in name or not name.endswith(".jsonl") or not correlation.is_task_id(name[:-6]):
                problems.append(f"{path}: the tasks directory holds only <task id>.jsonl files")
            else:
                task_logs.append(path)
        elif _archived_tid(path, archive_dir):
            archived.append(path)
        else:
            stem = Path(path).name.split(".")[0]
            if path.endswith(".jsonl") or correlation.is_task_id(stem):
                problems.append(f"{path}: task logs live only in {tasks_dir}/")
            found = _scan_file(path, _blob(repo, head, path) or b"")
            if found:
                problems.append(f"{path}: sensitive content ({', '.join(sorted({d for _, d in found}))})")

    # 1. append-only.  Every commit of the range, merges and the commits of a pull request's own branch included,
    # against each of its parents; and every log that exists at the merge base, directly against its version there.
    # The one exception: in the change that introduces this tooling (its merge base has no validator), logs that did
    # not exist at the merge base are judged at the head only, because they were produced by the tooling being
    # introduced.  A push to a records branch never gets it.
    introduces_tooling = not _exists(repo, f"{merge_base}:tools/agent_ops/machine.py")
    if records_branch and introduces_tooling:
        problems.append("a records branch must start from a main that has the agent-ops validator")
        introduces_tooling = False
    rows = _git(repo, "rev-list", "--reverse", "--parents", f"{merge_base}..{head}").splitlines()
    commits = [r.split()[0] for r in rows]
    for row in rows:
        c, *parents = row.split()
        if records_branch and len(parents) > 1:
            problems.append(f"{c[:12]}: a merge commit on a records branch (the recorder never writes one)")
        for parent in parents:
            for status, path in change.changed_files(repo, parent, c):
                if records_branch and not path.startswith(tasks_dir + "/"):
                    problems.append(f"{path}: a records branch changes only task logs")
                if not path.startswith("dev-records/"):
                    continue
                if _archived_tid(path, archive_dir):
                    # frozen once on the merge base; until then scanned at every commit that adds or changes it (a
                    # secret added and removed again inside the range is still in its history), and judged at the head
                    if _exists(repo, f"{merge_base}:{path}") and status != "A":
                        problems.append(f"{path}: an archived log changed or was deleted at {c[:12]}")
                    elif status != "D":
                        found = _scan_log(path, _blob(repo, c, path) or b"")
                        if found:
                            problems.append(f"{path}: sensitive content at {c[:12]} "
                                            f"({', '.join(sorted({d for _, d in found}))})")
                    continue
                if not _is_log_path(path, tasks_dir):
                    # any other file, the tasks directory included: scanned at the commit that adds or changes it
                    # (a secret added and deleted again inside the range is still in its history)
                    if status == "D":
                        continue
                    if path.startswith(tasks_dir + "/"):
                        problems.append(f"{path}: the tasks directory holds only <task id>.jsonl files (at {c[:12]})")
                    found = _scan_file(path, _blob(repo, c, path) or b"")
                    if found:
                        problems.append(f"{path}: sensitive content at {c[:12]} "
                                        f"({', '.join(sorted({d for _, d in found}))})")
                    continue
                if introduces_tooling and not _exists(repo, f"{merge_base}:{path}"):
                    continue
                if status == "D":
                    problems.append(f"{path}: deleted at {c[:12]}")
                    continue
                old, new = _blob(repo, parent, path) or b"", _blob(repo, c, path) or b""
                if not records.append_only_with_expunges(old, new, _approved_expunges(new, Path(path).stem)):
                    problems.append(f"{path}: rewritten, not extended, at {c[:12]}")
                    continue
                # the lines this commit appends, scanned where they were added (whether or not it also expunged an
                # earlier line); each commit's own lines only, so the cost stays linear in the log
                try:
                    added = records.split_lines(new, path)[len(records.split_lines(old, path)):]
                except records.LogError:
                    continue                                     # judged at the head (the log must validate there)
                for line in added:
                    try:
                        e = schema.parse_line(line)
                    except schema.SchemaError:
                        continue                                 # judged at the head
                    if records.scan(e):
                        problems.append(f"{path} seq {e.get('seq')}: sensitive content at {c[:12]}")
    for path in archived:                         # pinned in policy.py, validated as a chain and scanned, never replayed
        tid = _archived_tid(path, archive_dir)
        data = _blob(repo, head, path) or b""
        if policy.ARCHIVED_LOGS.get(path) != hashlib.sha256(data).hexdigest():
            problems.append(f"{path}: not an archived log pinned in policy.py (archives are closed in v1: a log the "
                            "current rules would refuse cannot be placed here)")
            continue
        try:
            events = records.validate(records.split_lines(data, tid), tid)
        except records.LogError as exc:
            problems.append(f"{path}: {exc}")
            continue
        for e in events:
            found = records.scan(e)
            if found:
                problems.append(f"{path} seq {e['seq']}: sensitive content ({', '.join(sorted({d for _, d in found}))})")
    for path in _log_paths(repo, merge_base, tasks_dir):
        old, new = _blob(repo, merge_base, path) or b"", _blob(repo, head, path)
        if new is None:
            problems.append(f"{path}: a committed task log was deleted")
        elif not records.append_only_with_expunges(old, new, _approved_expunges(new, Path(path).stem)):
            problems.append(f"{path}: rewritten, not extended, since {merge_base[:12]}")

    # 1-2, 6. every committed log at head: valid, replays, holds nothing sensitive, synthetic stays synthetic;
    # a real task's log that this change adds or extends is re-derived from git (verify.py)
    guppi_root = _git(repo, "rev-list", "--max-parents=0", head).split()
    changed = {p for _, p in change.changed_files(repo, merge_base, head)}
    states = {}
    rederived = []
    for path in task_logs:
        tid = Path(path).stem
        data = _blob(repo, head, path) or b""
        try:
            events = records.validate(records.split_lines(data, tid), tid)
            task = machine.replay(tid, events)
            states[tid] = task.state
        except (records.LogError, records.Refused) as exc:
            problems.append(f"{path}: {exc}")
            continue
        for e in events:
            found = records.scan(e)
            if found:
                problems.append(f"{path} seq {e['seq']}: sensitive content ({', '.join(sorted({d for _, d in found}))})")
        rep = events[0]["body"] if events else {}
        root = rep.get("repository_root")
        if task.synthetic and (root in guppi_root or (task.base_commit and _exists(repo, task.base_commit)
                                                       and _is_ancestor(repo, task.base_commit, head))):
            problems.append(f"{path}: a synthetic task cites this repository's own history")
        if not task.synthetic and root and root not in guppi_root:
            problems.append(f"{path}: a real task from another repository")
        if not task.synthetic and path in changed and replay:
            rederived.append(tid)
            try:
                found = verify.recompute_candidate(repo, task) + verify.recompute_merges(repo, task)
                found += verify.replay_every_acceptance(repo, events, tid)
            except (records.LogError, records.Refused) as exc:
                found = [f"could not be re-derived: {exc}"]
            problems += [f"{path}: {p}" for p in found]

    # 4. classification
    cls = change.classify(repo, merge_base, head)["summary"]
    for label, paths in (("control-plane change", cls["control_plane"]), ("oracle change", cls["oracle_changes"]),
                         ("persistent-state change", cls["persistent_state"])):
        if paths:
            shown = ", ".join(paths[:8]) + (f" and {len(paths) - 8} more" if len(paths) > 8 else "")
            warnings.append(f"{label} ({len(paths)} file(s), only the owner's review stops these): {shown}")
    code_changes = cls["code"] + cls["control_plane"] + cls["oracle"]
    if cls["records"] and code_changes and not introduces_tooling:
        problems.append("a pull request carries both records and code: records go through the records branch")

    # 5. correlation: the trailers of every commit of the range (a pull request's own commits included) and the body
    named: set[str] = set()
    for c in commits:
        named.update(correlation.from_text(_git(repo, "log", "-1", "--format=%B", c)))
    named.update(correlation.from_text(pr_body))
    if len(named) > 1:
        problems.append(f"the commits and PR body name {len(named)} different tasks")

    # 7. kernel diff
    kernel = _git(repo, "diff", "--stat", merge_base, head, "--", "src/guppi/kernel").strip()
    return {"ok": not problems, "problems": problems, "warnings": warnings, "merge_base": merge_base, "head": head,
            "commits": len(commits), "task_ids": sorted(named), "task_states": states,
            "archived": sorted(_archived_tid(p, archive_dir) for p in archived),
            "introduces_tooling": introduces_tooling, "kernel_diff": kernel or None, "rederived": rederived,
            "classes": {k: len(v) for k, v in cls.items()}}


def _is_ancestor(repo: Path, a: str, b: str) -> bool:
    try:
        change._git(repo, "merge-base", "--is-ancestor", a, b)
        return True
    except subprocess.CalledProcessError:
        return False


def render(report: dict[str, Any]) -> str:
    """Workflow annotations and a short summary.  Only validated tokens (ids, hashes, counts) are printed raw."""
    lines = []
    for p in report["problems"]:
        lines.append(f"::error title=agent-ops::{ci_safe(p)}")
    for w in report["warnings"]:
        lines.append(f"::warning title=agent-ops::{ci_safe(w)}")
    ids = [t for t in report["task_ids"] if correlation.is_task_id(t)]
    lines.append(f"agent-ops ci-check: {'ok' if report['ok'] else 'FAILED'}; {report['commits']} commit(s) from "
                 f"{(report['merge_base'] or 'none')[:12]}; task ids: {', '.join(ids) or 'none'}; "
                 f"kernel diff: {'none' if not report['kernel_diff'] else 'CHANGED'}"
                 + ("; this PR introduces the validator, so its own copy was used" if report["introduces_tooling"]
                    else ""))
    return "\n".join(lines)
