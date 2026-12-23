"""Wave 20: boundary hardening of src/guppi/sources (zone sensor, RM-1 meter, shared wire JSON, CW-3, HA command check).

Each test states the behaviour the adapter's own contract already promises; on the base commit these fail.
"""
import json
from datetime import datetime, timedelta, timezone
from fractions import Fraction

import pytest

from guppi.everyday.contract import Capability, TypedAction
from guppi.sources import _wire
from guppi.sources.compressor_monitor import CompressorMonitorAdapter, crc16_ccitt_false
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


# ------------------------------------------------------------------ RM-1: an aware 'end' whose UTC wall time is out of range is still an instant

RM = ReferenceMeterAdapter({"RM-00001": "hvac.compressor.a"})


def meter(end: str):
    body = {"model": "RM-1", "dev": "RM-00001", "fw": "1.2.0", "boot": 1, "seq": 1, "end": end, "win": 60, "pw": 100}
    return RM.parse(json.dumps(body).encode()).claims[0]


@pytest.mark.parametrize("end", ["0001-01-01T00:00:00+01:00", "0001-01-01T00:30:00+05:30", "9999-12-31T23:59:59-01:00",
                                 "9999-12-31T23:00:00-05:00"])
def test_meter_end_at_calendar_edge_with_offset_is_the_same_instant(end):
    claim = meter(end)                                    # used to raise OverflowError from astimezone(UTC)
    assert claim.observed_at == datetime.fromisoformat(end)
    assert claim.observed_at.utcoffset() is not None
    assert claim.observed_at_raw == end


def test_meter_end_is_still_normalised_to_utc_when_representable():
    claim = meter("2026-10-01T20:00:00+02:00")
    assert claim.observed_at == T0 and claim.observed_at.tzinfo == timezone.utc
    assert meter("2026-10-01T18:00:00Z").observed_at == T0
    assert meter("2026-10-01T18:00:00").observed_at == datetime(2026, 10, 1, 18, 0)   # naive stays naive: the kernel flags it


# ------------------------------------------------------------------ shared wire JSON: deep nesting is a malformed payload (ValueError)

DEEP = [b"[" * 5000 + b"]" * 5000, b"{\"a\":" * 5000 + b"1" + b"}" * 5000]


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


# ------------------------------------------------------------------ CW-3: a sample age that no datetime can represent is refused, not OverflowError

def cw3(body: str) -> bytes:
    covered = body.encode("ascii") + b"|"
    return covered + b"CK=%04X" % crc16_ccitt_false(covered) + b"\r\n"


CW3 = CompressorMonitorAdapter()


@pytest.mark.parametrize("body", [
    "CW3|R|ID=00A1B2|FV=10000|@" + "9" * 20 + ":RS=2",                    # no device clock: timedelta overflow
    "CW3|R|ID=00A1B2|FV=10000|TB=14000000|@" + "9" * 20 + ":RS=2,TD=80",   # timedelta overflow
    "CW3|R|ID=00A1B2|FV=10000|TB=00000001|@" + "9" * 12 + ":TD=80",        # date before year 1
])
def test_cw3_unrepresentable_sample_time_is_refused_as_value_error(body):
    with pytest.raises(ValueError):
        CW3.parse(cw3(body))


def test_cw3_ordinary_ages_unchanged():
    parsed = CW3.parse(cw3("CW3|R|ID=00A1B2|FV=10000|TB=14000000|@0:RS=2|@5:RS=2"))
    times = [c.observed_at for c in parsed.claims]
    assert times[1] == times[0] - timedelta(seconds=25)
    clockless = CW3.parse(cw3("CW3|R|ID=00A1B2|FV=10000|@3:RS=2"))
    assert clockless.claims[0].observed_at is None and clockless.claims[0].before_receipt == timedelta(seconds=15)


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
