"""Boundary tests 1, 2, 4, 5, 6 (design 2.3): mechanical, in the style of the existing suites.  They glob the package, so every
module added later is covered the day it appears.  (3 is test_registry_and_scan; 7 and 8 and 10 and 11 live with their subjects.)"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

from test_contract_stability import _dynamic_code, _executable_names_and_strings

ROOT = Path(__file__).resolve().parents[2] / "src" / "guppi"
CORE = sorted((ROOT / "everyday").glob("*.py"))
HA_SOURCES = sorted((ROOT / "sources").glob("ha_sim*.py"))

STDLIB_OK = {"__future__", "enum", "hashlib", "json", "dataclasses", "datetime", "fractions", "typing", "re", "sqlite3", "pathlib",
             "collections", "itertools", "functools", "types", "heapq", "abc", "contextlib", "operator"}
KERNEL_WRITERS = {"ingest", "register_resource", "register_source", "propose_mapping", "approve_mapping", "revoke_mapping", "reinterpret",
                  "install_adapter", "install_archived_adapter", "rebuild_into"}
VENDOR_TOKENS = {"home_assistant", "hass", "entity_id", "media_player", "assumed_state", "last_changed", "last_reported"}
NO_NETWORK = {"socket", "urllib", "http", "ssl", "asyncio", "select", "selectors", "ftplib", "smtplib", "xmlrpc", "requests",
              "time", "random", "secrets", "subprocess", "threading", "multiprocessing", "importlib", "builtins"}


def _tree(path: Path) -> ast.AST:
    return ast.parse(path.read_text())


def _imports(tree: ast.AST) -> set[str]:
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            out.add("." * node.level + (node.module or ""))
        elif isinstance(node, ast.Import):
            out |= {a.name for a in node.names}
    return out


def test_the_core_exists():
    assert {p.name for p in CORE} >= {"contract.py", "registry.py"}


@pytest.mark.parametrize("path", CORE, ids=lambda p: p.name)
def test_1_core_imports_only_the_allow_list_and_never_touches_kernel_internals(path):
    imports = _imports(_tree(path))
    ok = {m for m in imports if m in STDLIB_OK or m == "guppi.kernel" or (m.startswith(".") and m.lstrip(".") != "")}
    assert imports <= ok | {"."}, (path.name, imports - ok)
    for node in ast.walk(_tree(path)):                       # public names only
        if isinstance(node, ast.ImportFrom) and node.module == "guppi.kernel":
            import guppi.kernel as k
            assert {a.name for a in node.names} <= set(k.__all__), (path.name, [a.name for a in node.names])
    private = [n.attr for n in ast.walk(_tree(path)) if isinstance(n, ast.Attribute) and n.attr.startswith("_") and not n.attr.endswith("__")
               and not (isinstance(n.value, ast.Name) and n.value.id in ("self", "cls"))]
    assert private == [], (path.name, private)


@pytest.mark.parametrize("path", CORE, ids=lambda p: p.name)
def test_2_core_knows_no_vendor(path):
    # `assumed_state_only` is a registered verdict reason (design 5.3), not Home Assistant's `assumed_state` attribute: that exact
    # string is exempt, nothing else containing a vendor token is.  (P2 listed both; the clash is reported in the acceptance report.)
    texts = [t for t in _executable_names_and_strings(_tree(path)) if t != "assumed_state_only"]
    offenders = [text for text in texts for t in VENDOR_TOKENS if t in text.lower()]
    assert offenders == [], (path.name, offenders)


@pytest.mark.parametrize("path", CORE + HA_SOURCES, ids=lambda p: p.name)
def test_4_no_wall_clock_randomness_dynamic_code_or_network(path):
    tree = _tree(path)
    banned = {m for m in _imports(tree) if m.split(".")[0] in NO_NETWORK}
    assert banned == set(), (path.name, banned)
    violations, _ = _dynamic_code(tree)
    # sources/ha_sim*.py are vendor code and may import sibling helpers; the dynamic-code check there is about exec/eval/compile
    violations = [v for v in violations if not v.startswith("imports from")] if path in HA_SOURCES else violations
    assert violations == [], (path.name, violations)
    clock_reads = [n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute) and n.attr in ("utcnow", "today", "monotonic", "time_ns")
                   or (isinstance(n, ast.Attribute) and n.attr == "now" and isinstance(n.value, ast.Name) and n.value.id == "datetime")]
    assert clock_reads == [], (path.name, clock_reads)


@pytest.mark.parametrize("path", CORE, ids=lambda p: p.name)
def test_5_core_calls_no_kernel_writer(path):
    called = {n.func.attr for n in ast.walk(_tree(path)) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
    assert not called & KERNEL_WRITERS, (path.name, called & KERNEL_WRITERS)


@pytest.mark.parametrize("path", CORE, ids=lambda p: p.name)
def test_5_the_reader_and_verifier_hold_no_store_handle(path):
    if path.name not in ("kernel_reader.py", "verify.py", "evidence_policy.py"):
        return
    called = {n.func.attr for n in ast.walk(_tree(path)) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
    assert not called & {"execute", "executemany", "commit", "close"}, (path.name, called)


@pytest.mark.parametrize("path", CORE, ids=lambda p: p.name)
def test_6_core_never_reads_actionable_or_imports_the_gate(path):
    tree = _tree(path)
    assert not {m for m in _imports(tree) if any(x in m for x in ("eligibility", "expectations", "corroboration", "domains", "sources"))}
    assert "actionable" not in {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}


def test_9_no_skipped_xfailed_or_conditionally_skipped_test_in_this_suite():
    """CI fails any skipped test.  The only skips are the two git-history tests, which skip solely in a scratch copy with no .git (the
    mutation tool's convention); everything else must run everywhere."""
    allowed = {"test_kernel_untouched.py", "test_cases_integrity.py"}
    offenders = []
    for path in sorted(Path(__file__).parent.rglob("*.py")):
        if path == Path(__file__):
            continue
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Attribute) and node.attr in ("skip", "skipif", "xfail", "importorskip") and \
                    not (node.attr == "skip" and path.name in allowed):
                offenders.append((path.name, node.attr))
    assert offenders == []


def test_10_the_engine_has_exactly_one_actuator_call_site_and_no_retry_path():
    tree = _tree(ROOT / "everyday" / "engine.py")
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    sites = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "execute"]
    assert len(sites) == 1, [n.lineno for n in sites]
    node, enclosing = sites[0], []
    while node in parents:
        node = parents[node]
        enclosing.append(node)
    assert not [n for n in enclosing if isinstance(n, (ast.For, ast.While, ast.AsyncFor, ast.comprehension, ast.ListComp, ast.GeneratorExp))]
    functions = [n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    assert not [f for f in functions if any(w in f.lower() for w in ("retry", "again", "reissue", "resend", "backoff"))]
    for path in CORE:
        assert not {m for m in _imports(_tree(path)) if m.split(".")[0] in ("sched", "threading", "asyncio", "time")}, path.name


@pytest.mark.case("E9")
def test_11_no_free_text_field_in_an_outbound_query():
    import dataclasses
    import enum
    import typing
    from datetime import date
    from guppi.everyday.lookup import OutboundQuery
    for name, hint in typing.get_type_hints(OutboundQuery).items():
        assert hint is date or (isinstance(hint, type) and issubclass(hint, enum.Enum)), (name, hint)
    assert [f.name for f in dataclasses.fields(OutboundQuery)] == ["topic", "subject", "date_from", "date_to"]
