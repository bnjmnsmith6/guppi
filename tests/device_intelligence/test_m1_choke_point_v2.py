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
    out = []
    for n in ast.walk(ast.parse(path.read_text())):
        if isinstance(n, ast.Attribute) and n.attr in KERNEL_READS:
            out.append(f"{path.name}:{n.lineno}: .{n.attr}")
        # edited after Bedrock's #24 re-check (ADV-81): getattr(kernel, "explain") and friends count too
        if isinstance(n, ast.Call) and any(isinstance(x, ast.Constant) and x.value in KERNEL_READS for x in n.args):
            fname = n.func.id if isinstance(n.func, ast.Name) else n.func.attr if isinstance(n.func, ast.Attribute) else None
            if fname in ("getattr", "attrgetter", "methodcaller", "hasattr"):
                out.append(f"{path.name}:{n.lineno}: {fname}")
    return out


def test_only_timeline_reads_the_kernel():
    files = sorted(AWARENESS.glob("*.py"))
    assert any(p.name == "explain.py" for p in files)
    assert [o for p in files for o in offences(p)] == []


def test_the_guard_catches_a_direct_kernel_explain_read(tmp_path):
    bad = tmp_path / "explain.py"
    bad.write_text("def f(scene, oid):\n    return scene.kernel.explain(oid).observation\n")
    assert offences(bad)


def test_the_guard_catches_a_getattr_kernel_read(tmp_path):            # added after Bedrock's #24 re-check (ADV-81)
    bad = tmp_path / "explain.py"
    bad.write_text("def f(scene, oid):\n    return getattr(scene.kernel, 'explain')(oid)\n")
    assert offences(bad)
