"""DI-1 / M1 (offline awareness), PR 3: Bedrock's PR #21 containment conditions (critique.md, "Kernel containment") and ADV-41,
44, 49, 51.  One choke point (`timeline.observe`) is the only M1 caller of `kernel.project`; it recomputes actionable as kernel
actionable AND at least 2 distinct recognition-verified device roots; an unknown root means not actionable.  Written before the
change (red first)."""
from __future__ import annotations

import ast
import copy
from pathlib import Path

import m1_world as w
from guppi.awareness import timeline as tl
from guppi.kernel import ConformanceCase, ExpectedObservation, SourceMapping, Status, TargetSpec
from guppi.sources.sim_ha_snapshot import SCHEMA_VERSION
from m1_scenes import DEVICES, ENTITY_DEVICE, after, run, snap, st

AWARENESS = Path(__file__).resolve().parents[2] / "src" / "guppi" / "awareness"
T0 = w.T0
FRESH = after(T0, -5)
POWER, LAMP = ("tv_a", "power"), ("lamp_c", "power")


def last(t, target):
    return t.points[target][-1]


# --------------------------------------------------------------------------- ADV-51: the static guard

def _offences(path: Path) -> list[str]:
    tree = ast.parse(path.read_text())
    out = []
    observe = next((n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "observe"), None)
    inside = {id(n) for n in ast.walk(observe)} if observe is not None and path.name == "timeline.py" else set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr == "project" and id(node) not in inside:
            out.append(f"{path.name}:{node.lineno}: .project outside timeline.observe")
        if path.name == "timeline.py":
            continue
        if isinstance(node, ast.Attribute) and node.attr in _RAW:
            out.append(f"{path.name}:{node.lineno}: .{node.attr} outside the choke-point module")
        if isinstance(node, ast.Constant) and node.value in _RAW | {"project"}:      # getattr / attrgetter / __dict__ lookups
            out.append(f"{path.name}:{node.lineno}: {node.value!r} named outside the choke-point module")
        if isinstance(node, ast.Attribute) and node.attr == "__dict__" or isinstance(node, ast.Name) and node.id in _DUMP:
            out.append(f"{path.name}:{node.lineno}: whole-object dump outside the choke-point module")
        if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("guppi.kernel"):
            out.extend(f"{path.name}:{node.lineno}: imports {a.name} from the kernel" for a in node.names if a.name not in _KERNEL_OK)
    return out


_RAW = {"actionable", "kernel_actionable", "project_all"}
_DUMP = {"asdict", "astuple", "vars", "attrgetter"}
_KERNEL_OK = {"Status", "Reason", "PropertyType", "ValueKind"}


def test_adv51_only_the_choke_point_projects_or_reads_actionable():
    files = sorted(AWARENESS.glob("*.py"))
    assert any(p.name == "timeline.py" for p in files)
    assert [o for p in files for o in _offences(p)] == []


def test_adv51_the_guard_catches_indirect_reads(tmp_path):
    """Checker pass: the first guard missed all six of these (written after that pass)."""
    bad = tmp_path / "explain.py"
    for src in ("def f(p):\n    return getattr(p, 'actionable')\n", "def f(k):\n    return getattr(k, 'project')('a', 'b')\n",
                "from operator import attrgetter\ndef f(p):\n    return attrgetter('x')(p)\n",
                "def f(p):\n    return p.__dict__['x']\n", "from dataclasses import asdict\ndef f(p):\n    return asdict(p)\n",
                "from guppi.kernel import EvidenceKernel\n"):
        bad.write_text(src)
        assert _offences(bad), src


def test_adv51_the_guard_catches_a_violation(tmp_path):
    bad = tmp_path / "explain.py"
    bad.write_text("def f(k, p):\n    k.project('a', 'b', now=None)\n    return p.actionable\n")
    assert len(_offences(bad)) == 2


# --------------------------------------------------------------------------- root-based actionable

def test_a_single_root_answer_is_never_actionable_even_when_the_kernel_says_so(tmp_path):
    _, _, t = run(tmp_path, [(T0, snap([st("binary_sensor.plug_b_load", "on", FRESH)]))])
    p = last(t, POWER)
    assert p.status is Status.KNOWN and p.kernel_actionable is True and p.actionable is False and p.independent_roots == 1


def test_adv44_the_shipped_lamp_pair_is_one_root_and_not_actionable(tmp_path):
    _, _, t = run(tmp_path, [(T0, snap([st("light.lamp_c", "on", FRESH)])),
                             (after(T0, 1), snap([st("light.lamp_c", "on", after(T0, -4), assumed=True)], sid="s2"))])
    p = last(t, LAMP)
    assert p.agreeing_sources == 2 and p.kernel_actionable is True
    assert p.roots == ("dev_lamp_c",) and p.same_root_only and p.actionable is False


def test_roots_come_from_recognition_not_from_the_caller(tmp_path):
    world, steps, _ = run(tmp_path, [(T0, snap([st("binary_sensor.tv_a_power", "on", FRESH), st("binary_sensor.plug_b_load", "on", FRESH)]))])
    lying = {"sim.binary_sensor.tv_a_power": "dev_x", "sim.binary_sensor.plug_b_load": "dev_y"}
    p = tl.timeline(world.kernel, steps, [POWER], lying).points[POWER][-1]
    assert p.actionable is False and "?" in p.roots                  # caller roots that recognition did not verify are unknown


# --------------------------------------------------------------------------- ADV-41: one device under two manifest ids

def _split_manifest():
    m = w.load_manifest()
    m["sources"] = [s for s in m["sources"] if s["target"]["resource"] != "tv_a" or s["target"]["property"] != "power"]
    for eid, dev in (("binary_sensor.tv_a_power", "dev_tv_a"), ("switch.tv_a_power", "dev_tv_a2")):
        m["sources"].append({"source_id": f"sim.{eid}", "entity_id": eid, "device_id": dev, "assumed": False,
                             "target": {"resource": "tv_a", "property": "power", "ttl": 120, "basis": "measured"},
                             "simulated_owner": True, "di_enrolled": False})
    return m


def test_adv41_a_manifest_that_invents_a_second_device_id_is_caught_at_replay(tmp_path):
    w.check_manifest(_split_manifest())                               # the manifest alone cannot see the lie
    ents = [*({"entity_id": e, "device_id": d, "platform": "x"} for e, d in ENTITY_DEVICE.items()),
            {"entity_id": "switch.tv_a_power", "device_id": "dev_tv_a", "platform": "x"}]
    _, steps, t = run(tmp_path, [(T0, snap([st("binary_sensor.tv_a_power", "on", FRESH), st("switch.tv_a_power", "on", FRESH)],
                                           entities=ents))], manifest=_split_manifest())
    assert ("switch.tv_a_power", "DEVICE_MISMATCH") in steps[0].skipped
    p = last(t, POWER)
    assert p.agreeing_sources == 1 and p.actionable is False


def test_adv41_a_snapshot_that_also_invents_the_second_device_is_quarantined(tmp_path):
    twin = dict(copy.deepcopy(DEVICES["dev_tv_a"]), id="dev_tv_a2", config_entry="ce_twin")
    ents = [*({"entity_id": e, "device_id": d, "platform": "x"} for e, d in ENTITY_DEVICE.items()),
            {"entity_id": "switch.tv_a_power", "device_id": "dev_tv_a2", "platform": "x"}]
    _, steps, t = run(tmp_path, [(T0, snap([st("binary_sensor.tv_a_power", "on", FRESH), st("switch.tv_a_power", "on", FRESH)],
                                           devices=[*DEVICES.values(), twin], entities=ents))], manifest=_split_manifest())
    reasons = dict(steps[0].skipped)
    assert "IDENTITY_SHARED" in reasons["switch.tv_a_power"] and "IDENTITY_SHARED" in reasons["binary_sensor.tv_a_power"]
    assert last(t, POWER).status is Status.UNKNOWN and last(t, POWER).actionable is False


# --------------------------------------------------------------------------- ADV-49: a source registered outside the manifest

def test_adv49_a_source_added_after_build_never_makes_an_answer_actionable(tmp_path):
    world, steps, _ = run(tmp_path, [(T0, snap([st("binary_sensor.plug_b_load", "on", FRESH)]))])
    k = world.kernel
    k.register_source("sim.rogue", "registered outside the manifest", actor="someone")
    adapter_ref = next(iter({e["body"]["mapping"]["adapter_ref"] for e in k.events("mapping_proposed")
                             if e["source_id"] == "sim.binary_sensor.plug_b_load"}))
    mid = k.propose_mapping(SourceMapping("sim.rogue", SCHEMA_VERSION, adapter_ref, {POWER: TargetSpec({}, ttl_seconds=120, basis="measured")}),
                            actor="someone")
    k.approve_mapping(mid, actor="someone", rationale="rogue", cases=[ConformanceCase(
        w.report("binary_sensor.plug_b_load", v, w.T_CONF), w.T_CONF, (ExpectedObservation(*POWER, v, w.T_CONF),), provenance="rogue")
        for v in ("on", "off")])
    k.ingest("sim.rogue", w.report("binary_sensor.plug_b_load", "on", FRESH))
    p = tl.observe(k, *POWER, now=T0, roots={"sim.binary_sensor.plug_b_load": "dev_plug_b", "sim.rogue": "dev_rogue"}, steps=steps)
    assert p.agreeing_sources == 2 and p.kernel_actionable is True and "?" in p.roots and p.actionable is False
