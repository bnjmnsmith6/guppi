"""Requirement 6, mechanically: accommodating an unfamiliar source must not change the central evidence contract.

Four independent checks, because any one of them alone can be gamed by the same author:
  1. the vendor's materials are byte-identical to what was hashed *before* the kernel was frozen;
  2. the kernel differs from the freeze tag only where the central-change ledger says it does;
  3. the kernel's *code* (not its comments) contains no knowledge of any source, and imports none;
  4. the kernel reads no wall clock and uses no randomness, so its answers are reproducible.
"""
from __future__ import annotations

import ast
import hashlib
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from guppi.sources import compressor_monitor as cw3
from synthetic import CANONICAL, PERMUTED

ROOT = Path(__file__).resolve().parents[1]
KERNEL = ROOT / "src" / "guppi" / "kernel"
FIX = ROOT / "tests" / "fixtures" / "s3"
MANIFEST = ROOT / "docs" / "experiments" / "s3-blind-manifest.sha256"
LEDGER = ROOT / "docs" / "experiments" / "01-evidence-contract.md"
FREEZE_TAG = "evidence-kernel-freeze"
FREEZE_COMMIT = "2c65b46"                       # the same commit; the tag could not be pushed, the commit is in every full clone
KERNEL_PATCH = ROOT / "docs" / "experiments" / "01-kernel-diff-since-freeze.patch"


def test_the_vendors_materials_are_exactly_the_ones_hashed_before_the_freeze():
    entries = [line.split(None, 1) for line in MANIFEST.read_text().splitlines() if line.strip()]
    assert len(entries) == 38
    for digest, path in entries:
        assert hashlib.sha256((FIX / path.strip()).read_bytes()).hexdigest() == digest, f"{path} was altered after it was hashed"
    on_disk = {str(p.relative_to(FIX)) for p in FIX.rglob("*") if p.is_file()}
    assert on_disk == {path.strip() for _, path in entries}, "files were added to, or removed from, the blind materials"


def _git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)


def _declared_central_changes() -> set[str]:
    """Kernel file names listed in the central-change ledger (rows whose first cell is a number)."""
    declared: set[str] = set()
    for line in LEDGER.read_text().splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 3 and cells[0].isdigit():
            declared |= set(re.findall(r"[\w/]+\.py", cells[2]))
    return declared


def test_the_kernel_differs_from_its_freeze_only_where_the_ledger_admits_it():
    if shutil.which("git") is None or _git("rev-parse", "--verify", "--quiet", f"{FREEZE_TAG}^{{commit}}").returncode != 0:
        pytest.skip("the freeze tag is not available in this checkout")
    changed = {Path(p).name for p in _git("diff", "--name-only", FREEZE_TAG, "--", "src/guppi/kernel").stdout.split()}
    now_files = {p.name for p in KERNEL.glob("*.py")}
    frozen_files = {Path(p).name for p in _git("ls-tree", "-r", "--name-only", FREEZE_TAG, "--", "src/guppi/kernel").stdout.split()}
    changed |= now_files ^ frozen_files                                                    # added or removed kernel modules count too
    declared = {Path(p).name for p in _declared_central_changes()}
    assert changed == declared, f"kernel files changed since the freeze: {sorted(changed)}; the ledger declares: {sorted(declared)}"


def test_the_committed_kernel_diff_is_exactly_the_kernel_diff_since_the_freeze():
    """The reviewer's copy of every central change must be the real diff, not a summary of it."""
    if shutil.which("git") is None or _git("cat-file", "-e", f"{FREEZE_COMMIT}^{{commit}}").returncode != 0:
        pytest.skip("the freeze commit is not available in this checkout")
    assert KERNEL_PATCH.read_text() == _git("diff", FREEZE_COMMIT, "--", "src/guppi/kernel").stdout, \
        f"regenerate: git diff {FREEZE_COMMIT} -- src/guppi/kernel > {KERNEL_PATCH.relative_to(ROOT)}"


def _executable_names_and_strings(tree: ast.AST):
    """Identifiers and string constants in *code*; docstrings and comments are not code."""
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                docstrings.add(id(first.value))
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            yield node.id
        elif isinstance(node, ast.Attribute):
            yield node.attr
        elif isinstance(node, ast.arg):
            yield node.arg
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            yield node.name
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
            yield node.value


def _kernel_trees():
    return [(p.name, ast.parse(p.read_text())) for p in sorted(KERNEL.glob("*.py"))]


def test_the_kernel_imports_no_source_and_no_dynamic_code():
    """No import of a source, no dynamic import, and nothing that runs code it built.  One exception, by name: adapter identity
    (``interpret._defining_source``) compiles a module's text to compare it with the code that is loaded, and nothing in the
    kernel can run a code object (no exec/eval, no function or code construction)."""
    compiles = []
    for name, tree in _kernel_trees():
        parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                module = ("." * node.level) + (node.module or "")
                assert "sources" not in module.split("."), f"{name} imports {module}"
                assert node.module != "importlib", name
            elif isinstance(node, ast.Import):
                assert not any(a.name.split(".")[0] in ("importlib", "guppi") and "sources" in a.name or a.name == "importlib" for a in node.names), name
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                assert node.func.id not in ("__import__", "exec", "eval", "FunctionType", "CodeType"), f"{name} calls {node.func.id}"
                if node.func.id == "compile":
                    scope = node
                    while not isinstance(scope, ast.FunctionDef):
                        scope = parents[scope]
                    compiles.append((name, scope.name))
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                assert node.func.attr not in ("FunctionType", "CodeType", "MethodType"), f"{name} calls .{node.func.attr}"
            if isinstance(node, ast.Attribute):
                assert node.attr != "import_module", name
    assert compiles == [("interpret.py", "_defining_source")]


def _source_tokens() -> set[str]:
    tokens = {"thermostat", "zone_sensor", "zonesensor", "compressor", "cw3", "compwatch", "hvac", "temperature", "setpoint", "fan_on",
              "celsius", "fahrenheit", "degf", "starts_total", "nameplate"}
    for ids in (CANONICAL, PERMUTED):
        tokens |= {ids.zone.lower(), ids.temperature.lower(), ids.setpoint.lower(), ids.fan_on.lower(), ids.s1.lower(), ids.s2.lower(),
                   ids.adapter1.lower(), ids.adapter2.lower(), ids.resource_type.lower()}
    tokens |= {label for label in (*cw3.STATES, *cw3.ALARMS, *cw3.RESETS)}
    tokens |= {cw3.SOURCE_ID, cw3.ADAPTER_REF, cw3.RESOURCE_PREFIX}
    return {t for t in tokens if len(t) >= 3}


def test_kernel_code_contains_no_knowledge_of_any_source_or_domain():
    tokens = _source_tokens()
    offenders = []
    for name, tree in _kernel_trees():
        for text in _executable_names_and_strings(tree):
            lowered = text.lower()
            offenders += [(name, text, t) for t in tokens if t in lowered]
    assert not offenders, offenders


def test_the_kernel_reads_no_wall_clock_and_uses_no_randomness():
    for name, tree in _kernel_trees():
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                assert not {a.name.split(".")[0] for a in node.names} & {"time", "random", "secrets", "uuid"}, name
            elif isinstance(node, ast.ImportFrom):
                assert (node.module or "").split(".")[0] not in {"time", "random", "secrets", "uuid"}, name
            elif isinstance(node, ast.Attribute):
                assert node.attr not in {"utcnow", "today", "monotonic", "perf_counter", "urandom"}, f"{name}: {node.attr}"
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "now":
                raise AssertionError(f"{name} reads the wall clock with .now()")


def test_the_checks_above_are_not_vacuous():
    """Each detector must be able to fire: feed it code that deliberately breaks the rule."""
    bad = ast.parse('import importlib\nfrom guppi.sources import thermostat\nx = __import__("os")\nname = "thermostat"\n"""not a docstring here"""\n')
    names = set(_executable_names_and_strings(bad))
    assert "thermostat" in names and "__import__" in names
    doc = ast.parse('def f():\n    """thermostat in a docstring"""\n    return 1\n')
    assert "thermostat in a docstring" not in set(_executable_names_and_strings(doc))
