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
* ``controller_clone``: a fresh bare repository the controller makes, into which the commits are fetched by id (git's
  pack transfer recomputes every object id).  Acceptance exports, candidate identities and merge tree checks are
  computed there, never in the worker's own clone, whose configuration, attributes, index, object store or caches the
  worker controls.
* ``materialize``: the candidate's tree written from git objects into a fresh directory with no ``.git``, with every
  oracle path taken from the oracle ref (by default the base commit) and every oracle file the candidate added left
  out.  Acceptance criteria run there, so a candidate is judged by the base's tests and configuration, not by its own,
  and its code finds no repository whose hooks, configuration or record store it could reach.  (A git worktree would
  share the clone's ``.git``: candidate code could plant a hook that the next trusted git command runs.)
"""
from __future__ import annotations

import ast
import hashlib
import os
import re
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from . import policy

RECORDS_PREFIX = "dev-records/"


# Trusted-side git runs no hooks, no fsmonitor, no external diff or textconv drivers, follows no replace refs, and reads
# no system, global or environment configuration.  A repository's own configuration still applies to git run in it, so
# every fact that counts is computed in a ``controller_clone`` (whose configuration is git's default) and an export is
# built from blobs (no filter runs); the worker's own checkout is read only for diagnostics.
SAFE_GIT = ("-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", "-c", "diff.external=",
            "-c", "core.pager=cat", "-c", "protocol.ext.allow=never")
SAFE_ENV = {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_TERMINAL_PROMPT": "0",
            "GIT_NO_REPLACE_OBJECTS": "1"}


def _env() -> dict[str, str]:
    """The caller's environment without any ``GIT_*`` variable (``GIT_DIR``, ``GIT_CONFIG_PARAMETERS``,
    ``GIT_ALTERNATE_OBJECT_DIRECTORIES`` and the rest would redirect or reconfigure git), plus ``SAFE_ENV``."""
    return {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")}, **SAFE_ENV}


def _git(cwd: Path, *args: str, text: bool = True, stdin: bytes | None = None) -> Any:
    env = _env()
    return subprocess.run(["git", *SAFE_GIT, *args], cwd=cwd, capture_output=True, text=text, check=True, env=env,
                          input=stdin).stdout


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


def change_id(cwd: Path, base: str, head: str) -> str:
    """The identity of the change from ``base`` to ``head``: sha256 of the canonical sorted list of
    (path, old mode, new mode, old blob, new blob) from ``git diff-tree`` plumbing, excluding dev-records/.  It depends
    only on object ids, never on how git renders a diff (algorithm, renames, prefixes, drivers)."""
    out = _git(cwd, "diff-tree", "-r", "-z", "--no-renames", "--no-ext-diff", "--no-textconv", base, head)
    parts = out.split("\0")
    rows = []
    i = 0
    while i < len(parts) - 1:
        meta = parts[i]
        if not meta.startswith(":"):
            i += 1
            continue
        old_mode, new_mode, old_blob, new_blob, _status = meta[1:].split(" ")
        path = parts[i + 1]
        if not path.startswith(RECORDS_PREFIX):
            rows.append([path, old_mode, new_mode, old_blob, new_blob])
        i += 2
    import json
    return hashlib.sha256(json.dumps(sorted(rows), separators=(",", ":")).encode()).hexdigest()


def candidate_identity(cwd: Path, base: str, head: str) -> dict[str, str]:
    """A candidate: its base, its head, the code tree of the head (dev-records/ excluded) and the change id."""
    base, head = resolve(cwd, base), resolve(cwd, head)
    return {"base_commit": base, "head_commit": head, "code_tree": code_tree_hash(cwd, head),
            "change_id": change_id(cwd, base, head)}


def changed_files(cwd: Path, base: str, head: str) -> list[tuple[str, str]]:
    """``[(status, path)]`` from base to head, renames shown as a delete plus an add."""
    out = _git(cwd, "diff", "--name-status", "-z", "--no-renames", "--no-ext-diff", "--no-textconv", base, head)
    parts = [p for p in out.split("\0") if p]
    return [(parts[i], parts[i + 1]) for i in range(0, len(parts), 2)]


def _blob(cwd: Path, commit: str, path: str) -> str | None:
    try:
        return _git(cwd, "cat-file", "blob", f"{commit}:{path}")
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
            if path.endswith(".py") and name.startswith("test_") and status == "A":
                kind = "test_addition"                       # a new test module: it adds tests, changes none
            elif path.endswith(".py") and name.startswith("test_") and status == "M":
                before, after = _blob(cwd, base, path), _blob(cwd, head, path)
                if before is not None and after is not None and only_added_tests(before, after):
                    kind = "test_addition"
            entry["oracle"] = kind
        if cls == "records" and not path.endswith(policy.RECORD_SUFFIXES):
            entry["violation"] = "records may hold only data files (.jsonl, .json, .md)"
        files.append(entry)
    summary = {c: sorted(f["path"] for f in files if f["class"] == c) for c in policy.CLASSES}
    summary["persistent_state"] = sorted(f["path"] for f in files if policy.affects_persistent_state(f["path"]))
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
        diff = _git(cwd, "diff", "--no-color", "--no-ext-diff", "--no-textconv", "-U0", base, head, "--", path)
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


class MaterializeError(RuntimeError):
    """A tree that cannot be materialized safely (a symbolic link, a submodule, an unsafe path)."""


def _safe_relpath(path: str) -> bool:
    parts = path.split("/")
    return not path.startswith("/") and all(p not in ("", ".", "..", ".git") for p in parts)


def materialize(repo: Path, candidate: str, dest: Path, oracle_ref: str) -> dict[str, Any]:
    """Write ``candidate``'s tree into the empty directory ``dest`` from git objects, with no ``.git`` and no git
    filters, then put the oracle of ``oracle_ref`` in place: every oracle file is taken from ``oracle_ref`` and every
    oracle file the candidate added is left out.  Code run in ``dest`` finds no repository, no hooks and no store.

    Returns the candidate, the oracle ref, the files restored and removed, and the materialized tree's file count."""
    candidate, oracle_ref = resolve(repo, candidate), resolve(repo, oracle_ref)
    cand, ref = tree_entries(repo, candidate), tree_entries(repo, oracle_ref)
    removed = sorted(p for p in cand if policy.is_oracle(p) and p not in ref)
    restored = sorted(p for p in ref if policy.is_oracle(p) and cand.get(p) != ref[p])
    files = {p: e for p, e in cand.items() if p not in removed}
    files.update({p: ref[p] for p in ref if policy.is_oracle(p)})
    for path, (mode, _sha) in files.items():
        if not _safe_relpath(path):
            raise MaterializeError(f"unsafe path in tree: {path!r}")
        if mode not in ("100644", "100755"):
            raise MaterializeError(f"{path}: mode {mode} (symbolic links and submodules are not materialized)")
    order = sorted(files)
    batch = "".join(f"{files[p][1]}\n" for p in order).encode()
    out = _git(repo, "cat-file", "--batch", text=False, stdin=batch)
    pos = 0
    dest.mkdir(mode=0o700, exist_ok=False)
    for path in order:
        nl = out.index(b"\n", pos)
        _sha, _type, size = out[pos:nl].split(b" ")
        start, end = nl + 1, nl + 1 + int(size)
        target = dest / path
        target.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                     0o755 if files[path][0] == "100755" else 0o644)
        with os.fdopen(fd, "wb") as f:
            f.write(out[start:end])
        pos = end + 1
    return {"candidate": candidate, "oracle_ref": oracle_ref, "restored": restored, "removed": removed,
            "files": len(order)}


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




def on_main(repo: Path, commit: str) -> bool:
    """Whether ``commit`` is already on the repository's main branch (``main``, or ``master`` where there is no main):
    a candidate must be a change proposed on a branch, never one already committed to main."""
    for name in ("main", "master"):
        r = subprocess.run(["git", *SAFE_GIT, "rev-parse", "--verify", "-q", f"refs/heads/{name}"], cwd=repo,
                           capture_output=True, text=True, env=_env())
        if r.returncode == 0:
            return subprocess.run(["git", *SAFE_GIT, "merge-base", "--is-ancestor", commit, r.stdout.strip()], cwd=repo,
                                  capture_output=True, env=_env()).returncode == 0
    return False


EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"


@contextmanager
def controller_clone(repo: Path, *commits: str):
    """A fresh bare repository the controller makes and owns, holding ``commits`` (commit ids) and their history,
    fetched from ``repo``.  It has an empty template (no hooks, no ``info/attributes`` or ``info/exclude``), git's
    default configuration (no system, global or environment configuration, and nothing from ``repo``'s own: no merge
    drivers, filters, fsmonitor or sparse checkout), no index and nothing checked out.  The objects arrive through git's
    pack transfer, which recomputes every object id from its content, so an object in ``repo`` whose content does not
    match its id is never used.  What the clone says about the commits depends only on their objects."""
    with tempfile.TemporaryDirectory(prefix="agentops-clone-") as tmp:
        template, dest = Path(tmp) / "template", Path(tmp) / "clone.git"
        template.mkdir()
        _git(Path(tmp), "init", "--quiet", "--bare", f"--template={template}", str(dest))
        _git(dest, "fetch", "--quiet", "--no-tags", "--no-write-fetch-head", Path(repo).resolve().as_uri(),
             *[c for c in commits if _HEX40.fullmatch(c)] or ["--invalid-commit-id"])
        yield dest


_HEX40 = re.compile(r"[0-9a-f]{40}")


def merge_matches(repo: Path, merge_commit: str, approved_head: str) -> dict[str, Any]:
    """Whether ``merge_commit`` brought in exactly the approved change: its code tree must equal a clean merge of
    ``approved_head`` onto the merge's first parent (``git merge-tree --write-tree``), and must differ from that first
    parent (a no-op merge, such as re-merging a reverted change, brings in nothing).  Works for merge commits, squash
    merges and rebases alike, since it compares trees, not diffs.  Computed in a ``controller_clone``, with attributes
    from the empty tree, so no worker-local merge driver, attribute or configuration can change the result."""
    merge_commit, approved_head = resolve(repo, merge_commit), resolve(repo, approved_head)
    with controller_clone(repo, merge_commit, approved_head) as clone:
        return _merge_matches(clone, merge_commit, approved_head)


def _merge_matches(repo: Path, merge_commit: str, approved_head: str) -> dict[str, Any]:
    merge_commit, approved_head = resolve(repo, merge_commit), resolve(repo, approved_head)
    parent = resolve(repo, f"{merge_commit}^1")
    try:
        tree = _git(repo, f"--attr-source={EMPTY_TREE}", "merge-tree", "--write-tree", "--no-messages", parent,
                    approved_head).split()[0]
    except subprocess.CalledProcessError:
        return {"matches": False, "problem": "the approved head does not merge cleanly onto the first parent"}
    expected = _tree_hash_of_tree(repo, tree)
    actual = code_tree_hash(repo, merge_commit)
    if actual == code_tree_hash(repo, parent):
        return {"matches": False, "problem": "the merge changes nothing (a no-op merge)"}
    if actual != expected:
        return {"matches": False, "problem": "the merged tree differs from a clean merge of the approved head"}
    return {"matches": True, "problem": None}


def _tree_hash_of_tree(repo: Path, tree: str) -> str:
    """code_tree_hash for a bare tree object (as merge-tree writes it)."""
    out = _git(repo, "ls-tree", "-r", "-z", "--full-tree", tree)
    h = hashlib.sha256()
    entries = []
    for item in out.split("\0"):
        if item:
            meta, path = item.split("\t", 1)
            mode, _type, sha = meta.split(" ")
            entries.append((path, mode, sha))
    for path, mode, sha in sorted(entries):
        if not path.startswith(RECORDS_PREFIX):
            h.update(f"{mode} {sha}\t{path}\n".encode())
    return h.hexdigest()
