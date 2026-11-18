"""DI-1 / M1 (offline awareness), PR 2: the snapshot entity adapter `guppi.sources.sim_ha_snapshot` (spec section 5).
It is in PR 2, not PR 3, because approving a mapping needs an installed adapter (disclosed in the PR).  Written before the code."""
from __future__ import annotations

import json
from fractions import Fraction

import pytest

from guppi.sources.sim_ha_snapshot import SCHEMA_VERSION, SnapshotEntityAdapter

AT = "2026-11-01T20:09:00+00:00"


def doc(entity_id="media_player.tv_a", state="playing", at=AT, **attributes):
    d = {"entity_id": entity_id, "attributes": {"assumed_state": False, **attributes}, "last_reported": at}
    if state is not None:
        d["state"] = state
    return json.dumps(d).encode()


def cast_adapter(**kw):
    return SnapshotEntityAdapter(entity_id="media_player.tv_a", emits={("tv_a", "media_state"): ("text", None)}, **kw)


def test_a_cast_report_yields_only_the_media_state_it_is_mapped_to():
    p = cast_adapter().parse(doc(state="on"))                       # even 'on' is not read as power: there is no built-in power rule
    assert [(c.resource_id, c.property, c.value) for c in p.claims] == [("tv_a", "media_state", "on")]
    assert p.claims[0].observed_at_raw == AT and p.claims[0].observed_at.utcoffset() is not None


def test_boolean_and_number_targets_are_read_exactly():
    lamp = SnapshotEntityAdapter(entity_id="light.lamp_c", emits={("lamp_c", "power"): ("boolean", None)})
    assert [c.value for c in lamp.parse(doc("light.lamp_c", "on")).claims] == [True]
    assert [c.value for c in lamp.parse(doc("light.lamp_c", "off")).claims] == [False]
    assert [c.value for c in lamp.parse(doc("light.lamp_c", "dim")).claims] == ["dim"]      # left for the kernel to refuse
    plug = SnapshotEntityAdapter(entity_id="sensor.plug_b_power", emits={("tv_a", "draw_w"): ("number", "W")})
    c, = plug.parse(doc("sensor.plug_b_power", "61.5")).claims
    assert (c.value, c.unit) == (Fraction(123, 2), "W")
    for bad in ("1e3", "nan", "inf", " 5", "0x10", "", "12,5"):
        assert plug.parse(doc("sensor.plug_b_power", bad)).claims[0].value == bad                # never a guessed number


def test_no_state_means_no_claims():
    assert cast_adapter().parse(doc(state=None)).claims == []


def test_a_report_for_another_entity_is_refused():
    with pytest.raises(ValueError):
        cast_adapter().parse(doc("media_player.tv_b"))


@pytest.mark.parametrize("flag,assumed,ok", [(False, False, True), (True, True, True), (True, False, False), (False, True, False)])
def test_an_assumed_report_only_reaches_the_assumed_source(flag, assumed, ok):
    payload = doc(assumed_state=flag)
    if ok:
        assert len(cast_adapter(assumed=assumed).parse(payload).claims) == 1
    else:
        with pytest.raises(ValueError):
            cast_adapter(assumed=assumed).parse(payload)


@pytest.mark.parametrize("value", ["true", 1, None])
def test_a_malformed_assumed_flag_is_refused(value):
    with pytest.raises(ValueError):
        cast_adapter().parse(doc(assumed_state=value))


def test_naive_and_missing_times_pass_through_for_the_kernel_to_mark():
    naive, = cast_adapter().parse(doc(at="2026-11-01T20:09:00")).claims
    assert naive.observed_at is not None and naive.observed_at.utcoffset() is None
    d = json.loads(doc())
    del d["last_reported"]
    missing, = cast_adapter().parse(json.dumps(d).encode()).claims
    assert missing.observed_at is None and missing.observed_at_raw is None


def test_other_fields_are_reported_as_unmapped_never_promoted():
    p = cast_adapter().parse(doc(app_name="APP_A", device_class="power"))
    assert p.unmapped == {"attributes": {"app_name": "APP_A", "device_class": "power"}}


def test_declared_version_and_bad_payloads():
    a = cast_adapter()
    assert a.declared_version(doc()) == SCHEMA_VERSION
    assert a.declared_version(b"[1]") is None and a.declared_version(b"{bad") is None
    with pytest.raises(ValueError):
        a.parse(b"[1]")


def test_the_adapter_refuses_a_bad_declaration():
    with pytest.raises(ValueError):
        SnapshotEntityAdapter(entity_id="x.y", emits={})
    with pytest.raises(ValueError):
        SnapshotEntityAdapter(entity_id="x.y", emits={("r", "p"): ("power", None)})


@pytest.mark.parametrize("kind,unit", [("text", None), ("boolean", None), ("number", "W")])
@pytest.mark.parametrize("state", [True, False, 61, None, ["on"], {"v": "on"}])
def test_a_non_text_state_is_never_read_as_a_value(kind, unit, state):
    """Found by the PR 2 checker pass (written after the code): JSON true reached a boolean target as True."""
    a = SnapshotEntityAdapter(entity_id="x.y", emits={("r", "p"): (kind, unit)})
    payload = json.dumps({"entity_id": "x.y", "state": state, "attributes": {}}).encode()
    c, = a.parse(payload).claims
    assert isinstance(c.value, str) and c.value.startswith("<non-text state")
