"""DI-1 / M1 (offline awareness): the choke-point guard extended to every kernel read (Bedrock PR #23 carryover: explain.py read
``kernel.explain`` around the choke point).  ``.project``, ``.explain`` and ``.events`` attribute access on anything is allowed only in
``timeline.py``.  Written before the change (red first)."""
from __future__ import annotations

import ast
from pathlib import Path

AWARENESS = Path(__file__).resolve().parents[2] / "src" / "guppi" / "awareness"
KERNEL_READS = {"project", "explain", "events", "project_all"}


def offences(path: Path) -> list[str]:
    if path.name == "timeline.py":
        return []
    return [f"{path.name}:{n.lineno}: .{n.attr}" for n in ast.walk(ast.parse(path.read_text()))
            if isinstance(n, ast.Attribute) and n.attr in KERNEL_READS]


def test_only_timeline_reads_the_kernel():
    files = sorted(AWARENESS.glob("*.py"))
    assert any(p.name == "explain.py" for p in files)
    assert [o for p in files for o in offences(p)] == []


def test_the_guard_catches_a_direct_kernel_explain_read(tmp_path):
    bad = tmp_path / "explain.py"
    bad.write_text("def f(scene, oid):\n    return scene.kernel.explain(oid).observation\n")
    assert offences(bad)
