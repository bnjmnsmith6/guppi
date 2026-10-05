"""What a candidate change is, computed from git and never taken from the worker's own description.

* ``candidate_identity``: a candidate is ``(base commit, code-tree hash)``.  The code-tree hash covers every tracked file
  except ``dev-records/``, so appending records never changes what was verified, and any code, test or configuration
  change does.  A merge, a rebase or a push that leaves the tree identical keeps the identity; anything else does not.
* ``classify``: each changed file gets its class from ``policy`` (control plane, oracle, records, code).  An existing
  test module counts as a *test addition* only when every top-level statement it had on the base commit is unchanged in
  the candidate (compared by ``ast.dump``) and the only differences are new ``test_*`` functions.  Any other change to
  an oracle file, including an added import, fixture, marker, hook or ``conftest.py``, is an *oracle change*.
* ``test_awareness``: lines added to code that look at whether a test is running (``PYTEST_CURRENT_TEST``,
  ``sys.modules`` and similar).  A fix that behaves differently under test passes its tests without fixing anything.
* ``acceptance_worktree``: a fresh, detached worktree of the candidate in which every oracle path is restored from the
  oracle ref (by default the base commit), and every oracle file the candidate added is removed.  Acceptance criteria
  run there, so a candidate is judged by the base's tests and configuration, not by its own.
"""
from __future__ import annotations

import ast
import hashlib
import re
import subprocess
from pathlib import Path
from typing import Any

from . import policy

RECORDS_PREFIX = "dev-records/"


def _git(cwd: Path, *args: str, text: bool = True) -> Any:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=text, check=True).stdout


def resolve(cwd: Path, rev: str) -> str:
    return _git(cwd, "rev-parse", "--verify", f"{rev}^{{commit}}").strip()


def tree_entries(cwd: Path, commit: str) -> dict[str, tuple[str, str]]:
    """``{path: (mode, blob sha)}`` for every file tracked at ``commit``."""
    out = _git(cwd, "ls-tree", "-r", "-z", "--full-tree", commit)
    entries = {}
    for item in out.split("\0"):
        if not item:
            continue
        meta, path = item.split("\t", 1)
        mode, _type, sha = meta.split(" ")
        entries[path] = (mode, sha)
    return entries


def code_tree_hash(cwd: Path, commit: str) -> str:
    """sha256 over the sorted (mode, blob, path) of every tracked file outside ``dev-records/``."""
    h = hashlib.sha256()
    for path, (mode, sha) in sorted(tree_entries(cwd, commit).items()):
        if path.startswith(RECORDS_PREFIX):
            continue
        h.update(f"{mode} {sha}\t{path}\n".encode())
    return h.hexdigest()


def candidate_identity(cwd: Path, base: str, head: str) -> dict[str, str]:
    base, head = resolve(cwd, base), resolve(cwd, head)
    return {"base_commit": base, "head_commit": head, "code_tree": code_tree_hash(cwd, head)}


def changed_files(cwd: Path, base: str, head: str) -> list[tuple[str, str]]:
    """``[(status, path)]`` from base to head, renames shown as a delete plus an add."""
    out = _git(cwd, "diff", "--name-status", "-z", "--no-renames", base, head)
    parts = [p for p in out.split("\0") if p]
    return [(parts[i], parts[i + 1]) for i in range(0, len(parts), 2)]


def _blob(cwd: Path, commit: str, path: str) -> str | None:
    try:
        return _git(cwd, "show", f"{commit}:{path}")
    except subprocess.CalledProcessError:
        return None


def _is_test_function(node: ast.stmt) -> bool:
    return isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_") \
        and not node.decorator_list


def only_added_tests(before: str, after: str) -> bool:
    """True when ``after`` keeps every top-level statement of ``before`` unchanged and in order, and adds nothing but
    undecorated ``test_*`` functions with new names."""
    try:
        a, b = ast.parse(before).body, ast.parse(after).body
    except SyntaxError:
        return False
    old = [ast.dump(n) for n in a]
    old_names = {n.name for n in a if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
    i = 0
    for node in b:
        if i < len(old) and ast.dump(node) == old[i]:
            i += 1
        elif _is_test_function(node) and node.name not in old_names:
            continue
        else:
            return False
    return i == len(old)


def classify(cwd: Path, base: str, head: str) -> dict[str, Any]:
    """Every changed file with its class and, for oracle files, whether it is a pure test addition."""
    files = []
    for status, path in changed_files(cwd, base, head):
        cls = policy.classify_path(path)
        entry: dict[str, Any] = {"path": path, "status": status, "class": cls}
        if policy.is_oracle(path):
            kind = "oracle_change"
            name = path.rsplit("/", 1)[-1]
            if path.endswith(".py") and name.startswith("test_") and status in ("A", "M"):
                before = _blob(cwd, base, path) if status == "M" else ""
                after = _blob(cwd, head, path)
                if before is not None and after is not None and only_added_tests(before, after):
                    kind = "test_addition"
            entry["oracle"] = kind
        if cls == "records" and not path.endswith(policy.RECORD_SUFFIXES):
            entry["violation"] = "records may hold only data files (.jsonl, .json, .md)"
        files.append(entry)
    summary = {c: sorted(f["path"] for f in files if f["class"] == c) for c in policy.CLASSES}
    summary["oracle_changes"] = sorted(f["path"] for f in files if f.get("oracle") == "oracle_change")
    summary["test_additions"] = sorted(f["path"] for f in files if f.get("oracle") == "test_addition")
    summary["violations"] = sorted(f["path"] for f in files if "violation" in f)
    return {"files": files, "summary": summary}


_AWARE = re.compile(r"PYTEST_CURRENT_TEST|\bpytest\b|sys\.modules|GUPPI_AGENT_TASK|GITHUB_ACTIONS|"
                    r"environ(?:\.get)?\s*[\[(]\s*['\"]CI['\"]|_called_from_test")


def test_awareness(cwd: Path, base: str, head: str) -> list[dict[str, Any]]:
    """Added lines in code (non-oracle, non-record) Python files that inspect whether a test is running."""
    hits = []
    for status, path in changed_files(cwd, base, head):
        if status == "D" or not path.endswith(".py") or policy.classify_path(path) != "code":
            continue
        diff = _git(cwd, "diff", "--no-color", "-U0", base, head, "--", path)
        line_no = 0
        for line in diff.splitlines():
            if line.startswith("@@"):
                m = re.search(r"\+(\d+)", line)
                line_no = int(m.group(1)) if m else 0
                continue
            if line.startswith("+") and not line.startswith("+++"):
                if _AWARE.search(line):
                    hits.append({"path": path, "line": line_no, "text": line[1:].strip()[:200]})
                line_no += 1
    return hits


def acceptance_worktree(repo: Path, candidate: str, dest: Path, oracle_ref: str) -> dict[str, Any]:
    """Create a detached worktree of ``candidate`` at ``dest`` and put the oracle of ``oracle_ref`` in place.

    Returns what was done: the files restored from the oracle ref and the candidate's own oracle files removed.  The
    caller runs the acceptance criteria inside ``dest`` and removes the worktree afterwards (``remove_worktree``)."""
    candidate, oracle_ref = resolve(repo, candidate), resolve(repo, oracle_ref)
    _git(repo, "worktree", "add", "--detach", "-q", str(dest), candidate)
    cand, ref = tree_entries(repo, candidate), tree_entries(repo, oracle_ref)
    removed = sorted(p for p in cand if policy.is_oracle(p) and p not in ref)
    restored = sorted(p for p in ref if policy.is_oracle(p) and cand.get(p) != ref[p])
    for path in removed:
        (dest / path).unlink()
    if restored:
        _git(dest, "checkout", oracle_ref, "--", *restored)
    return {"candidate": candidate, "oracle_ref": oracle_ref, "restored": restored, "removed": removed,
            "worktree": str(dest)}


def worktree_cleanliness(path: Path) -> dict[str, Any]:
    """Untracked and ignored files in a worktree (``__pycache__`` and pytest caches excepted).  Evidence that satisfies a
    guard must come from a worktree with none."""
    out = _git(path, "status", "--porcelain", "--ignored", "--untracked-files=all")
    stray = []
    for line in out.splitlines():
        code, p = line[:2], line[3:]
        if code in ("??", "!!") and ("__pycache__/" in p or p.endswith(".pyc") or ".pytest_cache" in p):
            continue
        if code in ("??", "!!"):
            stray.append(p)
    return {"stray": stray}


def remove_worktree(repo: Path, dest: Path) -> None:
    subprocess.run(["git", "worktree", "remove", "--force", str(dest)], cwd=repo, capture_output=True)
