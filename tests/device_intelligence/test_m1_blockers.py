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
_DYNAMIC_REGISTER = {"getattr", "attrgetter", "methodcaller"}
_R0_CANON = {"SOURCE_ID": "r0.ha_tv_readonly", "RESOURCE": "tv_media", "PROPERTY": "media_state"}


def _const_string(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = _const_string(node.left), _const_string(node.right)
        if left is not None and right is not None:
            return left + right
    return None


def _dynamic_register_name(node, fname):
    """The name getattr/attrgetter/methodcaller is asked to produce, or None if it is not a literal/concat."""
    if fname == "getattr" and len(node.args) >= 2:
        return _const_string(node.args[1])
    if fname in {"attrgetter", "methodcaller"} and node.args:
        return _const_string(node.args[0])
    return None


def _bound_names(tree) -> dict:
    """Module-level assignments and imports of SOURCE_ID / RESOURCE / PROPERTY."""
    out = {}
    for node in tree.body:
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                name = alias.asname or alias.name
                if alias.name in _R0_CANON:
                    out[name] = _R0_CANON[alias.name]
        if isinstance(node, ast.Assign):
            value = node.value.value if isinstance(node.value, ast.Constant) else None
            for target in node.targets:
                if isinstance(target, ast.Name) and value is not None:
                    out[target.id] = value
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and isinstance(node.value, ast.Constant):
            out[node.target.id] = node.value.value
    return out


def _resolve(node, bound):
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        return bound.get(node.id)
    return None


def _call_func_name(node):
    fn = node.func
    if isinstance(fn, ast.Name):
        return fn.id
    if isinstance(fn, ast.Attribute):
        return fn.attr
    return None


def _source_mapping_names(tree) -> set[str]:
    """The names in this file that mean SourceMapping, including import aliases."""
    names = {"SourceMapping"}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name == "SourceMapping":
                    names.add(alias.asname or alias.name)
        if isinstance(node, ast.Assign):
            if isinstance(node.value, ast.Name) and node.value.id in names:
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        names.add(target.id)
    return names


def _assigned_dicts(tree) -> dict:
    """Name -> Dict AST for mapping tables held in a variable."""
    out = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Dict):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    out[target.id] = node.value
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and isinstance(node.value, ast.Dict):
            out[node.target.id] = node.value
    return out


def _as_dict(node, assigned):
    if isinstance(node, ast.Dict):
        return node
    if isinstance(node, ast.Name):
        return assigned.get(node.id)
    return None


def _mapping_targets_ok(tree, bound) -> bool:
    """Every SourceMapping target table may only name (tv_media, media_state).

    The table may be a literal dict or a name bound to a dict in the same file.
    SourceMapping imported under an alias still counts.
    """
    mapping_names = _source_mapping_names(tree)
    assigned = _assigned_dicts(tree)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or _call_func_name(node) not in mapping_names:
            continue
        tables = []
        if len(node.args) >= 4:
            tables.append(node.args[3])
        for kw in node.keywords:
            if kw.arg in (None, "targets") or kw.arg is not None:
                tables.append(kw.value)
        for table in tables:
            table = _as_dict(table, assigned)
            if not isinstance(table, ast.Dict):
                continue
            for key in table.keys:
                if not (isinstance(key, (ast.Tuple, ast.List)) and len(key.elts) == 2):
                    continue
                pair = (_resolve(key.elts[0], bound), _resolve(key.elts[1], bound))
                if pair != (_R0_RESOURCE, _R0_PROPERTY):
                    return False
    return True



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
            if fname in _DYNAMIC_REGISTER:
                target = _dynamic_register_name(node, fname)
                if target is None or target in _REGISTER or (isinstance(target, str) and "register_source" in target):
                    out.append(f"{path.name}:{node.lineno}: {fname} register_source")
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
_SKIP_PARTS = {"tests", ".git", "__pycache__"}

# Only these files may reference the reserved names, in any form.  A new file
# under src/guppi/kernel/ is not on the list and will fail CI.
_RESERVED_NAMES = {
    "SourceMapping", "SOURCE_ID", "register_source", "register_sources",
    "__dict__", "__getattribute__", "eval", "exec",
    # Bedrock re-check 4: the mapping governance writes are reserved too.
    "propose_mapping", "approve_mapping",
}
_FROZEN_KERNEL_LIST = (
    "src/guppi/kernel/__init__.py",
    "src/guppi/kernel/contract.py",
    "src/guppi/kernel/interpret.py",
    "src/guppi/kernel/kernel.py",
    "src/guppi/kernel/project.py",
    "src/guppi/kernel/store.py",
)
# Within an allowed file, these names may appear only inside the named top-level
# function or assignment (Bedrock re-check 4: no second propose/approve path in adapter.py).
_SCOPED_ALLOW = {
    ("src/guppi/r0/adapter.py", "propose_mapping"): {"_ensure_registered", "_register_exact"},
    ("src/guppi/r0/adapter.py", "approve_mapping"): {"_ensure_registered", "_register_exact"},
}
_NAME_ALLOW = {
    "SourceMapping": {
        "src/guppi/kernel/__init__.py",
        "src/guppi/kernel/contract.py",
        "src/guppi/kernel/interpret.py",
        "src/guppi/kernel/kernel.py",
        "src/guppi/r0/adapter.py",
        "src/guppi/sources/compressor_monitor.py",
        "src/guppi/sources/reference_meter.py",
    },
    "SOURCE_ID": {
        "src/guppi/r0/adapter.py",
        "src/guppi/r0/exception_check.py",
        "src/guppi/sources/compressor_monitor.py",
        "tools/r0_gate_exception.py",
    },
    "register_source": {
        "src/guppi/kernel/kernel.py",
        "src/guppi/r0/adapter.py",
    },
    "register_sources": set(),
    # adapter.py only inside _ensure_registered and _register_exact (see _SCOPED_ALLOW)
    "propose_mapping": set(_FROZEN_KERNEL_LIST) | {"src/guppi/r0/adapter.py"},
    "approve_mapping": set(_FROZEN_KERNEL_LIST) | {"src/guppi/r0/adapter.py"},
    "__dict__": {
        "src/guppi/everyday/state.py",
        "src/guppi/kernel/interpret.py",
    },
    "__getattribute__": set(),
    "eval": set(),
    "exec": set(),
}
# The frozen kernel's own getattr(variable) uses are not enrollment.  A new file
# under src/guppi/kernel/ is scanned in full and is not on this list.
# Dynamic lookups that can reach a reserved name without spelling it (Bedrock re-check 3, r3e/r3f).
# Fail closed: any use outside this allow-list fails CI, in src/, tools/ and repo-root scripts alike.
_DYNAMIC_LOOKUP_ALLOW = {
    "vars": {"src/guppi/corroboration/independence.py", "src/guppi/kernel/interpret.py"},
    "globals": set(),
    "locals": set(),
    "__import__": set(),
    "importlib": set(),
    "__builtins__": set(),
    "builtins": set(),
    "compile": {"src/guppi/kernel/interpret.py"},   # the builtin; re.compile (an attribute) is not this
    # Bedrock re-check 4 r4e/r4h (static leftovers; the runtime guard is what stops them)
    "getmembers": set(),
    "__replace__": set(),
    "__setattr__": {"src/guppi/kernel/contract.py", "src/guppi/eligibility/contract.py"},
    # getattr/setattr/chr passed around as values (an alias or map(chr, ...)), and type(x)(...)
    "getattr-alias": set(),
    "setattr-alias": set(),
    "chr-alias": set(),
    "type-call": set(),
    "replace-targets": set(),   # replace(x, targets=...) or replace(x, **...)
}
_FROZEN_KERNEL = {
    "src/guppi/kernel/__init__.py",
    "src/guppi/kernel/contract.py",
    "src/guppi/kernel/interpret.py",
    "src/guppi/kernel/kernel.py",
    "src/guppi/kernel/project.py",
    "src/guppi/kernel/store.py",
}


def _iter_repo_python(repo: Path):
    """Widen the M1 src-only scan to tools/, repo-root scripts, and kernel/.

    Historical experiment scenes under docs/ are out of scope (they predate R0
    and are not live registration).  tests/ are skipped.  New kernel files are
    scanned; only the frozen kernel files on the allow-list may use reserved names.
    """
    candidates = list((repo / "src").rglob("*.py")) + list((repo / "tools").rglob("*.py")) + list(repo.glob("*.py"))
    for path in sorted(set(candidates)):
        rel = path.relative_to(repo).as_posix()
        if "/__pycache__/" in rel or "/tests/" in rel or rel.startswith("tests/"):
            continue
        yield path, rel


def _joined_strings(node):
    """If node is a constant or a concatenation of constants, the joined text."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = _joined_strings(node.left), _joined_strings(node.right)
        if left is not None and right is not None:
            return left + right
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "join"
            and isinstance(node.func.value, ast.Constant) and isinstance(node.func.value.value, str)
            and len(node.args) == 1 and not node.keywords and isinstance(node.args[0], (ast.List, ast.Tuple))):
        parts = [_joined_strings(e) for e in node.args[0].elts]
        if all(isinstance(part, str) for part in parts):
            return node.func.value.value.join(parts)
        return None
    if isinstance(node, ast.JoinedStr):  # f-string of constants only
        parts = []
        for v in node.values:
            if isinstance(v, ast.Constant) and isinstance(v.value, str):
                parts.append(v.value)
            else:
                return None
        return "".join(parts)
    return None


def _reserved_mentions(path: Path, rel: str) -> list[str]:
    """Hits for reserved names used outside the allow-list, in any form."""
    try:
        tree = ast.parse(path.read_text(), filename=str(path))
    except (SyntaxError, UnicodeDecodeError):
        return []
    hits = []
    scopes = {}
    for top in tree.body:
        names = []
        if isinstance(top, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names = [top.name]
        elif isinstance(top, ast.Assign):
            names = [t.id for t in top.targets if isinstance(t, ast.Name)]
        for n in names:
            scopes.setdefault(n, []).append((top.lineno, getattr(top, "end_lineno", top.lineno)))

    def _hit(lineno, name):
        allowed = _NAME_ALLOW.get(name, set())
        if rel not in allowed:
            hits.append(f"{rel}:{lineno}: {name}")
            return
        scoped = _SCOPED_ALLOW.get((rel, name))
        if scoped is not None and not any(lo <= lineno <= hi for n in scoped for lo, hi in scopes.get(n, ())):
            hits.append(f"{rel}:{lineno}: {name}")

    def _check_string(lineno, text):
        if not text:
            return
        # Only registration names in strings: "evaluate"/"execute"/"__dict__" in
        # comments and mutation fixtures are not bypasses.
        for name in ("register_source", "register_sources", "SourceMapping", "SOURCE_ID", "propose_mapping", "approve_mapping"):
            if name in text:
                _hit(lineno, name)

    def _dyn(lineno, name):
        if rel not in _DYNAMIC_LOOKUP_ALLOW.get(name, set()):
            hits.append(f"{rel}:{lineno}: {name}")

    # importlib.metadata (package versions) is the one importlib use that cannot import code by name.
    called_names = {id(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
    metadata_only = {id(n.value) for n in ast.walk(tree)
                     if isinstance(n, ast.Attribute) and n.attr == "metadata" and isinstance(n.value, ast.Name)}
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id in _DYNAMIC_LOOKUP_ALLOW and id(node) not in metadata_only:
            _dyn(node.lineno, node.id)
        if (isinstance(node, ast.alias) and node.name.split(".")[0] in _DYNAMIC_LOOKUP_ALLOW
                and not (node.name == "importlib.metadata" and node.asname is None)):
            _dyn(node.lineno, node.name.split(".")[0])
        if (isinstance(node, ast.Attribute) and node.attr in _DYNAMIC_LOOKUP_ALLOW and node.attr != "compile"):
            _dyn(node.lineno, node.attr)
        if isinstance(node, ast.Name) and node.id in ("getattr", "setattr", "chr") and id(node) not in called_names:
            _dyn(node.lineno, node.id + "-alias")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Call) and _call_func_name(node.func) == "type":
            _dyn(node.lineno, "type-call")
        if (isinstance(node, ast.Call) and _call_func_name(node) in ("replace", "__replace__")
                and any(k.arg is None or k.arg == "targets" for k in node.keywords)):
            _dyn(node.lineno, "replace-targets")
        if isinstance(node, ast.Name) and node.id in _RESERVED_NAMES:
            _hit(node.lineno, node.id)
        if isinstance(node, ast.Attribute) and node.attr in _RESERVED_NAMES:
            _hit(node.lineno, node.attr)
        if isinstance(node, ast.alias) and node.name in _RESERVED_NAMES:
            _hit(node.lineno, node.name)
        if isinstance(node, ast.arg) and node.arg in _RESERVED_NAMES:
            _hit(node.lineno, node.arg)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name in _RESERVED_NAMES:
            _hit(node.lineno, node.name)
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            _check_string(node.lineno, node.value)
        joined = _joined_strings(node)
        if joined and not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
            _check_string(getattr(node, "lineno", 0) or 0, joined)
        if isinstance(node, ast.Call):
            fname = _call_func_name(node)
            if fname in {"eval", "exec"}:
                _hit(node.lineno, fname)
    return hits


def registration_hits(repo: Path) -> list[str]:
    """``rel:lineno: name`` for every register_source-like use and reserved-name leak."""
    hits = []
    for path, rel in _iter_repo_python(repo):
        if not (rel.startswith("src/guppi/kernel/") and rel in _FROZEN_KERNEL):
            for item in _enrolls(path):
                # _enrolls prefixes path.name; replace with repo-relative path
                _, rest = item.split(":", 1)
                hits.append(f"{rel}:{rest}")
        hits.extend(_reserved_mentions(path, rel))
    # Stable unique order
    seen = set()
    out = []
    for h in hits:
        if h not in seen:
            seen.add(h)
            out.append(h)
    return out


def _all_source_id_bindings(tree) -> dict:
    """Module-level, function-local, and default-argument bindings of SOURCE_ID-like names."""
    bound = _bound_names(tree)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for default, arg in zip(reversed(node.args.defaults), reversed(node.args.args)):
                if isinstance(default, ast.Constant):
                    bound[arg.arg] = default.value
            for stmt in node.body:
                if isinstance(stmt, ast.Assign):
                    value = stmt.value.value if isinstance(stmt.value, ast.Constant) else None
                    for target in stmt.targets:
                        if isinstance(target, ast.Name) and value is not None:
                            bound[target.id] = value
                if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name) and isinstance(stmt.value, ast.Constant):
                    bound[stmt.target.id] = stmt.value.value
    return bound


_PROTECTED = {"SOURCE_ID", "RESOURCE", "PROPERTY", "SourceMapping", "TargetSpec"}
_PROTECTED_FROM = {
    "SOURCE_ID": {(1, "exception_check"), (0, "guppi.r0.exception_check")},
    "RESOURCE": {(1, "exception_check"), (0, "guppi.r0.exception_check")},
    "PROPERTY": {(1, "exception_check"), (0, "guppi.r0.exception_check")},
    "SourceMapping": {(0, "guppi.kernel")},
    "TargetSpec": {(0, "guppi.kernel")},
}
_NEVER_IN_REGISTRATION_FILE = {"vars", "globals", "locals", "__import__", "importlib", "eval", "exec", "compile",
                               "setattr", "delattr", "__dict__", "__getattribute__", "__builtins__", "builtins"}
_NO_DYNAMIC_CALL = {"getattr", "attrgetter", "methodcaller", "dict", "join", "format", "format_map"} | _NEVER_IN_REGISTRATION_FILE
_MAPPING_KEYWORDS = {"source_id", "schema_version", "adapter_ref", "targets", "max_delivery_delay_seconds"}


def _bound_name_nodes(tree):
    """Every (lineno, name) this file binds, by any syntax."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            yield node.lineno, node.id
        elif isinstance(node, ast.arg):
            yield node.lineno, node.arg
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            yield node.lineno, node.name
        elif isinstance(node, ast.ExceptHandler) and node.name:
            yield node.lineno, node.name
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            for name in node.names:
                yield node.lineno, name
        elif isinstance(node, (ast.MatchAs, ast.MatchStar)) and node.name:
            yield node.lineno, node.name
        elif isinstance(node, ast.MatchMapping) and node.rest:
            yield node.lineno, node.rest


def _dynamic_call(node) -> str | None:
    if not isinstance(node, ast.Call):
        return None
    name = _call_func_name(node)
    return name if name in _NO_DYNAMIC_CALL else None


def _strict_registration_problems(tree) -> list[str]:
    """Fail-closed allow-list of syntax for the one file that may register the R0 source (Bedrock re-check 3).

    Anything not on the list fails, instead of naming bypass shapes one by one:
    - SOURCE_ID, RESOURCE, PROPERTY, SourceMapping and TargetSpec are bound exactly once, by the plain import
      from exception_check / guppi.kernel, and never written, re-imported or shadowed anywhere (any block).
    - SourceMapping is only ever called directly.  Its call takes no *args or **kwargs, and its target table is
      a literal dict with no ** unpack whose keys are literal 2-tuples of string constants or the imported
      RESOURCE / PROPERTY names, naming exactly (tv_media, media_state).
    - register_source takes the imported SOURCE_ID name (or the exact literal) and no *args or **kwargs.
    - Inside a SourceMapping or register_source call: no getattr, vars, __import__, dict(), join, format.
    - Nowhere in the file: vars, globals, locals, __import__, importlib, eval, exec, compile, setattr, a
      .targets attribute, or a targets= keyword outside SourceMapping.
    """
    problems = []
    imported = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                bound = alias.asname or alias.name.split(".")[0]
                if bound in _PROTECTED or alias.name in _PROTECTED:
                    origin = (node.level, node.module) if isinstance(node, ast.ImportFrom) else None
                    ok = (isinstance(node, ast.ImportFrom) and alias.asname is None and alias.name in _PROTECTED
                          and origin in _PROTECTED_FROM[alias.name] and bound not in imported and node in tree.body)
                    if not ok:
                        problems.append(f"{node.lineno}: import binds {bound}")
                    else:
                        imported[bound] = node.lineno
    for lineno, name in _bound_name_nodes(tree):
        if name in _PROTECTED:
            problems.append(f"{lineno}: {name} is rebound")
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id in _NEVER_IN_REGISTRATION_FILE:
            problems.append(f"{node.lineno}: {node.id}")
        if isinstance(node, ast.Attribute) and node.attr in (_NEVER_IN_REGISTRATION_FILE | {"targets", "SourceMapping"}):
            problems.append(f"{node.lineno}: .{node.attr}")
    mapping_calls = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "SourceMapping":
            mapping_calls.add(id(node.func))
            problems.extend(_mapping_call_problems(node))
        if isinstance(node, ast.Call) and _call_func_name(node) in _REGISTER:
            problems.extend(_register_call_problems(node))
        if isinstance(node, ast.Call) and not (isinstance(node.func, ast.Name) and node.func.id == "SourceMapping"):
            for kw in node.keywords:
                if kw.arg == "targets":
                    problems.append(f"{node.lineno}: targets= outside SourceMapping")
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id == "SourceMapping" and isinstance(node.ctx, ast.Load):
            if id(node) not in mapping_calls:
                problems.append(f"{node.lineno}: SourceMapping used other than as a direct call")
    return problems


def _no_dynamic_inside(call) -> list[str]:
    out = []
    for sub in ast.walk(call):
        name = _dynamic_call(sub)
        if name is not None:
            out.append(f"{sub.lineno}: {name}() inside a registration call")
        if isinstance(sub, ast.Starred):
            out.append(f"{sub.lineno}: *args inside a registration call")
        if isinstance(sub, ast.Dict) and any(k is None for k in sub.keys):
            out.append(f"{sub.lineno}: ** unpack inside a registration call")
    return out


def _key_element_ok(node) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node.id in ("RESOURCE", "PROPERTY"):
        return _R0_CANON[node.id]
    return None


def _mapping_call_problems(call) -> list[str]:
    out = _no_dynamic_inside(call)
    line = call.lineno
    if any(kw.arg is None for kw in call.keywords):
        out.append(f"{line}: **kwargs into SourceMapping")
    if any(isinstance(a, ast.Starred) for a in call.args) or len(call.args) > 5:
        out.append(f"{line}: SourceMapping positional arguments")
    for kw in call.keywords:
        if kw.arg is not None and kw.arg not in _MAPPING_KEYWORDS:
            out.append(f"{line}: SourceMapping keyword {kw.arg}")
    first = call.args[0] if call.args else next((kw.value for kw in call.keywords if kw.arg == "source_id"), None)
    if not (isinstance(first, ast.Name) and first.id == "SOURCE_ID") and not (
            isinstance(first, ast.Constant) and first.value == _R0_SOURCE):
        out.append(f"{line}: SourceMapping source is not SOURCE_ID")
    tables = ([call.args[3]] if len(call.args) >= 4 else []) + [kw.value for kw in call.keywords if kw.arg == "targets"]
    if len(tables) != 1:
        out.append(f"{line}: SourceMapping needs exactly one literal target table")
    for table in tables:
        if not isinstance(table, ast.Dict) or not table.keys:
            out.append(f"{line}: target table is not a literal dict")
            continue
        for key in table.keys:
            if key is None:
                out.append(f"{line}: ** unpack in the target table")
                continue
            if not (isinstance(key, ast.Tuple) and len(key.elts) == 2):
                out.append(f"{key.lineno}: target key is not a literal 2-tuple")
                continue
            pair = (_key_element_ok(key.elts[0]), _key_element_ok(key.elts[1]))
            if pair != (_R0_RESOURCE, _R0_PROPERTY):
                out.append(f"{key.lineno}: target key is not (tv_media, media_state)")
    return out


def _register_call_problems(call) -> list[str]:
    out = _no_dynamic_inside(call)
    line = call.lineno
    if any(kw.arg is None for kw in call.keywords) or any(isinstance(a, ast.Starred) for a in call.args):
        out.append(f"{line}: *args/**kwargs into register_source")
    first = call.args[0] if call.args else None
    if not (isinstance(first, ast.Name) and first.id == "SOURCE_ID") and not (
            isinstance(first, ast.Constant) and first.value == _R0_SOURCE):
        out.append(f"{line}: register_source source is not SOURCE_ID")
    return out


def is_exact_r0_exception_source(path: Path) -> bool:
    """True when every register_source call uses the imported SOURCE_ID constant resolved to the exact literal,
    and every mapping targets only (tv_media, media_state).  getattr/attrgetter/methodcaller are never exact."""
    tree = ast.parse(path.read_text(), filename=str(path))
    if _strict_registration_problems(tree):
        return False
    bound = _all_source_id_bindings(tree)
    calls = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        name = fn.id if isinstance(fn, ast.Name) else fn.attr if isinstance(fn, ast.Attribute) else None
        if name in _DYNAMIC_REGISTER:
            target = _dynamic_register_name(node, name)
            if target is None or target in _REGISTER or (isinstance(target, str) and "register_source" in target):
                return False
        if name not in _REGISTER:
            continue
        calls.append(node)
    if not calls:
        return False
    if not _mapping_targets_ok(tree, bound):
        return False
    for node in calls:
        if not node.args:
            return False
        if _resolve(node.args[0], bound) != _R0_SOURCE:
            return False
        # The call must pass the imported/assigned SOURCE_ID name, or the exact literal.
        arg0 = node.args[0]
        if isinstance(arg0, ast.Constant) and arg0.value == _R0_SOURCE:
            continue
        if isinstance(arg0, ast.Name) and arg0.id == "SOURCE_ID" and bound.get("SOURCE_ID") == _R0_SOURCE:
            continue
        return False
    return True


def allowed_registration(path: Path, *, under_tools: bool = False) -> bool:
    if under_tools:
        return False
    return is_exact_r0_exception_source(path)


def exact_r0_registration_ok(hit: str, repo: Path = ROOT) -> bool:
    """A scan hit is allowed only in src/guppi/r0/ (never tools/) and only for the exact exception source."""
    rel = hit.split(":")[0]
    if rel.startswith("tools/") or "/tools/" in rel:
        return False
    # Re-check 4: a propose/approve hit is already outside its allowed scope, and a
    # dynamic-lookup hit is never part of the exact registration; neither is waived.
    if hit.rsplit(":", 1)[-1].strip() in ("propose_mapping", "approve_mapping", *_DYNAMIC_LOOKUP_ALLOW):
        return False
    if not rel.startswith("src/guppi/r0/"):
        return False
    path = repo / rel
    return path.is_file() and is_exact_r0_exception_source(path)

