"""The foundation is development tooling only: the runtime never imports it, and it never imports the runtime."""
from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _imports(path: Path) -> set[str]:
    names = set()
    for node in ast.walk(ast.parse(path.read_text(), filename=str(path))):
        if isinstance(node, ast.Import):
            names.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module.split(".")[0])
    return names


def test_nothing_in_the_runtime_imports_the_agent_ops_tooling():
    offenders = [p for p in (ROOT / "src").rglob("*.py") if "agent_ops" in _imports(p) or "agentops" in _imports(p)]
    assert offenders == []


def test_the_tooling_imports_nothing_from_the_runtime():
    tooling = list((ROOT / "tools" / "agent_ops").rglob("*.py")) + [ROOT / "tools" / "agentops.py"]
    offenders = [p for p in tooling if "guppi" in _imports(p)]
    assert offenders == []


def test_the_tooling_uses_the_standard_library_only():
    import sys
    allowed = set(sys.stdlib_module_names) | {"agent_ops"}
    tooling = list((ROOT / "tools" / "agent_ops").rglob("*.py")) + [ROOT / "tools" / "agentops.py"]
    third_party = {(p.name, m) for p in tooling for m in _imports(p) if m not in allowed}
    assert third_party == set()
