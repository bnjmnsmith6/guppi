"""The separations B-F2-5 promises, checked mechanically (docs/experiments/02-eligibility-gate.md):

* the gate is outside the kernel: nothing under ``src/`` imports it, and the kernel is unchanged (the first slice's
  ``test_the_kernel_is_unchanged_since_milestone_a_and_the_committed_diff_says_so`` still holds);
* it reads the kernel only through its public interface and ``guppi.expectations``, and calls nothing that writes;
* it knows no source, domain or property, reads no wall clock or randomness, and runs no dynamic code.
"""
from __future__ import annotations

import ast
from pathlib import Path

from test_contract_stability import _dynamic_code, _executable_names_and_strings, _source_tokens

DOMAIN_TOKENS = {"power", "watt", "volt", "current_a", "ampere", "nameplate", "electrical", "compressor", "pwr"}   # as for expectations
SRC = Path(__file__).resolve().parents[2] / "src" / "guppi"
WRITERS = {"ingest", "register_resource", "register_source", "propose_mapping", "approve_mapping", "revoke_mapping", "reinterpret",
           "install_adapter", "install_archived_adapter", "rebuild_into", "close", "execute", "executemany", "commit"}


def _imports(tree: ast.AST) -> set[str]:
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            out.add("." * node.level + (node.module or ""))
        elif isinstance(node, ast.Import):
            out |= {a.name for a in node.names}
    return out


def _trees(package: str):
    return [(p.name, ast.parse(p.read_text())) for p in sorted((SRC / package).glob("*.py"))]


def test_nothing_under_src_imports_the_gate():
    for package in ("kernel", "expectations", "domains", "sources"):
        for name, tree in _trees(package):
            assert not {m for m in _imports(tree) if "eligibility" in m}, (package, name)


def test_the_gate_depends_only_on_the_public_kernel_and_the_expectation_contract():
    allowed = {"__future__", "enum", "hashlib", "dataclasses", "datetime", "fractions", "types", "typing",
               "guppi.kernel", "guppi.kernel.contract", "guppi.expectations", "guppi.expectations.evidence", ".contract", ".core"}
    for name, tree in _trees("eligibility"):
        assert _imports(tree) <= allowed, (name, _imports(tree) - allowed)
        private = [n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute) and n.attr.startswith("_") and not n.attr.endswith("__")]
        assert private == [], (name, private)                                          # no kernel._conn, no internals


def test_the_gate_calls_nothing_that_writes():
    for name, tree in _trees("eligibility"):
        called = {n.func.attr for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
        assert not called & WRITERS, (name, called & WRITERS)


def test_the_gate_knows_no_source_domain_or_property():
    tokens = _source_tokens() | DOMAIN_TOKENS
    offenders = [(name, text, t) for name, tree in _trees("eligibility") for text in _executable_names_and_strings(tree)
                 for t in tokens if t in text.lower()]
    assert offenders == []


def test_the_gate_reads_no_wall_clock_or_randomness_and_runs_no_dynamic_code():
    """It reads the instant a projection was asked about (``projection.now``) but never asks a clock for one."""
    for name, tree in _trees("eligibility"):
        violations, compiles = _dynamic_code(tree)
        assert violations == [] and compiles == [], name
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                assert not {m.split(".")[0] for m in _imports(node)} & {"time", "random", "secrets", "uuid"}, name
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                assert node.func.attr not in {"now", "utcnow", "today", "monotonic", "perf_counter", "urandom"}, f"{name}: {node.func.attr}()"
