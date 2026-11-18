"""DI-1 / M1 (offline awareness), PR 2: the simulated governance manifest and harness (critique C1, C2, C4; spec TCL-9; critique
section 5 spike).  Written before m1_world.py."""
from __future__ import annotations

import copy
import json

import pytest

import m1_world as w
from guppi.awareness.recognize import NOT_ENROLLED_NOTE
from guppi.kernel import Status

AT = w.T0


def manifest():
    return w.load_manifest()


def refused(m) -> str:
    with pytest.raises(w.ManifestError) as e:
        w.check_manifest(m)
    return e.value.code


# --------------------------------------------------------------------------- C1 / C4: the manifest is the whole configuration

def test_every_manifest_source_is_simulated_and_not_enrolled():
    m = manifest()
    assert m["sources"] and all(s["simulated_owner"] is True and s["di_enrolled"] is False for s in m["sources"])
    w.check_manifest(m)


def test_after_setup_the_kernel_holds_exactly_the_manifest(tmp_path):
    world = w.build(tmp_path / "k.db", manifest())
    m = manifest()
    assert world.registered_sources() == {s["source_id"] for s in m["sources"]}
    assert world.approved_targets() == {(s["source_id"], s["target"]["resource"], s["target"]["property"]) for s in m["sources"]}
    assert world.registered_resources() == {(r["id"], p) for r in m["resources"] for p in r["properties"]}


def test_every_mapping_carries_the_not_enrolled_note(tmp_path):
    world = w.build(tmp_path / "k.db", manifest())
    for s in manifest()["sources"]:
        assert world.provenance(s["source_id"]) == {"simulated_owner": True, "di_enrolled": False, "note": NOT_ENROLLED_NOTE}
    with pytest.raises(KeyError):
        world.provenance("sim.not.in.manifest")


def test_routes_follow_entity_and_assumed_flag_only(tmp_path):
    world = w.build(tmp_path / "k.db", manifest())
    assert world.route("light.lamp_c", False) == "sim.light.lamp_c"
    assert world.route("light.lamp_c", True) == "sim.light.lamp_c#assumed"
    assert world.route("media_player.tv_a", True) is None            # no assumed mapping declared: unrouted, never re-routed
    assert world.route("sensor.unknown", False) is None


# --------------------------------------------------------------------------- C2: invariants refuse a bad manifest before setup

def test_a_media_player_mapped_to_power_is_refused():
    m = manifest()
    m["sources"][0]["target"] = {"resource": "tv_a", "property": "power", "ttl": 120}
    assert refused(m) == "MEDIA_PLAYER_NOT_MEDIA_STATE"


def test_two_unmarked_sources_from_one_device_on_one_property_are_refused():
    m = manifest()
    extra = copy.deepcopy(m["sources"][1])
    extra.update(source_id="sim.switch.tv_a_power", entity_id="switch.tv_a_power")
    extra["target"].pop("requires_corroboration")
    m["sources"].append(extra)
    assert refused(m) == "SAME_ROOT_UNMARKED"
    for s in (m["sources"][1], m["sources"][-1]):                        # the two dev_tv_a power sources
        s["same_root"] = True
    refused_again = None
    try:
        w.check_manifest(m)
    except w.ManifestError as e:
        refused_again = e.code
    assert refused_again == "SAME_ROOT_WHY_MISSING"                   # a marked pair must say why


@pytest.mark.parametrize("field,value,code", [
    ("di_enrolled", True, "NOT_SIMULATED"), ("simulated_owner", False, "NOT_SIMULATED"), ("simulated_owner", None, "NOT_SIMULATED"),
    ("source_id", "sim.light.other", "SOURCE_ID_MISMATCH"), ("device_id", "", "MISSING_FIELD"), ("assumed", "no", "MISSING_FIELD"),
])
def test_malformed_source_entries_are_refused(field, value, code):
    m = manifest()
    m["sources"][0][field] = value
    assert refused(m) == code


def test_undeclared_targets_duplicates_and_unknown_keys_are_refused():
    m = manifest()
    m["sources"][0]["target"]["property"] = "volume"
    assert refused(m) == "TARGET_UNDECLARED"
    m = manifest()
    m["sources"].append(copy.deepcopy(m["sources"][0]))
    assert refused(m) == "DUPLICATE_SOURCE"
    m = manifest()
    m["sources"][0]["grant"] = "anything"
    assert refused(m) == "UNKNOWN_KEY"
    m = manifest()
    m["sources"][0]["target"]["codes"] = {"on": "playing"}
    assert refused(m) == "UNKNOWN_KEY"                                 # decoding tables are generated, never hand-supplied


def test_build_checks_the_manifest_first(tmp_path):
    m = manifest()
    m["sources"][0]["di_enrolled"] = True
    with pytest.raises(w.ManifestError):
        w.build(tmp_path / "k.db", m)
    assert not (tmp_path / "k.db").exists()


# --------------------------------------------------------------------------- TCL-9 and the critique section 5 spike, through the real kernel

def test_tcl9_cast_playing_is_media_state_only_and_power_stays_unknown(tmp_path):
    world = w.build(tmp_path / "k.db", manifest())
    world.clock.at(AT)
    world.feed("media_player.tv_a", "playing", AT)
    media = world.kernel.project("tv_a", "media_state", now=AT)
    power = world.kernel.project("tv_a", "power", now=AT)
    assert (media.status, media.estimate) == (Status.KNOWN, "playing")
    assert power.status is Status.UNKNOWN and power.supporting == () and not power.actionable


def test_the_cast_source_can_never_write_power(tmp_path):
    world = w.build(tmp_path / "k.db", manifest())
    assert ("sim.media_player.tv_a", "tv_a", "power") not in world.approved_targets()
    for s in manifest()["sources"]:
        if s["entity_id"].startswith("media_player."):
            assert s["target"]["property"] == "media_state"


def _same_root_pair():
    m = manifest()
    m["sources"] = [s for s in m["sources"] if s["target"]["property"] != "power" or s["target"]["resource"] != "tv_a"]
    for eid in ("binary_sensor.tv_a_power", "switch.tv_a_power"):
        m["sources"].append({"source_id": f"sim.{eid}", "entity_id": eid, "device_id": "dev_tv_a", "assumed": False,
                             "target": {"resource": "tv_a", "property": "power", "ttl": 120, "basis": "measured"}, "simulated_owner": True,
                             "di_enrolled": False, "same_root": True, "same_root_why": "spike: two entities of one device"})
    return m


def test_spike_the_kernel_alone_counts_a_same_device_pair_as_agreement(tmp_path):
    """Recorded finding (critique section 5 spike), kernel unchanged: two sources from one device that agree project KNOWN, with
    2 agreeing sources, and actionable.  The kernel cannot see device roots.  So D1 is enforced above it: the manifest refuses an
    unmarked same-root pair (above), and awareness (PR 3/4) must never present a marked pair as independent.  Assertion values were
    filled in after observing the kernel."""
    world = w.build(tmp_path / "k.db", _same_root_pair())
    world.clock.at(AT)
    world.feed("binary_sensor.tv_a_power", "on", AT)
    world.feed("switch.tv_a_power", "on", AT)
    p = world.kernel.project("tv_a", "power", now=AT)
    assert (p.status, p.estimate, p.agreeing_sources) == (Status.KNOWN, "on", 2)
    assert p.actionable is True                                        # the finding: the kernel alone would act on it
    assert world.same_root_groups()[("dev_tv_a", "tv_a", "power")] == frozenset({"sim.binary_sensor.tv_a_power", "sim.switch.tv_a_power"})


def test_the_manifest_file_is_strict_json():
    from guppi.sources._wire import strict_json_loads
    raw = w.MANIFEST.read_bytes()
    assert strict_json_loads(raw) == json.loads(raw)


def test_checker_found_manifest_shapes_are_refused_with_a_code():
    """Found by the PR 2 checker pass (written after the code)."""
    m = manifest()
    m["sources"][0]["entity_id"] = "MEDIA_PLAYER.tv_a"
    m["sources"][0]["source_id"] = "sim.MEDIA_PLAYER.tv_a"
    m["sources"][0]["target"]["property"] = "power"
    assert refused(m) == "MEDIA_PLAYER_NOT_MEDIA_STATE"
    for bad in ("x", None, ["a"]):
        m = manifest()
        m["sources"][0] = bad
        assert refused(m) == "MISSING_FIELD"
        m = manifest()
        m["sources"][0]["target"] = bad
        assert refused(m) == "MISSING_FIELD"
    m = manifest()
    m["grants"] = []
    assert refused(m) == "UNKNOWN_KEY"
