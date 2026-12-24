"""Wave 20: boundary hardening of src/guppi/sources (zone sensor, shared wire JSON, HA command check).

Each test states the behaviour the adapter's own contract already promises; on the base commit these fail.
"""
from datetime import datetime, timezone
import json
import sys
from fractions import Fraction

import pytest

from guppi.everyday.contract import Capability, TypedAction
from guppi.kernel.contract import ParsedPayload
from guppi.sources import _wire
from guppi.sources import ha_sim, sim_ha_snapshot, thermostat
from guppi.sources.ha_sim import HaStateAdapter
from guppi.sources.ha_sim_commands import HaCommandTranslator, HaServiceCall, HaSimActuator, NotInClosedTable
from guppi.sources.ha_sim_probe import ProbeAdapter
from guppi.sources.reference_meter import ReferenceMeterAdapter
from guppi.sources.sim_ha_snapshot import SnapshotEntityAdapter
from guppi.sources.thermostat import ThermostatAdapter
from guppi.sources.zone_sensor import ZoneSensorAdapter

Z = ZoneSensorAdapter(zones={"upstairs": "zone.up"})
T0_EPOCH = 1790877600
T0 = datetime(2026, 10, 1, 18, 0, tzinfo=timezone.utc)


def zone(line: str):
    parsed = Z.parse((line + "\n").encode("utf-8"))
    assert len(parsed.claims) == 1
    return parsed.claims[0]


# ------------------------------------------------------------------ zone sensor: epoch seconds are ASCII decimal digits

@pytest.mark.parametrize("epoch", ["1_790877600", "+1790877600", "\u0661\u0667\u0669\u0660\u0668\u0667\u0667\u0666\u0660\u0660",
                                   "179087760\uff11", "-1_0", "1_0"])
def test_zone_epoch_that_is_not_ascii_decimal_is_no_usable_time(epoch):
    claim = zone(f"{epoch},upstairs,75.2,F")
    assert claim.observed_at is None                      # unusable time: the kernel records the claim as invalid
    assert claim.observed_at_raw == epoch                 # ... keeping the raw text
    assert claim.value == Fraction(376, 5)


@pytest.mark.parametrize("epoch,expected", [(str(T0_EPOCH), T0), (f"00{T0_EPOCH}", T0), ("0", datetime(1970, 1, 1, tzinfo=timezone.utc)),
                                           ("-5", datetime(1969, 12, 31, 23, 59, 55, tzinfo=timezone.utc))])
def test_zone_ascii_decimal_epoch_still_parses(epoch, expected):
    assert zone(f"{epoch},upstairs,75.2,F").observed_at == expected


def test_zone_unparseable_epoch_still_has_no_time():
    assert zone("abc,upstairs,75.2,F").observed_at is None
    assert zone("99999999999999999999,upstairs,75.2,F").observed_at is None


# ------------------------------------------------------------------ zone sensor: a value is an exact decimal number or kept as text

@pytest.mark.parametrize("value", ["7_5", "1_0.5", "\u0667\u0665", "\u0667\u0665.\u0662", "7\uff15"])
def test_zone_value_with_underscores_or_non_ascii_digits_is_kept_as_text(value):
    claim = zone(f"{T0_EPOCH},upstairs,{value},F")
    assert claim.value == value                           # not a number on this wire: the kernel flags it, the adapter does not hide it


@pytest.mark.parametrize("value,expected", [("75.2", Fraction(376, 5)), ("68", Fraction(68)), ("-0.5", Fraction(-1, 2)),
                                           ("+5", Fraction(5)), (".5", Fraction(1, 2)), ("1e3", Fraction(1000)),
                                           ("1/3", Fraction(1, 3)), ("nan", "nan"), ("inf", "inf"), ("abc", "abc")])
def test_zone_ascii_values_unchanged(value, expected):
    assert zone(f"{T0_EPOCH},upstairs,{value},F").value == expected


RM = ReferenceMeterAdapter({"RM-00001": "hvac.compressor.a"})


# ------------------------------------------------------------------ shared wire JSON: deep nesting is a malformed payload (ValueError)

# CPython 3.12 and 3.13 parse nested JSON up to about 10,000 deep (3.11 stops near 1,000), so "deep" must be past that
# on every supported interpreter.
PARSER_DEEP = max(20000, 20 * sys.getrecursionlimit())
DEEP = [b"[" * PARSER_DEEP + b"]" * PARSER_DEEP, b"{\"a\":" * PARSER_DEEP + b"1" + b"}" * PARSER_DEEP]


@pytest.mark.parametrize("payload", DEEP)
def test_strict_json_loads_deep_nesting_raises_value_error(payload):
    with pytest.raises(ValueError):
        _wire.strict_json_loads(payload)


JSON_ADAPTERS = [
    ThermostatAdapter(resource_id="t"),
    HaStateAdapter(kind="lamp", entity_id="light.a", resource_id="r", properties={"power": "power"}),
    ProbeAdapter(kind="tv", resource_id="r", properties={"power": "power", "input": "input"}),
    SnapshotEntityAdapter(entity_id="sensor.x", emits={("r", "p"): ("number", None)}),
    RM,
]


@pytest.mark.parametrize("adapter", JSON_ADAPTERS, ids=lambda a: type(a).__name__)
@pytest.mark.parametrize("payload", DEEP)
def test_json_adapters_refuse_deep_nesting_with_value_error(adapter, payload):
    with pytest.raises(ValueError):
        adapter.parse(payload)


def test_strict_json_loads_normal_documents_unchanged():
    assert _wire.strict_json_loads(b'{"a": [1, 2.5, "x", null, true]}') == {"a": [1, Fraction(5, 2), "x", None, True]}
    with pytest.raises(ValueError):
        _wire.strict_json_loads(b'{"a": 1, "a": 2}')
    with pytest.raises(ValueError):
        _wire.strict_json_loads(b'{"a": NaN}')


# ------------------------------------------------------------------ HA command check: only calls the closed table can produce

TR = HaCommandTranslator(tv_entity="media_player.tv", lamp_entity="light.lamp",
                         tv_sources={"input_1": "HDMI 1", "input_2": "HDMI 2", "input_3": "HDMI 3"})


class Transport:
    def __init__(self):
        self.calls = []

    def call_service(self, *args):
        self.calls.append(args)
        return []


PRODUCED = [TR.translate(TypedAction(c, p)) for c, p in [
    (Capability.TV_POWER_SET, "on"), (Capability.TV_POWER_SET, "off"), (Capability.TV_INPUT_SELECT, "input_1"),
    (Capability.TV_INPUT_SELECT, "input_2"), (Capability.TV_INPUT_SELECT, "input_3"),
    (Capability.LAMP_POWER_SET, "on"), (Capability.LAMP_POWER_SET, "off")]]


def test_every_translated_call_passes_check():
    for call in PRODUCED:
        assert TR.check(call) is call


OUTSIDE = [
    HaServiceCall("light", "turn_on", "media_player.tv"),                                  # lamp service on the TV
    HaServiceCall("light", "turn_off", "media_player.tv"),
    HaServiceCall("media_player", "turn_on", "light.lamp"),                               # TV service on the lamp
    HaServiceCall("media_player", "turn_off", "light.lamp"),
    HaServiceCall("media_player", "select_source", "light.lamp", (("source", "HDMI 1"),)),
    HaServiceCall("media_player", "select_source", "media_player.tv", (("source", "Netflix"),)),   # unconfigured source
    HaServiceCall("media_player", "select_source", "media_player.tv"),                    # no source at all
    HaServiceCall("media_player", "select_source", "media_player.tv", (("source", "HDMI 1"), ("extra", 1))),
    HaServiceCall("light", "turn_on", "light.lamp", (("brightness", 255),)),              # data the table never sends
    HaServiceCall("media_player", "turn_off", "media_player.tv", (("x", 1),)),
    HaServiceCall("lock", "unlock", "light.lamp"),
    HaServiceCall("light", "turn_on", ["light.lamp"]),
]


@pytest.mark.parametrize("call", OUTSIDE, ids=lambda c: f"{c.domain}.{c.service}:{c.entity_id!r}:{c.data!r}")
def test_hand_built_call_outside_the_closed_table_is_rejected(call):
    with pytest.raises(NotInClosedTable):
        TR.check(call)
    transport = Transport()
    with pytest.raises(NotInClosedTable):
        HaSimActuator(TR, transport).send(call)
    assert transport.calls == []


# ------------------------------------------------------------------ v2: HA command check compares by value, so every field must be an exact built-in

class EvilEq(str):
    """A str whose equality always holds: it compares equal to any allowed entity, service or source name."""

    def __eq__(self, other):
        return True

    def __ne__(self, other):
        return False

    __hash__ = str.__hash__


class EvilTuple(tuple):
    """A tuple whose equality always holds: it compares equal to the data the table sends."""

    def __eq__(self, other):
        return True

    def __ne__(self, other):
        return False

    __hash__ = tuple.__hash__


class PlainStr(str):
    pass


class PlainTuple(tuple):
    pass


class CallSubclass(HaServiceCall):
    pass


NOT_EXACT = [
    HaServiceCall("light", "turn_on", EvilEq("lock.front")),
    HaServiceCall("media_player", "turn_on", EvilEq("lock.front")),
    HaServiceCall(EvilEq("lock"), "turn_on", "light.lamp"),
    HaServiceCall("light", EvilEq("unlock"), "light.lamp"),
    HaServiceCall("media_player", "select_source", "media_player.tv", (("source", EvilEq("Netflix")),)),
    HaServiceCall("media_player", "select_source", "media_player.tv", ((EvilEq("brightness"), "HDMI 1"),)),
    HaServiceCall("light", "turn_on", "light.lamp", EvilTuple((("brightness", 255),))),
    HaServiceCall("media_player", "select_source", "media_player.tv", (EvilTuple(("brightness", "HDMI 1")),)),
    HaServiceCall("media_player", "select_source", "media_player.tv", EvilTuple(((EvilEq("x"), "y"),))),
    HaServiceCall("light", "turn_on", PlainStr("light.lamp")),
    HaServiceCall(PlainStr("light"), "turn_on", "light.lamp"),
    HaServiceCall("light", PlainStr("turn_on"), "light.lamp"),
    HaServiceCall("media_player", "select_source", "media_player.tv", (("source", PlainStr("HDMI 1")),)),
    HaServiceCall("media_player", "select_source", "media_player.tv", ((PlainStr("source"), "HDMI 1"),)),
    HaServiceCall("light", "turn_on", "light.lamp", PlainTuple()),
    HaServiceCall("media_player", "select_source", "media_player.tv", PlainTuple(((PlainStr("source"), "HDMI 1"),))),
    HaServiceCall("media_player", "select_source", "media_player.tv", (PlainTuple(("source", "HDMI 1")),)),
    CallSubclass("light", "turn_on", "light.lamp"),
]


@pytest.mark.parametrize("call", NOT_EXACT, ids=lambda c: f"{type(c).__name__}:{c.domain}.{c.service}:{c.entity_id!r}:{c.data!r}")
def test_call_whose_fields_are_not_exact_builtins_is_rejected(call):
    with pytest.raises(NotInClosedTable):
        TR.check(call)
    transport = Transport()
    with pytest.raises(NotInClosedTable):
        HaSimActuator(TR, transport).send(call)
    assert transport.calls == []


def test_every_translated_call_is_still_sent_unchanged():
    expected = [
        ("media_player", "turn_on", "media_player.tv", {}), ("media_player", "turn_off", "media_player.tv", {}),
        ("media_player", "select_source", "media_player.tv", {"source": "HDMI 1"}),
        ("media_player", "select_source", "media_player.tv", {"source": "HDMI 2"}),
        ("media_player", "select_source", "media_player.tv", {"source": "HDMI 3"}),
        ("light", "turn_on", "light.lamp", {}), ("light", "turn_off", "light.lamp", {}),
    ]
    transport = Transport()
    actuator = HaSimActuator(TR, transport)
    for call in PRODUCED:
        assert TR.check(call) is call
        actuator.send(call)
    assert transport.calls == expected


# ------------------------------------------------------------------ v2: JSON nested 500-990 deep is refused as ValueError, never RecursionError

# "Mid" depths must exhaust Python-level recursion (to_jsonable) on every supported interpreter: 3.12/3.13 convert
# documents 500-990 deep without failing, and only fail from about 1,000.  PARSER_DEEP exhausts the parser itself.
MID = max(1500, sys.getrecursionlimit() + 500)
MID_DEEP_OBJECTS = [b'{"a":' * d + b"1" + b"}" * d for d in (MID,)]
MID_DEEP_ARRAYS = [b"[" * d + b"]" * d for d in (MID,)]
ALL_DEEP = ([b'{"a":' * d + b"1" + b"}" * d for d in (MID, 5000, PARSER_DEEP)]
            + [b"[" * d + b"]" * d for d in (MID, 5000, PARSER_DEEP)])
SHALLOWER_DEEP = ([b'{"a":' * d + b"1" + b"}" * d for d in (500, 900, 990, 1000)]
                  + [b"[" * d + b"]" * d for d in (500, 900, 990, 1000)])


@pytest.mark.parametrize("payload", MID_DEEP_OBJECTS + MID_DEEP_ARRAYS)
def test_to_jsonable_refuses_mid_deep_nesting_with_value_error(payload):
    try:
        doc = _wire.strict_json_loads(payload)              # near depth 990 the parser itself may already refuse (as ValueError)
    except ValueError:
        return
    with pytest.raises(ValueError):
        _wire.to_jsonable(doc)


@pytest.mark.parametrize("adapter", JSON_ADAPTERS, ids=lambda a: type(a).__name__)
@pytest.mark.parametrize("payload", ALL_DEEP)
def test_json_adapters_refuse_every_deep_nesting_with_value_error(adapter, payload):
    with pytest.raises(ValueError):
        adapter.parse(payload)


@pytest.mark.parametrize("payload", ALL_DEEP)
def test_strict_json_loads_or_to_jsonable_refuses_every_deep_nesting_with_value_error(payload):
    with pytest.raises(ValueError):
        _wire.to_jsonable(_wire.strict_json_loads(payload))


def _plain(payload: bytes):
    """The document as plain JSON values (no Fraction), or None if the parser refuses the payload."""
    try:
        return json.loads(payload)
    except (ValueError, RecursionError):
        return None


def _assert_parsed_payload(adapter, result, doc):
    """A returned adapter result is a well-formed ParsedPayload carrying the converted document, never None."""
    name = type(adapter).__name__
    assert isinstance(result, ParsedPayload), f"{name}.parse returned {result!r}, not a ParsedPayload"
    assert isinstance(result.unmapped, dict), f"{name}.parse returned unmapped={result.unmapped!r}"
    assert dict(result.unmapped) == doc, f"{name}.parse returned an annotation different from the document"
    assert list(result.claims) == []


@pytest.mark.parametrize("payload", SHALLOWER_DEEP)
def test_shallower_deep_nesting_never_leaks_recursion_error(payload):
    """Depths 500-1000 are refused on 3.11 and may convert on 3.12/3.13; either way no RecursionError escapes, and a
    call that returns gives the correctly converted document (or a well-formed ParsedPayload), never None."""
    doc = _plain(payload)
    try:
        out = _wire.to_jsonable(_wire.strict_json_loads(payload))
    except ValueError:
        pass
    except RecursionError:
        pytest.fail("RecursionError escaped strict_json_loads/to_jsonable")
    else:
        assert doc is not None, "converted a payload the parser refuses"
        assert out == doc, f"to_jsonable returned {type(out).__name__}, not the converted document"
    for adapter in JSON_ADAPTERS:
        try:
            result = adapter.parse(payload)
        except ValueError:
            pass
        except RecursionError:
            pytest.fail(f"{type(adapter).__name__}.parse raised RecursionError")
        else:
            assert doc is not None, f"{type(adapter).__name__}.parse accepted a payload the parser refuses"
            _assert_parsed_payload(adapter, result, doc)


# ------------------------------------------------------------------ to_jsonable's own refusal, independent of the JSON parser

def _nested_dict(depth: int) -> dict:
    cur: dict = {"leaf": 1}
    for _ in range(depth):
        cur = {"a": cur}
    return cur


def _nested_list(depth: int) -> list:
    cur: list = []
    for _ in range(depth):
        cur = [cur]
    return cur


# Built directly in Python, so the JSON parser's own depth limit (about 1,000 on 3.11, about 10,000 on 3.12/3.13)
# cannot hide to_jsonable's refusal.  Deeper than the recursion limit on every supported interpreter.
PY_DEEP = max(1500, sys.getrecursionlimit() + 500)
PY_DEEP_OBJECTS = {
    "dicts": lambda: _nested_dict(PY_DEEP),
    "lists": lambda: {"a": _nested_list(PY_DEEP)},
}
# The adapters whose parse() stores to_jsonable(...) as the annotation, with the module whose strict_json_loads
# name parse() calls, and the adapter's configured entity_id (None when it has none).
TO_JSONABLE_ADAPTERS = [
    (thermostat, ThermostatAdapter(resource_id="t"), None),
    (ha_sim, HaStateAdapter(kind="lamp", entity_id="light.a", resource_id="r", properties={"power": "power"}), None),
    (sim_ha_snapshot, SnapshotEntityAdapter(entity_id="sensor.x", emits={("r", "p"): ("number", None)}), "sensor.x"),
]


@pytest.mark.parametrize("shape", sorted(PY_DEEP_OBJECTS))
def test_to_jsonable_refuses_python_built_deep_objects_with_value_error(shape):
    with pytest.raises(ValueError):
        _wire.to_jsonable(PY_DEEP_OBJECTS[shape]())


@pytest.mark.parametrize("shape", sorted(PY_DEEP_OBJECTS))
@pytest.mark.parametrize("module,adapter,entity", TO_JSONABLE_ADAPTERS, ids=lambda v: getattr(v, "__name__", None) or "")
def test_adapters_refuse_python_built_deep_documents_with_value_error(monkeypatch, module, adapter, entity, shape):
    doc = PY_DEEP_OBJECTS[shape]()
    if entity is not None:
        doc["entity_id"] = entity                    # reach to_jsonable instead of the foreign-entity refusal
    monkeypatch.setattr(module, "strict_json_loads", lambda payload: doc)
    with pytest.raises(ValueError):
        adapter.parse(b"{}")


@pytest.mark.parametrize("module,adapter,entity", TO_JSONABLE_ADAPTERS, ids=lambda v: getattr(v, "__name__", None) or "")
def test_adapters_still_annotate_python_built_shallow_documents(monkeypatch, module, adapter, entity):
    doc = {"a": {"b": [1, 2]}}
    if entity is not None:
        doc["entity_id"] = entity
    monkeypatch.setattr(module, "strict_json_loads", lambda payload: doc)
    result = adapter.parse(b"{}")
    assert isinstance(result, ParsedPayload)
    expected = {k: v for k, v in doc.items() if k != "entity_id"}
    assert dict(result.unmapped) == expected


def test_to_jsonable_normal_nesting_unchanged():
    doc = _wire.strict_json_loads(b'{"a": [1, 2.5, {"b": [0.25, "x", null, true]}], "c": {}}')
    out = _wire.to_jsonable(doc)
    assert out == {"a": [1, 2.5, {"b": [0.25, "x", None, True]}], "c": {}}
    assert type(out["a"][1]) is float and type(out["a"][0]) is int
    nested = {"k": [{"k": [(Fraction(1, 3),)]}]}
    assert _wire.to_jsonable(nested) == {"k": [{"k": [[1 / 3]]}]}
    deep = cur = []
    for _ in range(300):
        nxt = []
        cur.append(nxt)
        cur = nxt
    assert _wire.to_jsonable(deep) == deep                  # moderately deep documents still convert


SHORT_SELECT_DATA = [
    HaServiceCall("media_player", "select_source", "media_player.tv", (("source",),)),          # pair too short to index
    HaServiceCall("media_player", "select_source", "media_player.tv", ((),)),
    HaServiceCall("media_player", "select_source", "media_player.tv", ((EvilEq("source"),),)),
]


@pytest.mark.parametrize("call", SHORT_SELECT_DATA, ids=repr)
def test_select_source_pair_shorter_than_two_is_rejected_not_an_error(call):
    with pytest.raises(NotInClosedTable):
        TR.check(call)
    transport = Transport()
    with pytest.raises(NotInClosedTable):
        HaSimActuator(TR, transport).send(call)
    assert transport.calls == []
