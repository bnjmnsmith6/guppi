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
"""
from __future__ import annotations

import ast
import os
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
PYTEST = [sys.executable, "-m", "pytest", "-q", "--tb=no", "-p", "no:cacheprovider",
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
          "tests/device_intelligence/test_m1_blockers.py"]
TIMEOUT = 90
OPEN_FLAGS = {"O_NONBLOCK", "O_NOFOLLOW", "O_EXCL", "O_CREAT", "O_APPEND", "O_RDONLY", "O_WRONLY", "O_RDWR"}
N_WORKERS = 6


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


def run_tests(root: Path) -> tuple[str, int]:
    inner = "ip link set lo up && " + " ".join(
        "'" + part + "'" if any(c in part for c in " *?") else part for part in PYTEST
    )
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    cmd = ["unshare", "-rn", "bash", "-c", inner]
    try:
        proc = subprocess.run(cmd, cwd=root, capture_output=True, text=True, timeout=TIMEOUT, env=env)
        return ("killed" if proc.returncode != 0 else "survived"), proc.returncode
    except subprocess.TimeoutExpired:
        return "timeout", -1


def unique_key(row):
    return (row[0], row[2])


def _init_worker(repo: str) -> None:
    d = Path(tempfile.mkdtemp(prefix="r0pr3mut-w-"))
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
        status, code = run_tests(_WORKER["root"])
    finally:
        path.write_text(orig)
    return (rel, idx, label, status, code)


def main():
    print("work parallel", N_WORKERS, flush=True)
    results = []
    originals = {path: path.read_text() for path in TARGETS}
    jobs = []
    total = 0
    for path in TARGETS:
        names = all_focus(originals[path])
        n = count_candidates(originals[path], names)
        print(f"candidates {path.name}: {n}", flush=True)
        total += n
        src = originals[path]
        for i in range(1, n + 1):
            mutated, label = apply_one(src, names, i)
            # Noop = same AST as the original (text after unparse always differs from the source).
            if mutated is None or ast.dump(ast.parse(mutated)) == ast.dump(ast.parse(src)):
                results.append((path.name, i, "noop", "skipped", ""))
                continue
            jobs.append((path.name, i, label, mutated, src))
    print("total", total, "jobs", len(jobs), "noops already", len(results), flush=True)
    done = 0
    with ProcessPoolExecutor(max_workers=N_WORKERS, initializer=_init_worker, initargs=(str(REPO),)) as pool:
        futs = [pool.submit(_run_job, job) for job in jobs]
        for fut in as_completed(futs):
            row = fut.result()
            results.append(row)
            done += 1
            if done % 25 == 0 or done == len(jobs):
                print(f"{done:4d}/{len(jobs)} {row[0]} {row[2]} -> {row[3]}", flush=True)
    by_key = {}
    skipped = [r for r in results if r[3] == "skipped"]
    for row in results:
        if row[3] == "skipped":
            continue
        key = unique_key(row)
        prev = by_key.get(key)
        if prev is None or (prev[3] != "killed" and row[3] == "killed"):
            by_key[key] = row
    unique = list(by_key.values())
    survived = [r for r in unique if r[3] in {"survived", "timeout"}]
    killed = [r for r in unique if r[3] == "killed"]
    raw_survived = [r for r in results if r[3] in {"survived", "timeout"}]
    raw_killed = [r for r in results if r[3] == "killed"]
    print("==== SUMMARY ====", flush=True)
    print("raw", len(results), "killed", len(raw_killed), "survived", len([r for r in raw_survived if r[3]=="survived"]),
          "timeout", len([r for r in raw_survived if r[3]=="timeout"]),
          "noop", len(skipped), flush=True)
    print("unique", len(unique), "killed", len(killed), "survived", len([r for r in survived if r[3]=="survived"]),
          "timeout", len([r for r in survived if r[3]=="timeout"]), flush=True)
    by_file = {}
    for r in unique:
        by_file.setdefault(r[0], [0, 0])
        if r[3] == "killed":
            by_file[r[0]][0] += 1
        else:
            by_file[r[0]][1] += 1
    print("BY FILE killed/survived:", flush=True)
    for name, (k, s) in sorted(by_file.items()):
        print(f"  {name}: {k}/{k+s} killed, {s} survived", flush=True)
    print("SURVIVORS:", flush=True)
    for r in survived:
        print(" ", r, flush=True)
    out = Path("mutation-results.txt")
    lines = ["# raw"] + [str(r) for r in results] + ["# unique"] + [str(r) for r in unique]
    out.write_text("\n".join(lines) + "\n")
    print("wrote", out, flush=True)


if __name__ == "__main__":
    main()
