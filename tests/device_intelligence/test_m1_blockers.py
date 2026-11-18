"""DI-1 / M1 (offline awareness): the three blocking tests of the DI enrollment gate (Bedrock PR #23 must-fix 8; gate record
docs/integration/di-enrollment-gate.json).  They keep the deferred kernel-roots decision and hole 8 visible in CI."""
from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

import m1_world as w
from m1_scenes import after, routes, snap, st
from guppi.awareness import replay as rp

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src" / "guppi"
GATE = json.loads((ROOT / "docs" / "integration" / "di-enrollment-gate.json").read_text())
GATE_ID = "DI-ENROLL-GATE-1"

# Raw kernel reads that existed when the gate opened (AST count per file).  Each is allowed only under the gate id; a new one fails.
RAW_READ_ALLOW = {
    "awareness/timeline.py": None,                      # the M1 choke point itself
    "eligibility/core.py": 3, "everyday/engine.py": 2, "everyday/kernel_reader.py": 1, "everyday/verify.py": 3,
    "corroboration/evidence.py": 1, "expectations/evidence.py": 1,
}


def raw_reads(path: Path) -> int:
    n = 0
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Attribute) and node.attr == "actionable" and isinstance(node.ctx, ast.Load):
            n += 1
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "project":
            n += 1
    return n


def test_the_gate_record_is_open_and_names_its_blockers():
    assert GATE["gate"] == GATE_ID and GATE["status"] in ("open", "closed") and len(GATE["blockers"]) >= 3


# Blocker 1 pins today's known-bad kernel answer.  It was a strict xfail, but CI fails any xfailed test, so it now asserts the hole
# itself: the day the kernel learns device roots this test fails, and the gate record must be updated in the same change.
def test_blocker1_the_kernel_still_calls_a_same_device_pair_actionable(tmp_path):
    world = w.build(tmp_path / "k.db", w.load_manifest())
    T0 = w.T0
    rp.replay(world.kernel, world.clock.at, [(T0, snap([st("light.lamp_c", "on", after(T0, -5))])),
                                             (after(T0, 1), snap([st("light.lamp_c", "on", after(T0, -4), assumed=True)], sid="s2"))],
              routes(world))
    p = world.kernel.project("lamp_c", "power", now=after(T0, 1))
    assert p.agreeing_sources == 2                                  # the pair really is there
    assert p.actionable is True, (f"{GATE_ID} blocker 1 changed: the kernel no longer calls the same-device pair actionable. "
                                  "Update docs/integration/di-enrollment-gate.json and this test together.")


def test_blocker2_no_new_raw_kernel_read_anywhere_in_src():
    found = {}
    for path in sorted(SRC.rglob("*.py")):
        rel = path.relative_to(SRC).as_posix()
        if rel.startswith("kernel/"):
            continue
        n = raw_reads(path)
        if n:
            found[rel] = n
    unexpected = {f: n for f, n in found.items() if f not in RAW_READ_ALLOW or (RAW_READ_ALLOW[f] is not None and n > RAW_READ_ALLOW[f])}
    assert unexpected == {}, f"new raw .actionable/.project( read(s) outside the M1 choke point while {GATE_ID} is open: {unexpected}"


def test_blocker2_the_guard_counts_reads(tmp_path):
    f = tmp_path / "x.py"
    f.write_text("def g(k, p):\n    k.project('a', 'b', now=None)\n    return p.actionable\n")
    assert raw_reads(f) == 2


def _enrolls(path: Path) -> list[str]:
    out = []
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "register_source":
            out.append(f"{path.name}:{node.lineno}: register_source")
        if isinstance(node, ast.Dict):
            for k, v in zip(node.keys, node.values):
                if isinstance(k, ast.Constant) and k.value == "di_enrolled" and not (isinstance(v, ast.Constant) and v.value is False):
                    out.append(f"{path.name}:{node.lineno}: di_enrolled set")
        if isinstance(node, ast.keyword) and node.arg == "di_enrolled" and not (isinstance(node.value, ast.Constant) and node.value.value is False):
            out.append(f"{path.name}:{node.value.lineno}: di_enrolled keyword")
    return out


def test_blocker3_nothing_in_src_enrolls_or_registers_a_source_while_the_gate_is_open():
    if GATE["status"] != "open":
        pytest.fail("gate closed: replace this test with the owner-approved enrollment checks")
    hits = [h for p in sorted(SRC.rglob("*.py")) if not p.relative_to(SRC).as_posix().startswith("kernel/") for h in _enrolls(p)]
    assert hits == []


def test_blocker3_the_enrollment_scan_catches_both_shapes(tmp_path):
    f = tmp_path / "x.py"
    f.write_text("def g(k, flag):\n    k.register_source('s', 'd', actor='a')\n    return {'di_enrolled': flag}\n")
    assert len(_enrolls(f)) == 2
