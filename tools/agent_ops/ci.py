"""``agentops ci-check``: what CI checks on every pull request and every push, offline and without a token.

1. Committed task logs only grow: at every commit of the range, each log is a byte extension of its version at the
   commit before (an owner-approved expunge excepted), no log is deleted, and every log replays without a refusal.
   (In the change that introduces this tooling, logs new to it are judged at its head only.)
2. Committed records are rescanned for secrets and personal data.
3. ``dev-records/`` holds only regular, non-executable data files (no links, submodules or executables).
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

import re
import subprocess
from pathlib import Path
from typing import Any

from . import change, correlation, records

_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def ci_safe(text: Any, limit: int = 300) -> str:
    """Text that can be printed in a CI log: no control characters, no line break, never starting a workflow command,
    and percent-encoded the way GitHub expects inside an annotation."""
    s = _CONTROL.sub(" ", str(text))[:limit]
    s = s.replace("%", "%25").replace("::", ": :")
    return s.lstrip(":")


def _git(repo: Path, *args: str) -> str:
    return change._git(repo, *args)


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


def check(repo: Path, base: str, head: str, *, pr_body: str = "") -> dict[str, Any]:
    problems: list[str] = []
    warnings: list[str] = []
    head = change.resolve(repo, head)
    merge_base = _git(repo, "merge-base", base, head).strip()
    tasks_dir = records.EXPORT_DIR.as_posix()

    # 3. the shape of dev-records/
    listing = _git(repo, "ls-tree", "-r", head, "--", "dev-records")
    for line in listing.splitlines():
        meta, path = line.split("\t", 1)
        mode = meta.split(" ")[0]
        if mode != "100644":
            problems.append(f"{path}: mode {mode}: dev-records holds only regular, non-executable files")
        if not path.endswith(("jsonl", ".json", ".md")) or path.endswith(".gitattributes"):
            problems.append(f"{path}: not a data file")
        if path.startswith(tasks_dir + "/") and not correlation.is_task_id(Path(path).stem):
            problems.append(f"{path}: a task log is named after its task id")

    # 1. append-only, commit by commit.  The one exception: in the change that introduces this tooling (its merge base
    # has no validator), logs that did not exist at the merge base are judged at the head only, because they were
    # produced by the tooling being introduced and regenerated as it changed.  Every log that exists at the merge base,
    # and every push to a records branch, keeps the commit-by-commit rule.
    introduces_tooling = not _exists(repo, f"{merge_base}:tools/agent_ops/machine.py")
    commits = _git(repo, "rev-list", "--reverse", "--first-parent", f"{merge_base}..{head}").split()
    for c in commits:
        parent = _git(repo, "rev-parse", f"{c}^1").strip()
        for status, path in change.changed_files(repo, parent, c):
            if not (path.startswith(tasks_dir + "/") and path.endswith(".jsonl")):
                continue
            if introduces_tooling and not _exists(repo, f"{merge_base}:{path}"):
                continue
            if status == "D":
                problems.append(f"{path}: deleted at {c[:12]}")
                continue
            old, new = _blob(repo, parent, path) or b"", _blob(repo, c, path) or b""
            approved = set()
            try:
                for e in records.validate(records.split_lines(new, Path(path).stem), Path(path).stem):
                    if e["kind"] == "owner.decision" and e["body"].get("decision") == "expunge":
                        approved.add(e["body"].get("event_id"))
            except records.LogError:
                pass
            if not records.append_only_with_expunges(old, new, approved):
                problems.append(f"{path}: rewritten, not extended, at {c[:12]}")

    # 1-2, 6. every committed log at head: valid, replays, holds nothing sensitive, synthetic stays synthetic
    from . import machine
    guppi_root = _git(repo, "rev-list", "--max-parents=0", head).split()
    task_logs = [p.split("\t", 1)[1] for p in listing.splitlines() if p.split("\t", 1)[1].startswith(tasks_dir + "/")]
    states = {}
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
        if task.synthetic and (root in guppi_root or (task.base_commit and _exists(repo, task.base_commit))):
            problems.append(f"{path}: a synthetic task cites this repository's own history")
        if not task.synthetic and root and root not in guppi_root:
            problems.append(f"{path}: a real task from another repository")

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

    # 5. correlation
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
            "introduces_tooling": introduces_tooling, "kernel_diff": kernel or None,
            "classes": {k: len(v) for k, v in cls.items()}}


def render(report: dict[str, Any]) -> str:
    """Workflow annotations and a short summary.  Only validated tokens (ids, hashes, counts) are printed raw."""
    lines = []
    for p in report["problems"]:
        lines.append(f"::error title=agent-ops::{ci_safe(p)}")
    for w in report["warnings"]:
        lines.append(f"::warning title=agent-ops::{ci_safe(w)}")
    ids = [t for t in report["task_ids"] if correlation.is_task_id(t)]
    lines.append(f"agent-ops ci-check: {'ok' if report['ok'] else 'FAILED'}; {report['commits']} commit(s) from "
                 f"{report['merge_base'][:12]}; task ids: {', '.join(ids) or 'none'}; "
                 f"kernel diff: {'none' if not report['kernel_diff'] else 'CHANGED'}"
                 + ("; this PR introduces the validator, so its own copy was used" if report["introduces_tooling"]
                    else ""))
    return "\n".join(lines)
