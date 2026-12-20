#!/usr/bin/env python3
"""Operator-based AST mutator for R0-PR3 (adapter, erase, currency, payload, exception_check).

Operators: comparison/boolean/not swaps, int+1, if-false, raise-to-pass, return-bool
flip, statement deletion, and open-flag zeroing.  Every function in the five modules
is in scope, plus module-level constants.

Usage (from the repo root, preferably under unshare -rn for the parent; each job
also uses unshare -rn):

    python tools/r0_pr3_mutation.py [REPO]

Writes mutation-results.txt in the current directory.  Does not open WITHHELD
and does not touch the live gate file.

Re-check 5 (harness race fixed).  Every worker runs pytest with its own
``--basetemp`` inside its own repo copy and deletes it after each job; the
worker copies are deleted at the end.  A mutant counts as KILLED only when
pytest exits 1 with at least one FAILED test that is not a global check.
Everything else that is not a clean pass is GLOBAL/INVALID and is reported
separately (and counted as a survivor in the honest score):

* exit 2 or any other non-0/1 exit (import-time or collection errors),
* exit 1 with only ERRORs (setup errors) and no FAILED test,
* exit 1 where every FAILED test failed on FileNotFoundError under a pytest
  tmp folder (the old shared-basetemp race),
* exit 1 where the only FAILED tests are GLOBAL_TESTS (a test that fails on
  any edit of the file, e.g. the exception_check AST-equality pin).

Timeouts are reported separately and are not kills in the honest score.
Set R0_MUT_ONLY=<file> to restrict to one target file, R0_MUT_LABELS=<path>
to run only the labels listed in that file (one per line), and
R0_MUT_WORKERS=<n> to change the pool size (1 = one at a time).  R0_MUT_ONLY=receiver.py or __main__.py
(opt-in, follow-up after #31/#35) mutates that file with its own test list; R0_MUT_LIST=1 prints every
`file|index|label` and runs nothing.
"""
from __future__ import annotations

import ast
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

REPO = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
TARGETS = [
    REPO / "src/guppi/r0/adapter.py",
    REPO / "src/guppi/r0/erase.py",
    REPO / "src/guppi/r0/currency.py",
    REPO / "src/guppi/r0/payload.py",
    REPO / "src/guppi/r0/exception_check.py",
]
PYTEST = [sys.executable, "-m", "pytest", "-q", "--tb=no", "-rfE", "-p", "no:cacheprovider",
          "tests/device_intelligence/r0/test_r0_adapter.py",
          "tests/device_intelligence/r0/test_r0_adapter_fix.py",
          "tests/device_intelligence/r0/test_r0_currency_unit.py",
          "tests/device_intelligence/r0/test_r0_payload.py",
          "tests/device_intelligence/r0/test_r0_exception_check.py",
          "tests/device_intelligence/r0/test_r0_enrollment_scan.py",
          "tests/device_intelligence/r0/test_r0_withheld_regressions.py",
          "tests/device_intelligence/r0/test_r0_pr3_mut_kill.py",
          "tests/device_intelligence/r0/test_r0_adapter_recheck2.py",
          "tests/device_intelligence/r0/test_r0_erase_trial.py",
          "tests/device_intelligence/r0/test_r0_adapter_recheck3.py",
          "tests/device_intelligence/r0/test_r0_adapter_recheck3_nb.py",
          "tests/device_intelligence/r0/test_r0_adapter_recheck4.py",
          "tests/device_intelligence/r0/test_r0_adapter_recheck5.py",
          "tests/device_intelligence/r0/test_r0_adapter_recheck5_mut.py",
          "tests/device_intelligence/r0/test_r0_adapter_recheck6.py",          # added in the #31/#35 follow-up: adapter test
          "tests/device_intelligence/r0/test_r0_c28_named_limitation.py",      # files written after this list (re-check 6,
          "tests/device_intelligence/r0/test_r0_hidden3_fixes.py",             # C28, hidden set 3 fixes) and the follow-up's
          "tests/device_intelligence/r0/test_r0_followup.py",                  # own tests
          "tests/device_intelligence/test_m1_blockers.py",
          "tests/device_intelligence/r0/test_r0_outage_seam.py"]   # receiver->adapter outage seam
# Opt-in targets (follow-up after #31/#35), never in a default run: R0_MUT_ONLY=receiver.py or R0_MUT_ONLY=__main__.py mutates
# that file instead and runs its own test list (the adapter list above is not used for them).
_R0 = "tests/device_intelligence/r0/"
EXTRA_TARGETS = {
    "receiver.py": [_R0 + name for name in (
        "test_r0_followup.py", "test_r0_receiver_symlink_trial.py", "test_r0_receiver_symlink_root_parent.py",
        "test_r0_receiver_disk_and_lock.py", "test_r0_receiver_start.py", "test_r0_receiver_hidden3.py", "test_r0_hidden3_fixes.py",
        "test_r0_receiver_fix3.py", "test_r0_receiver_fix4.py", "test_r0_receiver_bedrock_fix.py", "test_r0_receiver_recheck.py",
        "test_r0_receiver_guards.py", "test_r0_receiver_mut_kill.py", "test_r0_receiver_mut_kill2.py", "test_r0_receiver_mut_kill3.py",
        "test_r0_adapter_fix.py", "test_r0_pr3_mut_kill.py", "test_r0_adapter_recheck2.py")],
    "__main__.py": [_R0 + "test_r0_followup.py", _R0 + "test_r0_erase_trial.py", _R0 + "test_r0_kill.py"],
}
if os.environ.get("R0_MUT_ONLY") in EXTRA_TARGETS:
    TARGETS.append(REPO / "src/guppi/r0" / os.environ["R0_MUT_ONLY"])
    PYTEST = PYTEST[:PYTEST.index("no:cacheprovider") + 1] + EXTRA_TARGETS[os.environ["R0_MUT_ONLY"]]
TIMEOUT = 90
OPEN_FLAGS = {"O_NONBLOCK", "O_NOFOLLOW", "O_EXCL", "O_CREAT", "O_APPEND", "O_RDONLY", "O_WRONLY", "O_RDWR"}
N_WORKERS = int(os.environ.get("R0_MUT_WORKERS", "6"))
# Tests whose failure alone never counts as a kill: they fail on ANY edit to the file
# (source/AST equality), not on behaviour (Bedrock re-check 5).
GLOBAL_TESTS = {
    "tests/device_intelligence/r0/test_r0_exception_check.py::test_src_validator_is_ast_equal_to_the_tools_copy_at_a92754d",
}
_TMP_RACE = re.compile(r"FileNotFoundError.*(pytest-of-|\.pytest-tmp|pytest-\d+)")


def all_focus(src: str) -> set[str]:
    tree = ast.parse(src)
    names = {"<module>"}
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            names.add(node.name)
    return names


class Mutator(ast.NodeTransformer):
    def __init__(self, index: int, *, statements: bool = True, flags: bool = True, module_consts: bool = False):
        self.index = index
        self.seen = 0
        self.applied = None
        self.statements = statements
        self.flags = flags
        self.module_consts = module_consts

    def _hit(self) -> bool:
        self.seen += 1
        return self.seen == self.index

    def visit_Compare(self, node):
        self.generic_visit(node)
        if not node.ops:
            return node
        swaps = {
            ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.Is: ast.IsNot, ast.IsNot: ast.Is,
            ast.Lt: ast.LtE, ast.LtE: ast.Lt, ast.Gt: ast.GtE, ast.GtE: ast.Gt,
            ast.In: ast.NotIn, ast.NotIn: ast.In,
        }
        typ = type(node.ops[0])
        if typ in swaps and self._hit():
            node.ops[0] = swaps[typ]()
            self.applied = ("cmp", node.lineno, typ.__name__)
        return node

    def visit_BoolOp(self, node):
        self.generic_visit(node)
        if self._hit():
            node.op = ast.Or() if isinstance(node.op, ast.And) else ast.And()
            self.applied = ("bool", node.lineno, type(node.op).__name__)
        return node

    def visit_UnaryOp(self, node):
        self.generic_visit(node)
        if isinstance(node.op, ast.Not) and self._hit():
            self.applied = ("not", node.lineno, "drop")
            return node.operand
        return node

    def visit_Constant(self, node):
        if isinstance(node.value, int) and not isinstance(node.value, bool) and self._hit():
            node.value = node.value + 1
            self.applied = ("int+1", node.lineno, str(node.value - 1))
            return node
        if self.module_consts and isinstance(node.value, bool) and self._hit():
            node.value = not node.value
            self.applied = ("mod-bool", node.lineno, str(not node.value))
            return node
        if self.module_consts and isinstance(node.value, str) and node.value and self._hit():
            original = node.value
            node.value = node.value + "X"
            self.applied = ("mod-str", node.lineno, original[:40])
            return node
        return node

    def visit_If(self, node):
        self.generic_visit(node)
        if self._hit():
            node.test = ast.Constant(value=False)
            self.applied = ("if-false", node.lineno, "")
        return node

    def visit_Raise(self, node):
        self.generic_visit(node)
        if self._hit():
            self.applied = ("raise", node.lineno, "pass")
            return ast.Pass()
        return node

    def visit_Return(self, node):
        self.generic_visit(node)
        if self._hit() and node.value is not None:
            if isinstance(node.value, ast.Constant) and isinstance(node.value.value, bool):
                node.value = ast.Constant(value=not node.value.value)
                self.applied = ("ret-bool", node.lineno, "")
        return node

    def visit_Attribute(self, node):
        self.generic_visit(node)
        if self.flags and node.attr in OPEN_FLAGS and self._hit():
            self.applied = ("flag", node.lineno, node.attr)
            return ast.Constant(value=0)
        return node

    def _maybe_delete(self, node):
        if not self.statements:
            return node
        if isinstance(node, ast.Pass):
            return node
        if isinstance(node, ast.Expr) and isinstance(getattr(node, "value", None), ast.Constant) and isinstance(node.value.value, str):
            return node
        if self._hit():
            self.applied = ("del-stmt", getattr(node, "lineno", 0), type(node).__name__)
            return ast.Pass()
        return node

    def visit_Assign(self, node):
        self.generic_visit(node)
        return self._maybe_delete(node)

    def visit_AnnAssign(self, node):
        self.generic_visit(node)
        return self._maybe_delete(node)

    def visit_AugAssign(self, node):
        self.generic_visit(node)
        return self._maybe_delete(node)

    def visit_Expr(self, node):
        self.generic_visit(node)
        return self._maybe_delete(node)


def functions_of(tree, names):
    seen = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name in names:
            key = (node.name, node.lineno)
            if key not in seen:
                seen.add(key)
                yield node


def apply_one(src: str, names: set[str], index: int) -> tuple[str | None, str | None]:
    tree = ast.parse(src)
    mut = Mutator(index)
    if "<module>" in names:
        mut.module_consts = True
        for pos, item in enumerate(tree.body):
            if isinstance(item, (ast.Assign, ast.AnnAssign, ast.AugAssign, ast.Expr)):
                new = mut.visit(item)
                if mut.applied:
                    # Re-check 3 fix: a replaced top-level statement (e.g. del-stmt -> Pass) used to be
                    # thrown away here, so 43 "survivors" were the unchanged original.
                    tree.body[pos] = new if new is not None else ast.Pass()
                    ast.fix_missing_locations(tree)
                    return ast.unparse(tree), f"<module>:{mut.applied[0]}:{mut.applied[1]}:{mut.applied[2]}"
        mut.module_consts = False
    for fn in functions_of(tree, names - {"<module>"}):
        mut.visit(fn)
        if mut.applied:
            ast.fix_missing_locations(tree)
            return ast.unparse(tree), f"{fn.name}:{mut.applied[0]}:{mut.applied[1]}:{mut.applied[2]}"
    return None, None


def count_candidates(src: str, names: set[str]) -> int:
    tree = ast.parse(src)
    mut = Mutator(10**9)
    if "<module>" in names:
        mut.module_consts = True
        for item in tree.body:
            if isinstance(item, (ast.Assign, ast.AnnAssign, ast.AugAssign, ast.Expr)):
                mut.visit(item)
        mut.module_consts = False
    for fn in functions_of(tree, names - {"<module>"}):
        mut.visit(fn)
    return mut.seen


_WORKER = {}


def classify(returncode: int, output: str) -> tuple[str, str, list[str]]:
    """(status, reason, killing tests).  status is killed, survived or global."""
    if returncode == 0:
        return "survived", "exit 0", []
    if returncode != 1:
        return "global", f"exit {returncode}", []
    failed = []
    for line in output.splitlines():
        if line.startswith("FAILED "):
            rest = line[len("FAILED "):]
            node, _, why = rest.partition(" - ")
            failed.append((node.strip(), why))
    if not failed:
        return "global", "exit 1, errors only", []
    real = [n for n, why in failed if n not in GLOBAL_TESTS and not _TMP_RACE.search(why)]
    if not real:
        if all(n in GLOBAL_TESTS for n, _ in failed):
            return "global", "only global tests failed", [n for n, _ in failed]
        return "global", "tmp-folder FileNotFoundError only", [n for n, _ in failed]
    return "killed", "behavioural", real


def run_tests(root: Path) -> tuple[str, int, str, list[str]]:
    basetemp = root / ".pytest-tmp"
    inner = "ip link set lo up && " + " ".join(
        "'" + part + "'" if any(c in part for c in " *?") else part
        for part in PYTEST + ["--basetemp", str(basetemp)]
    )
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["TMPDIR"] = str(root / ".tmp")
    (root / ".tmp").mkdir(exist_ok=True)
    cmd = ["unshare", "-rn", "bash", "-c", inner]
    try:
        proc = subprocess.run(cmd, cwd=root, capture_output=True, text=True, timeout=TIMEOUT, env=env)
        status, reason, tests = classify(proc.returncode, proc.stdout + proc.stderr)
        return status, proc.returncode, reason, tests
    except subprocess.TimeoutExpired:
        return "timeout", -1, "timeout", []
    finally:
        shutil.rmtree(basetemp, ignore_errors=True)
        shutil.rmtree(root / ".tmp", ignore_errors=True)


def unique_key(row):
    return (row[0], row[2])


def _init_worker(repo: str, parent: str | None = None) -> None:
    d = Path(tempfile.mkdtemp(prefix="r0pr3mut-w-", dir=parent))
    repo_p = Path(repo)
    shutil.copytree(repo_p / "src", d / "src")
    shutil.copytree(repo_p / "tests", d / "tests", ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
    if (repo_p / "docs").exists():
        shutil.copytree(repo_p / "docs", d / "docs", ignore=shutil.ignore_patterns("__pycache__"))
    if (repo_p / "tools").exists():
        shutil.copytree(repo_p / "tools", d / "tools", ignore=shutil.ignore_patterns("__pycache__"))
    for name in ("pyproject.toml", "setup.cfg", "pytest.ini", "conftest.py"):
        src = repo_p / name
        if src.exists():
            shutil.copy2(src, d / name)
    _WORKER["root"] = d


def _run_job(item):
    rel, idx, label, mutated, orig = item
    path = _WORKER["root"] / "src" / "guppi" / "r0" / rel
    path.write_text(mutated + "\n")
    try:
        status, code, reason, tests = run_tests(_WORKER["root"])
    finally:
        path.write_text(orig)
    digest = hashlib.sha256(mutated.encode()).hexdigest()[:16]
    return (rel, idx, label, status, code, reason, digest, tests[:3])


def _summary(rows, title: str) -> list[str]:
    counts = {k: 0 for k in ("killed", "survived", "global", "timeout")}
    for r in rows:
        counts[r[3]] += 1
    n = len(rows)
    honest = (100.0 * counts["killed"] / n) if n else 0.0
    return [f"{title}: total {n} killed {counts['killed']} survived {counts['survived']} "
            f"global/invalid {counts['global']} timeout {counts['timeout']} "
            f"honest score {counts['killed']}/{n} = {honest:.2f}% (global, invalid and timeout count as survivors)"]


def _dedupe(rows, key):
    """One row per key; a key counts as killed only if some row for it was a real kill."""
    rank = {"killed": 3, "survived": 2, "timeout": 1, "global": 0}
    by_key = {}
    for row in rows:
        k = key(row)
        prev = by_key.get(k)
        if prev is None or rank[row[3]] > rank[prev[3]]:
            by_key[k] = row
    return list(by_key.values())


def main():
    print("work parallel", N_WORKERS, flush=True)
    results = []
    originals = {path: path.read_text() for path in TARGETS}
    only = os.environ.get("R0_MUT_ONLY")
    wanted = None
    if os.environ.get("R0_MUT_LABELS"):
        wanted = {ln.strip() for ln in Path(os.environ["R0_MUT_LABELS"]).read_text().splitlines() if ln.strip()}
    jobs = []
    total = 0
    for path in TARGETS:
        if only and path.name != only:
            continue
        names = all_focus(originals[path])
        n = count_candidates(originals[path], names)
        print(f"candidates {path.name}: {n}", flush=True)
        total += n
        src = originals[path]
        for i in range(1, n + 1):
            mutated, label = apply_one(src, names, i)
            # Noop = same AST as the original (text after unparse always differs from the source).
            if mutated is None or ast.dump(ast.parse(mutated)) == ast.dump(ast.parse(src)):
                if wanted is None:
                    results.append((path.name, i, "noop", "skipped", "", "", "", []))
                continue
            if os.environ.get("R0_MUT_LIST"):                       # list the labels only (to build an R0_MUT_LABELS file)
                print(f"LABEL {path.name}|{i}|{label}", flush=True)
                continue
            if wanted is not None and f"{path.name}|{i}|{label}" not in wanted and f"{path.name}|{label}" not in wanted:
                continue
            jobs.append((path.name, i, label, mutated, src))
    print("total", total, "jobs", len(jobs), "noops already", len(results), flush=True)
    if os.environ.get("R0_MUT_LIST"):
        return
    done = 0
    parent = tempfile.mkdtemp(prefix="r0pr3mut-")
    try:
        with ProcessPoolExecutor(max_workers=N_WORKERS, initializer=_init_worker, initargs=(str(REPO), parent)) as pool:
            futs = [pool.submit(_run_job, job) for job in jobs]
            for fut in as_completed(futs):
                row = fut.result()
                results.append(row)
                done += 1
                if done % 25 == 0 or done == len(jobs):
                    print(f"{done:4d}/{len(jobs)} {row[0]} {row[2]} -> {row[3]} ({row[5]})", flush=True)
    finally:
        shutil.rmtree(parent, ignore_errors=True)
    skipped = [r for r in results if r[3] == "skipped"]
    ran = [r for r in results if r[3] != "skipped"]
    by_label = _dedupe(ran, lambda r: (r[0], r[2]))
    by_source = _dedupe(ran, lambda r: (r[0], r[6]))
    lines = ["==== SUMMARY ====", f"candidates {total} noops {len(skipped)} jobs {len(ran)}"]
    lines += _summary(ran, "raw")
    lines += _summary(by_label, "unique by label (file, label)")
    lines += _summary(by_source, "unique by source (file, sha256 of mutated source)")
    reasons = {}
    for r in ran:
        if r[3] == "global":
            reasons[r[5]] = reasons.get(r[5], 0) + 1
    lines.append("raw global/invalid by reason: " + ", ".join(f"{k}: {v}" for k, v in sorted(reasons.items())))
    lines.append("BY FILE (unique by label) killed/survived/global/timeout:")
    by_file = {}
    for r in by_label:
        c = by_file.setdefault(r[0], {"killed": 0, "survived": 0, "global": 0, "timeout": 0})
        c[r[3]] += 1
    for name, c in sorted(by_file.items()):
        lines.append(f"  {name}: {c['killed']} killed, {c['survived']} survived, {c['global']} global/invalid, {c['timeout']} timeout")
    lines.append("SURVIVORS (unique by label, sorted):")
    lines += [f"  {r[0]}|{r[1]}|{r[2]}" for r in sorted(by_label, key=lambda r: (r[0], r[1])) if r[3] == "survived"]
    lines.append("GLOBAL/INVALID (unique by label, sorted):")
    lines += [f"  {r[0]}|{r[1]}|{r[2]} [{r[5]}] {r[7]}" for r in sorted(by_label, key=lambda r: (r[0], r[1])) if r[3] == "global"]
    lines.append("TIMEOUTS (unique by label, sorted):")
    lines += [f"  {r[0]}|{r[1]}|{r[2]}" for r in sorted(by_label, key=lambda r: (r[0], r[1])) if r[3] == "timeout"]
    for ln in lines:
        print(ln, flush=True)
    out = Path(os.environ.get("R0_MUT_OUT", "mutation-results.txt"))
    body = ["# raw (file, index, label, status, exit, reason, source sha256[:16], first killing tests)"]
    body += [str(r) for r in sorted(results, key=lambda r: (r[0], r[1]))]
    out.write_text("\n".join(body + [""] + lines) + "\n")
    print("wrote", out, flush=True)


if __name__ == "__main__":
    main()
