"""DI-1 / M1 (offline awareness), PR 2: fixes from Bedrock's PR #21 red-team (/workspace/pbca/guppi-m1-pr2/RND/critique.md),
cases ADV-42..48, 50, 53..55.  Written before the fixes; each was red first.  Sources are looked up by id, never by position."""
from __future__ import annotations

import ast
import copy
import json
from pathlib import Path

import pytest

import m1_world as w
from guppi.awareness.recognize import NOT_ENROLLED_NOTE
from guppi.kernel import Status
from guppi.kernel.contract import mapping_from_dict

SRC = Path(__file__).resolve().parents[2] / "src" / "guppi"


def src(m, source_id):
    found, = [s for s in m["sources"] if s["source_id"] == source_id]
    return found


def refused(m) -> str:
    with pytest.raises(w.ManifestError) as e:
        w.check_manifest(m)
    return e.value.code


# --------------------------------------------------------------------------- fix 1: basis is required (ADV-42)

def test_every_shipped_target_states_its_basis():
    for s in w.load_manifest()["sources"]:
        assert s["target"]["basis"] in ("measured", "estimated")
        assert (s["target"]["basis"] == "estimated") is s["assumed"]


def test_adv42_a_missing_basis_is_refused_never_measured():
    m = w.load_manifest()
    del src(m, "sim.light.lamp_c#assumed")["target"]["basis"]
    assert refused(m) == "BASIS_MISSING"
    m = w.load_manifest()
    del src(m, "sim.media_player.tv_a")["target"]["basis"]
    assert refused(m) == "BASIS_MISSING"


def test_an_assumed_source_must_be_estimated_and_a_bad_basis_is_refused():
    m = w.load_manifest()
    src(m, "sim.light.lamp_c#assumed")["target"]["basis"] = "measured"
    assert refused(m) == "ASSUMED_NOT_ESTIMATED"
    m = w.load_manifest()
    src(m, "sim.media_player.tv_a")["target"]["basis"] = "guessed"
    assert refused(m) == "BASIS_INVALID"


# --------------------------------------------------------------------------- fix 3: resources and target fields (ADV-45, 46, 50, 54)

@pytest.mark.parametrize("typo", ["Enum", "bool", "string", None, 3])
def test_adv45_a_property_type_typo_is_refused_never_boolean(typo):
    m = w.load_manifest()
    m["resources"][1]["properties"]["power"]["type"] = typo
    assert refused(m) == "PROPERTY_TYPE_UNKNOWN"


def test_adv46_duplicate_resource_ids_are_refused():
    m = w.load_manifest()
    m["resources"].append({"id": "tv_a", "type": "tv", "name": "Other", "properties": {"power": {"type": "boolean", "ttl": 120}}})
    assert refused(m) == "DUPLICATE_RESOURCE"


@pytest.mark.parametrize("mutate,code", [
    (lambda r: r.update(grant=1), "RESOURCE_MALFORMED"),
    (lambda r: r.pop("name"), "RESOURCE_MALFORMED"),
    (lambda r: r.update(id=""), "RESOURCE_MALFORMED"),
    (lambda r: r.update(properties={}), "RESOURCE_MALFORMED"),
    (lambda r: r["properties"]["power"].pop("ttl"), "PROPERTY_MALFORMED"),
    (lambda r: r["properties"]["power"].update(ttl=True), "PROPERTY_MALFORMED"),
    (lambda r: r["properties"]["power"].update(ttl=0), "PROPERTY_MALFORMED"),
    (lambda r: r["properties"]["power"].update(values=["on"]), "PROPERTY_MALFORMED"),
])
def test_malformed_resources_are_refused_with_a_code(mutate, code):
    m = w.load_manifest()
    mutate(m["resources"][1])
    assert refused(m) == code


def test_enum_and_number_properties_need_their_fields():
    m = w.load_manifest()
    del m["resources"][0]["properties"]["media_state"]["values"]
    assert refused(m) == "PROPERTY_MALFORMED"
    m = w.load_manifest()
    del m["resources"][0]["properties"]["draw_w"]["unit"]
    assert refused(m) == "PROPERTY_MALFORMED"


@pytest.mark.parametrize("field,value,code", [
    ("requires_corroboration", "false", "TARGET_FIELD_INVALID"), ("requires_corroboration", 0, "TARGET_FIELD_INVALID"),
    ("ttl", "120", "TARGET_TTL_INVALID"), ("ttl", True, "TARGET_TTL_INVALID"), ("ttl", 0, "TARGET_TTL_INVALID"),
    ("ttl", 121, "TARGET_TTL_INVALID"),
])
def test_adv50_target_fields_are_type_checked(field, value, code):
    m = w.load_manifest()
    src(m, "sim.media_player.tv_a")["target"][field] = value
    assert refused(m) == code


@pytest.mark.parametrize("raw", [b"", b"[]", b"{bad", b'{"a": 1, "a": 2}', b"null"])
def test_adv54_an_unreadable_manifest_is_refused_with_a_code_and_no_kernel(tmp_path, raw):
    p = tmp_path / "m.json"
    p.write_bytes(raw)
    with pytest.raises(w.ManifestError) as e:
        w.build(tmp_path / "k.db", w.load_manifest(p))
    assert e.value.code == "MANIFEST_UNREADABLE" and not (tmp_path / "k.db").exists()


def test_adv54_a_missing_manifest_file_is_refused_with_a_code(tmp_path):
    with pytest.raises(w.ManifestError) as e:
        w.load_manifest(tmp_path / "absent.json")
    assert e.value.code == "MANIFEST_UNREADABLE"


# --------------------------------------------------------------------------- entity ids, reserved names, stale marks (ADV-47, 48, 55)

@pytest.mark.parametrize("eid", [" media_player.tv_a", "media_player\u2024tv_a", "Media_Player.tv_a", "media_player.tv a", "tv_a", ""])
def test_adv47_a_non_strict_entity_id_is_refused(eid):
    m = w.load_manifest()
    s = src(m, "sim.media_player.tv_a")
    s["entity_id"], s["source_id"] = eid, f"sim.{eid}"
    assert refused(m) in ("ENTITY_ID_INVALID", "MISSING_FIELD")


def test_adv48_the_unrouted_name_is_reserved():
    m = w.load_manifest()
    s = src(m, "sim.media_player.tv_a")
    s["entity_id"], s["source_id"] = "sim.unrouted", "sim.sim.unrouted"
    m["sources"].append(dict(copy.deepcopy(s), entity_id="unrouted.x", source_id="sim.unrouted.x"))
    assert refused(m) == "RESERVED_NAME"


def test_adv55_a_same_root_mark_without_a_partner_is_refused():
    m = w.load_manifest()
    m["sources"] = [s for s in m["sources"] if s["source_id"] != "sim.light.lamp_c#assumed"]
    assert refused(m) == "SAME_ROOT_STALE"


def test_adv53_shuffled_sources_build_the_same_kernel(tmp_path):
    m = w.load_manifest()
    shuffled = copy.deepcopy(m)
    shuffled["sources"].reverse()
    assert w.build(tmp_path / "a.db", m).approved_targets() == w.build(tmp_path / "b.db", shuffled).approved_targets()


# --------------------------------------------------------------------------- fix 2: malformed attributes (ADV-43) are in test_m1_adapter_redteam.py

# --------------------------------------------------------------------------- fix 4: C4 is read back from the kernel

def test_c4_the_note_is_read_back_from_the_kernel_ledger(tmp_path):
    world = w.build(tmp_path / "k.db", w.load_manifest())
    for e in world.kernel.events("source_registered"):
        assert NOT_ENROLLED_NOTE in e["body"]["description"]
    approvals = world.kernel.events("mapping_approved")
    assert approvals and all(NOT_ENROLLED_NOTE in e["body"]["rationale"] for e in approvals)
    for s in w.load_manifest()["sources"]:
        assert world.provenance(s["source_id"])["note"] == NOT_ENROLLED_NOTE


def test_c4_provenance_fails_when_the_kernel_lacks_the_note(tmp_path):
    world = w.build(tmp_path / "k.db", w.load_manifest())
    world.kernel.register_source("sim.extra.thing", "registered outside the manifest", actor="someone")
    with pytest.raises(KeyError):
        world.provenance("sim.extra.thing")                            # not in the manifest
    world.manifest = copy.deepcopy(world.manifest)
    world.manifest["sources"].append({"source_id": "sim.extra.thing"})
    with pytest.raises(AssertionError):
        world.provenance("sim.extra.thing")                            # in the (tampered) manifest, but the ledger lacks the note


# --------------------------------------------------------------------------- drift: full target options, not just ids

def test_the_kernel_holds_the_manifest_target_options_exactly(tmp_path):
    world = w.build(tmp_path / "k.db", w.load_manifest())
    proposed = {e["source_id"]: mapping_from_dict(e["body"]["mapping"]) for e in world.kernel.events("mapping_proposed")}
    for s in w.load_manifest()["sources"]:
        t = s["target"]
        spec, = proposed[s["source_id"]].targets.values()
        assert (spec.ttl_seconds, spec.basis.value, spec.requires_corroboration) == (t["ttl"], t["basis"], t.get("requires_corroboration", False))


# --------------------------------------------------------------------------- fix 5: the shipped lamp_c pair through the real kernel (ADV-44)

def test_adv44_the_shipped_lamp_pair_through_the_real_kernel(tmp_path):
    """Recorded verbatim (assertion values filled in after observing the kernel).  Awareness (PR 3) treats the pair as one root."""
    world = w.build(tmp_path / "k.db", w.load_manifest())
    world.clock.at(w.T0)
    world.feed("light.lamp_c", "on", w.T0)
    world.feed("light.lamp_c", "on", w.T0, assumed=True)
    p = world.kernel.project("lamp_c", "power", now=w.T0)
    assert RECORDED_LAMP_PAIR == (p.status, p.estimate, p.agreeing_sources, p.actionable, tuple(r.value for r in p.uncertainties))


# Observed 2026-11-18 (kernel unchanged), verbatim from StateProjection: status=KNOWN, estimate=True, agreeing_sources=2,
# supporting=(1, 2), uncertainties=(), actionable=True.  The hub's assumed report counts as a second agreeing source beside the
# measured one from the same entity.  Finding: the kernel alone would act on it.  PR 3's choke point recomputes it as one root.
RECORDED_LAMP_PAIR = (Status.KNOWN, True, 2, True, ())


# --------------------------------------------------------------------------- fix 6: C3 evidence

def test_c3_nothing_under_src_imports_the_harness():
    offenders = []
    for path in SRC.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or ""] + [a.name for a in node.names]
            else:
                continue
            if any("m1_world" in n.split(".") for n in names):
                offenders.append(str(path.relative_to(SRC)))
    assert offenders == []


def test_c3_the_pr1_guard_covers_the_adapter():
    import test_m1_static_guard as g
    assert g.ADAPTER == SRC / "sources" / "sim_ha_snapshot.py" and g.ADAPTER.exists()
    assert ("sources/sim_ha_snapshot.py", g.ADAPTER) in g._files()
    assert g.surface_problems(g.ADAPTER.read_text(), "sources/sim_ha_snapshot.py") == []
    assert g.surface_problems("import m1_world\n", "sources/sim_ha_snapshot.py")      # the guard would catch it


def test_the_manifest_json_round_trips():
    raw = w.MANIFEST.read_bytes()
    assert json.loads(raw) == w.load_manifest()
