"""The separations Experiment 02 promises, checked mechanically (docs/experiments/02-expectation-contract.md):

* the kernel knows nothing of expectations or domains, and is unchanged since Milestone A (the central-change ledger is empty);
* the generic expectation contract knows no source, domain or property, reads the kernel only through its public interface,
  reads no wall clock and runs no dynamic code;
* domain declarations depend on the expectation contract only: no adapter, no kernel internals.
"""
from __future__ import annotations

import ast
import shutil
import subprocess
from pathlib import Path

import pytest

from test_contract_stability import _dynamic_code, _executable_names_and_strings, _source_tokens

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src" / "guppi"
BASELINE = "14955bf"                                  # main after Milestone A was merged: the start of Milestone B
PATCH = ROOT / "docs" / "experiments" / "02-kernel-diff-since-milestone-a.patch"
DOMAIN_TOKENS = {"power", "watt", "volt", "current_a", "ampere", "nameplate", "electrical", "compressor", "pwr"}


def _trees(package: str):
    return [(p.name, ast.parse(p.read_text())) for p in sorted((SRC / package).glob("*.py"))]


def _imports(tree: ast.AST) -> set[str]:
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            out.add("." * node.level + (node.module or ""))
        elif isinstance(node, ast.Import):
            out |= {a.name for a in node.names}
    return out


def _git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)


def test_the_kernel_imports_nothing_from_expectations_or_domains():
    for name, tree in _trees("kernel"):
        assert not {m for m in _imports(tree) if "expectations" in m or "domains" in m}, name


def test_the_kernel_is_unchanged_since_milestone_a_and_the_committed_diff_says_so():
    if shutil.which("git") is None or _git("cat-file", "-e", f"{BASELINE}^{{commit}}").returncode != 0:
        pytest.skip("the Milestone B baseline commit is not available in this checkout")
    result = _git("diff", "--no-ext-diff", "--no-color", BASELINE, "--", "src/guppi/kernel")
    assert result.returncode == 0, f"git diff failed: {result.stderr}"              # an empty diff must not come from a failure
    diff = result.stdout
    assert PATCH.read_text() == diff, f"regenerate: git diff {BASELINE} -- src/guppi/kernel > {PATCH.relative_to(ROOT)}"
    assert diff == "", "a central change needs a row in the Experiment 02 central-change ledger and a stated reason"


def test_the_expectation_contract_depends_only_on_the_kernels_public_contract():
    allowed = {"__future__", "enum", "hashlib", "json", "dataclasses", "datetime", "fractions", "typing",
               "guppi.kernel", "guppi.kernel.contract", ".contract", ".evidence", ".engine"}
    for name, tree in _trees("expectations"):
        assert _imports(tree) <= allowed, (name, _imports(tree) - allowed)
        private = [n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute) and n.attr.startswith("_") and not n.attr.endswith("__")]
        assert private == [], (name, private)                                          # no kernel._conn, no internals
        assert "sqlite3" not in _imports(tree)


def test_the_expectation_contract_knows_no_source_domain_or_property():
    tokens = _source_tokens() | DOMAIN_TOKENS
    offenders = [(name, text, t) for name, tree in _trees("expectations") for text in _executable_names_and_strings(tree)
                 for t in tokens if t in text.lower()]
    assert offenders == []


def test_the_expectation_layer_reads_no_wall_clock_and_runs_no_dynamic_code():
    for package in ("expectations", "domains"):
        for name, tree in _trees(package):
            violations, compiles = _dynamic_code(tree)
            assert violations == [] and compiles == [], (package, name)
            for node in ast.walk(tree):
                if isinstance(node, (ast.Import, ast.ImportFrom)):
                    assert not {m.split(".")[0] for m in _imports(node)} & {"time", "random", "secrets", "uuid"}, name
                elif isinstance(node, ast.Attribute):
                    assert node.attr not in {"utcnow", "today", "monotonic", "perf_counter", "urandom", "now"}, f"{name}: {node.attr}"


def test_domain_declarations_depend_on_the_expectation_contract_only():
    for name, tree in _trees("domains"):
        assert _imports(tree) <= {"__future__", "fractions", "guppi.expectations.contract"}, (name, _imports(tree))


def test_the_boundary_checks_are_not_vacuous():
    bad = ast.parse("from guppi.sources import compressor_monitor\nx = kernel._conn\ny = 'power_w'\n")
    assert "guppi.sources" in _imports(bad)
    assert [n.attr for n in ast.walk(bad) if isinstance(n, ast.Attribute)] == ["_conn"]
    assert any("power" in t for t in _executable_names_and_strings(bad))


# A declaration is versioned: changing anything in it under the same version must fail here.  Version 1 was amended once,
# before first review, after the internal adversarial review (docs/experiments/02-expectation-contract.md, "Amendments").
PINNED = {
    ("electrical.real_power_le_apparent_power.power_pct_of_nameplate", 1): "f0de905d787200ac43441ce5f71c4995e92f5fc4525883a56b54ebdf493f91f5",
    ("electrical.real_power_le_apparent_power.power_w", 1): "8335d15695f74a441fe35ebe3b4c42ad6d1e725ae4d03f22371a3f124ae1847e",
}


def test_each_declared_version_is_pinned_to_its_digest():
    from guppi.domains.electrical import BINDINGS
    assert {(x.expectation_id, x.version): x.digest for x in BINDINGS} == PINNED
