"""DI-1 / M1 (offline awareness): the blocking tests of the DI enrollment gate (Bedrock PR #23 must-fix 8; tightened after
Bedrock's #24 re-check).  Gate record: docs/integration/di-enrollment-gate.json.  They keep the deferred kernel-roots decision and
hole 8 visible in CI, and tie the kernel same-device pin to the gate so the gate cannot be closed while the hole is still there."""
from __future__ import annotations

import ast
import copy
import json
from collections import Counter
from pathlib import Path

import pytest

import m1_world as w
from m1_scenes import after, routes, snap, st
from guppi.awareness import replay as rp

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src" / "guppi"
GATE = json.loads((ROOT / "docs" / "integration" / "di-enrollment-gate.json").read_text())
GATE_ID = "DI-ENROLL-GATE-1"

# Attribute names that read the kernel's own answer or its projection entry points (Bedrock #24 re-check ADV-81: kernel_actionable,
# project_all, an aliased project, and getattr/attrgetter/hasattr with a constant name all count).
RAW_NAMES = {"actionable", "kernel_actionable", "project", "project_all"}
_DYNAMIC = {"getattr", "attrgetter", "hasattr"}


def raw_reads(path: Path) -> list[str]:
    """Fingerprints (``ast.unparse``) of every raw read in ``path``, sorted.  Exact, so swapping one read for another shows."""
    out = []
    for n in ast.walk(ast.parse(path.read_text())):
        if isinstance(n, ast.Attribute) and n.attr in RAW_NAMES:
            out.append(ast.unparse(n))
        elif isinstance(n, ast.Call):
            fname = n.func.id if isinstance(n.func, ast.Name) else n.func.attr if isinstance(n.func, ast.Attribute) else None
            if fname in _DYNAMIC and any(isinstance(x, ast.Constant) and x.value in RAW_NAMES for x in n.args):
                out.append(ast.unparse(n))
    return sorted(out)


def _scan_src() -> dict[str, list[str]]:
    found = {}
    for path in sorted(SRC.rglob("*.py")):
        rel = path.relative_to(SRC).as_posix()
        if rel.startswith("kernel/"):
            continue
        r = raw_reads(path)
        if r:
            found[rel] = r
    return found


def _kernel_pair_actionable(tmp_path) -> bool:
    world = w.build(tmp_path / "k.db", w.load_manifest())
    T0 = w.T0
    rp.replay(world.kernel, world.clock.at, [(T0, snap([st("light.lamp_c", "on", after(T0, -5))])),
                                             (after(T0, 1), snap([st("light.lamp_c", "on", after(T0, -4), assumed=True)], sid="s2"))],
              routes(world))
    p = world.kernel.project("lamp_c", "power", now=after(T0, 1))       # test code reads the raw kernel on purpose: this is the pin
    assert p.agreeing_sources == 2                                       # the pair really is there
    return p.actionable is True


def gate_may_close(gate: dict, *, pin_holds: bool, found: dict) -> list[str]:
    """The entry criteria (gate record ``entry_criteria``) as code.  Returns what is still missing; empty means it may close."""
    missing = []
    d = gate.get("owner_decision")
    if not (isinstance(d, dict) and d.get("by") == "owner" and d.get("choice") in ("kernel_roots", "choke_point_only")
            and isinstance(d.get("decided"), str) and d["decided"]):
        missing.append("owner decision")
    if pin_holds:
        missing.append("the kernel still calls a same-device pair actionable")
    allow = gate.get("raw_read_allow") or {}
    for rel, reads in found.items():
        entry = allow.get(rel)
        if entry is None or Counter(entry.get("reads", ())) != Counter(reads):
            missing.append(f"unlisted raw reads in {rel}")
        elif not entry.get("choke_point") and entry.get("owner_approved") is not True:
            missing.append(f"raw reads in {rel} not owner-approved")
    return missing


# --------------------------------------------------------------------------- the gate record and the pin

def test_the_gate_record_names_its_blockers_and_its_entry_criteria():
    assert GATE["gate"] == GATE_ID and GATE["status"] in ("open", "closed") and len(GATE["blockers"]) >= 3
    assert "owner_decision" in GATE and isinstance(GATE["raw_read_allow"], dict) and GATE["entry_criteria"]


# Blocker 1 pins today's known-bad kernel answer.  It was a strict xfail, but CI fails any xfailed test, so it asserts the hole
# itself, and (Bedrock #24 re-check) it is tied to the gate: while the hole holds, the gate must say "open".
def check_pin(gate: dict, holds: bool) -> None:
    assert holds, (f"{GATE_ID} blocker 1 changed: the kernel no longer calls the same-device pair actionable. "
                   "Update docs/integration/di-enrollment-gate.json and this test together.")
    assert gate["status"] == "open", f"{GATE_ID} may not be closed while the kernel calls a same-device pair actionable"


def test_blocker1_the_kernel_still_calls_a_same_device_pair_actionable_so_the_gate_stays_open(tmp_path):
    check_pin(GATE, _kernel_pair_actionable(tmp_path))


def test_check_pin_self_test():                       # added after the checker pass: the open-gate assertion was vacuous today
    check_pin({"status": "open"}, True)
    for gate, holds in (({"status": "closed"}, True), ({"status": "open"}, False)):
        with pytest.raises(AssertionError):
            check_pin(gate, holds)


def test_the_gate_may_be_closed_only_when_its_entry_criteria_hold(tmp_path):
    missing = gate_may_close(GATE, pin_holds=_kernel_pair_actionable(tmp_path), found=_scan_src())
    if GATE["status"] == "closed":
        assert missing == [], f"{GATE_ID} is closed but its entry criteria do not hold: {missing}"
    else:
        assert GATE["status"] == "open" and missing                     # today: open, and not closable


def test_gate_may_close_self_test():
    found = {"awareness/timeline.py": ["kernel.project"], "x/y.py": ["k.project"]}
    good = {"owner_decision": {"by": "owner", "choice": "kernel_roots", "decided": "2027-01-01"},
            "raw_read_allow": {"awareness/timeline.py": {"choke_point": True, "reads": ["kernel.project"]},
                               "x/y.py": {"reads": ["k.project"], "owner_approved": True}}}
    assert gate_may_close(good, pin_holds=False, found=found) == []
    assert gate_may_close(good, pin_holds=True, found=found)                                 # the pin still holds
    no_owner = dict(good, owner_decision=None)
    assert gate_may_close(no_owner, pin_holds=False, found=found)
    unapproved = copy.deepcopy(good)
    unapproved["raw_read_allow"]["x/y.py"]["owner_approved"] = False
    assert gate_may_close(unapproved, pin_holds=False, found=found)
    assert gate_may_close(good, pin_holds=False, found={**found, "x/y.py": ["k.project_all"]})   # a swapped read
    assert gate_may_close(good, pin_holds=False, found={**found, "z.py": ["p.actionable"]})      # a new file


# --------------------------------------------------------------------------- blocker 2: no new raw kernel read

def test_blocker2_no_raw_kernel_read_in_src_beyond_the_gate_record():
    allow = GATE["raw_read_allow"]
    found = _scan_src()
    unexpected = {f: r for f, r in found.items() if f not in allow or Counter(allow[f]["reads"]) != Counter(r)}
    gone = sorted(set(allow) - set(found))
    assert unexpected == {}, f"raw kernel reads outside {GATE_ID}'s record (exact fingerprints): {unexpected}"
    assert gone == [], f"the gate record lists reads that no longer exist; update it: {gone}"


@pytest.mark.parametrize("code,expected", [
    ("def g(k, p):\n    k.project('a', 'b', now=None)\n    return p.actionable\n", ["k.project", "p.actionable"]),
    ("x = p.kernel_actionable\n", ["p.kernel_actionable"]),
    ("x = getattr(p, 'actionable')\n", ["getattr(p, 'actionable')"]),
    ("from operator import attrgetter\nf = attrgetter('kernel_actionable')\n", ["attrgetter('kernel_actionable')"]),
    ("x = k.project_all(now=n)\n", ["k.project_all"]),
    ("f = k.project\nf('a', 'b')\n", ["k.project"]),
])
def test_blocker2_the_guard_catches_every_shape(tmp_path, code, expected):
    f = tmp_path / "x.py"
    f.write_text(code)
    assert raw_reads(f) == sorted(expected)


# --------------------------------------------------------------------------- blocker 3: no DI enrollment while the gate is open

_REGISTER = {"register_source", "register_sources"}


def _false(v) -> bool:
    return isinstance(v, ast.Constant) and v.value is False


def _enrolls(path: Path) -> list[str]:
    out = []
    tree = ast.parse(path.read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in _REGISTER:              # calls, aliases and references alike
            out.append(f"{path.name}:{node.lineno}: {node.attr}")
        if isinstance(node, ast.Name) and node.id in _REGISTER:
            out.append(f"{path.name}:{node.lineno}: {node.id}")
        if isinstance(node, ast.Dict):
            for k, v in zip(node.keys, node.values):
                if isinstance(k, ast.Constant) and k.value == "di_enrolled" and not _false(v):
                    out.append(f"{path.name}:{node.lineno}: di_enrolled set")
        if isinstance(node, ast.keyword) and node.arg == "di_enrolled" and not _false(node.value):
            out.append(f"{path.name}:{node.value.lineno}: di_enrolled keyword")
        if isinstance(node, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for t in targets:
                named = (isinstance(t, ast.Attribute) and t.attr == "di_enrolled") or (
                    isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Constant) and t.slice.value == "di_enrolled")
                if named and not _false(node.value):
                    out.append(f"{path.name}:{node.lineno}: di_enrolled write")
        if isinstance(node, ast.Call):
            fname = node.func.id if isinstance(node.func, ast.Name) else node.func.attr if isinstance(node.func, ast.Attribute) else None
            if (fname == "setattr" and len(node.args) >= 3 and isinstance(node.args[1], ast.Constant)
                    and node.args[1].value == "di_enrolled" and not _false(node.args[2])):
                out.append(f"{path.name}:{node.lineno}: setattr di_enrolled")
    return out


def test_blocker3_nothing_in_src_enrolls_or_registers_a_source_while_the_gate_is_open():
    if GATE["status"] != "open":
        pytest.fail("gate closed: replace this test with the owner-approved enrollment checks")
    unexpected = [h for h in registration_hits(ROOT) if not exact_r0_registration_ok(h)]
    assert unexpected == []


@pytest.mark.parametrize("code", [
    "def g(k):\n    k.register_source('s', 'd', actor='a')\n",
    "def g(flag):\n    return {'di_enrolled': flag}\n",
    "def g(flag):\n    return dict(di_enrolled=flag)\n",
    "def g(o):\n    o.di_enrolled = True\n",
    "def g(o):\n    setattr(o, 'di_enrolled', True)\n",
    "def g(m):\n    m['di_enrolled'] = True\n",
    "def g(k, s):\n    k.register_sources([s])\n",
    "def g(k):\n    rs = k.register_source\n    rs('s')\n",
])
def test_blocker3_the_enrollment_scan_catches_every_shape(tmp_path, code):
    f = tmp_path / "x.py"
    f.write_text(code)
    assert _enrolls(f)


def test_blocker3_explicit_false_is_not_enrollment(tmp_path):
    f = tmp_path / "x.py"
    f.write_text("def g(o, m):\n    o.di_enrolled = False\n    m['di_enrolled'] = False\n    return {'di_enrolled': False}\n")
    assert _enrolls(f) == []

# --------------------------------------------------------------------------- R0-PR3: repo-wide registration scan (spec 4.3 / R0-TV-22)

_R0_SOURCE = "r0.ha_tv_readonly"
_R0_RESOURCE = "tv_media"
_R0_PROPERTY = "media_state"
_SKIP_PARTS = {"tests", ".git", "__pycache__", "kernel"}


def _iter_repo_python(repo: Path):
    """Widen the M1 src-only scan to tools/ and repo-root scripts.  Historical experiment
    scenes under docs/ are out of scope (they predate R0 and are not live registration)."""
    candidates = list((repo / "src").rglob("*.py")) + list((repo / "tools").rglob("*.py")) + list(repo.glob("*.py"))
    for path in sorted(set(candidates)):
        rel = path.relative_to(repo).as_posix()
        if rel.startswith("src/guppi/kernel/") or "/__pycache__/" in rel:
            continue
        yield path, rel


def registration_hits(repo: Path) -> list[str]:
    """``rel:lineno: name`` for every register_source-like use outside tests/ (kernel API excluded)."""
    hits = []
    for path, rel in _iter_repo_python(repo):
        for item in _enrolls(path):
            # _enrolls prefixes path.name; replace with repo-relative path
            _, rest = item.split(":", 1)
            hits.append(f"{rel}:{rest}")
    return hits


def is_exact_r0_exception_source(path: Path) -> bool:
    """True when every register_source call in the file uses the literal source id ``r0.ha_tv_readonly``."""
    tree = ast.parse(path.read_text(), filename=str(path))
    calls = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        name = fn.id if isinstance(fn, ast.Name) else fn.attr if isinstance(fn, ast.Attribute) else None
        if name not in _REGISTER:
            continue
        calls.append(node)
    if not calls:
        return False
    text = path.read_text()
    return all(
        (node.args and isinstance(node.args[0], ast.Constant) and node.args[0].value == _R0_SOURCE)
        or ("SOURCE_ID" in ast.unparse(node) and _R0_SOURCE in text and _R0_RESOURCE in text and _R0_PROPERTY in text)
        for node in calls
    ) and _R0_SOURCE in text and _R0_RESOURCE in text and _R0_PROPERTY in text


def allowed_registration(path: Path, *, under_tools: bool = False) -> bool:
    if under_tools:
        return False
    return is_exact_r0_exception_source(path)


def exact_r0_registration_ok(hit: str, repo: Path = ROOT) -> bool:
    """A scan hit is allowed only in src/guppi/r0/ (never tools/) and only for the exact exception source."""
    rel = hit.split(":")[0]
    if rel.startswith("tools/") or "/tools/" in rel:
        return False
    if not rel.startswith("src/guppi/r0/"):
        return False
    path = repo / rel
    return path.is_file() and is_exact_r0_exception_source(path)

