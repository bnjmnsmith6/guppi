"""The envelope's primitives: exact time, exact numbers, self-validating declarations."""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from fractions import Fraction

import pytest

from guppi.kernel import contract as c


def test_time_is_integer_microseconds_and_orders_correctly_where_iso_text_does_not():
    a = datetime(2026, 10, 1, 18, 0, 0, tzinfo=timezone.utc)
    b = a + timedelta(microseconds=500_000)
    assert c.to_us(b) > c.to_us(a)
    # the hazard this guards against: as text, the later instant sorts first
    assert "2026-10-01T18:00:00.5Z" < "2026-10-01T18:00:00Z"
    assert c.from_us(c.to_us(b)) == b


def test_to_us_is_exact_far_from_epoch_and_rejects_naive_datetimes():
    far = datetime(2262, 4, 11, 23, 47, 16, 854775, tzinfo=timezone.utc)
    assert c.from_us(c.to_us(far)) == far                              # float arithmetic would lose microseconds here
    with pytest.raises(ValueError):
        c.to_us(datetime(2026, 10, 1, 18, 0, 0))


def test_non_utc_offsets_are_normalised_to_the_same_instant():
    utc = datetime(2026, 10, 1, 18, 0, 0, tzinfo=timezone.utc)
    plus2 = utc.astimezone(timezone(timedelta(hours=2)))
    assert c.to_us(plus2) == c.to_us(utc)


@pytest.mark.parametrize("value, expected", [
    (3, Fraction(3)), (0, Fraction(0)), (0.1, Fraction(1, 10)), (Fraction(1, 3), Fraction(1, 3)), (Decimal("2.50"), Fraction(5, 2)),
])
def test_to_fraction_is_exact(value, expected):
    assert c.to_fraction(value) == expected


@pytest.mark.parametrize("value", [True, False, float("nan"), float("inf"), -math.inf, Decimal("NaN"), "3", None, [1], {"a": 1}])
def test_to_fraction_refuses_non_numbers_booleans_and_non_finite(value):
    assert c.to_fraction(value) is None


def test_exact_conversion_does_not_cross_a_tolerance_boundary_that_float_arithmetic_would():
    f_to_c = (Fraction(5, 9), Fraction(-160, 9))                      # canonical = 5/9 * F - 160/9
    canonical = f_to_c[0] * c.to_fraction(68.9) + f_to_c[1]
    assert canonical == Fraction(41, 2)                                # exactly 20.5
    assert (68.9 - 32) * 5 / 9 != 20.5                                 # float gives 20.500000000000004


@pytest.mark.parametrize("value", [Fraction(3, 2), 0, True, False, "off", "x"])
def test_value_encoding_round_trips_and_keeps_types_apart(value):
    decoded = c.dec_value(c.enc_value(value))
    if isinstance(value, bool):
        assert decoded is value                                        # never silently becomes 0/1
    elif isinstance(value, (int, Fraction)):
        assert decoded == value and isinstance(decoded, Fraction)      # numbers come back exact
    else:
        assert decoded == value and isinstance(decoded, str)


def test_boolean_true_is_not_stored_as_the_number_one():
    assert c.enc_value(True) != c.enc_value(1)
    assert c.dec_value(c.enc_value(True)) is True


def test_unrepresentable_values_never_break_encoding():
    class Hostile:
        def __repr__(self):
            raise RuntimeError("boom")
    assert c.dec_value(c.enc_value(Hostile())) is None
    assert c.dec_value(c.enc_value(float("nan"))) is None
    assert c.dec_value(c.enc_value({"a": 1})) is None


def test_canonical_json_refuses_nan_and_is_key_order_independent():
    assert c.canon_json({"b": 1, "a": 2}) == c.canon_json({"a": 2, "b": 1})
    with pytest.raises(ValueError):
        c.canon_json({"v": float("nan")})


@pytest.mark.parametrize("kwargs", [
    dict(value_type="number", tolerance=-1),
    dict(value_type="number", max_ttl_seconds=0),
    dict(value_type="number", max_ttl_seconds=True),
    dict(value_type="number", lo=5, hi=1),
    dict(value_type="enum"),                                           # enum without values
    dict(value_type="boolean", canonical_unit="Cel"),                  # only numbers carry units
    dict(value_type="number", enum_values=("a",)),
])
def test_property_specs_refuse_to_be_constructed_malformed(kwargs):
    with pytest.raises(ValueError):
        c.PropertySpec(**kwargs)


def test_target_and_mapping_declarations_validate_themselves():
    with pytest.raises(ValueError):
        c.TargetSpec({"F": (0, 0)})                                    # a zero scale makes every value identical
    with pytest.raises(ValueError):
        c.TargetSpec(ttl_seconds=0)
    with pytest.raises(ValueError):
        c.SourceMapping("s", "1", "adapter", {})                       # a mapping with no allow-list


def test_declarations_survive_a_json_round_trip_exactly():
    spec = c.ResourceSpec("r", "zone", "Zone", {
        "temperature": c.PropertySpec("number", "Cel", lo=-40, hi=85, tolerance=Fraction(1, 2), max_ttl_seconds=600),
        "mode": c.PropertySpec("enum", enum_values=("off", "cool")),
    })
    assert c.resource_from_dict(c.resource_to_dict(spec)) == spec
    mapping = c.SourceMapping("s", "1", "mod:Adapter", {("r", "temperature"): c.TargetSpec(
        {"degF": (Fraction(5, 9), Fraction(-160, 9)), "Cel": (1, 0)}, ttl_seconds=300, basis="estimated")})
    assert c.mapping_from_dict(c.mapping_to_dict(mapping)) == c.SourceMapping(
        "s", "1", "mod:Adapter", {("r", "temperature"): c.TargetSpec(
            {"degF": (Fraction(5, 9), Fraction(-160, 9)), "Cel": (Fraction(1), Fraction(0))}, 300, c.Basis.ESTIMATED)})
    assert c.canon_json(c.mapping_to_dict(mapping)) == c.canon_json(c.mapping_to_dict(c.mapping_from_dict(c.mapping_to_dict(mapping))))


@pytest.mark.parametrize("delay", [-1, True, 1.5, "120"])
def test_a_declared_delivery_bound_must_be_a_non_negative_whole_number_of_seconds(delay):
    with pytest.raises(ValueError):
        c.SourceMapping("s", "1", "adapter", {("r", "p"): c.TargetSpec()}, max_delivery_delay_seconds=delay)


@pytest.mark.parametrize("delay", [None, 0, 120])
def test_the_delivery_bound_survives_a_json_round_trip_and_older_declarations_mean_none(delay):
    mapping = c.SourceMapping("s", "1", "adapter", {("r", "p"): c.TargetSpec()}, max_delivery_delay_seconds=delay)
    assert c.mapping_from_dict(c.mapping_to_dict(mapping)) == mapping
    legacy = c.mapping_to_dict(mapping)
    del legacy["max_delivery_delay_seconds"]                           # a mapping recorded before F1 declared no bound
    assert c.mapping_from_dict(legacy).max_delivery_delay_seconds is None


def test_event_time_and_receipt_time_are_separate_fields_and_a_claim_may_carry_only_one_time_basis():
    claim = c.Claim("r", "p", 1, None, None, None, before_receipt=timedelta(seconds=5))
    assert claim.observed_at is None and claim.before_receipt == timedelta(seconds=5)
    assert {b.value for b in c.TimeBasis} == {"device_clock", "receipt_bounded", "none"}


@pytest.mark.parametrize("kwargs", [
    dict(revision=0), dict(revision=True), dict(revision="2"),
    dict(valid_from=datetime(2026, 10, 1)),                                                  # naive: whose clock?
    dict(valid_from=datetime(2026, 10, 1, tzinfo=timezone.utc), valid_until=datetime(2026, 10, 1, tzinfo=timezone.utc)),
])
def test_revisions_and_validity_periods_refuse_to_be_constructed_malformed(kwargs):
    with pytest.raises(ValueError):
        c.SourceMapping("s", "1", "adapter", {("r", "p"): c.TargetSpec()}, **kwargs)


def test_validity_periods_are_half_open_on_receipt_time_and_survive_a_json_round_trip():
    start, end = datetime(2026, 10, 1, tzinfo=timezone.utc), datetime(2026, 10, 2, tzinfo=timezone.utc)
    m = c.SourceMapping("s", "1", "adapter", {("r", "p"): c.TargetSpec(requires_corroboration=True)}, revision=3, valid_from=start, valid_until=end)
    assert m.valid_at(c.to_us(start)) and not m.valid_at(c.to_us(end)) and not m.valid_at(c.to_us(start) - 1)
    assert c.mapping_from_dict(c.mapping_to_dict(m)) == m
    after = c.SourceMapping("s", "1", "adapter", {("r", "p"): c.TargetSpec()}, valid_from=end)
    assert not m.overlaps(after) and m.overlaps(c.SourceMapping("s", "1", "adapter", {("r", "p"): c.TargetSpec()}))
    legacy = c.mapping_to_dict(m)
    for key in ("revision", "valid_from_us", "valid_until_us"):
        del legacy[key]
    assert c.mapping_from_dict(legacy) == c.SourceMapping("s", "1", "adapter", m.targets)   # older declarations: revision 1, open period
