"""Wave 18 boundary hardening for ``guppi.expectations`` and ``guppi.corroboration``.

Each test pins one fail-open or crash-inducing boundary defect found on main ``325fd55``:

* ``Expectation.version`` accepted ``True`` and non-integer numbers (``1.0``, ``1.5``) and raised ``TypeError`` for a string,
  while ``AssessmentPlan.version`` already requires a real integer >= 1;
* ``ContextInput.minimum`` / ``maximum`` accepted NaN (every range comparison with NaN is False, so the declared range
  silently stopped bounding the context: a negative nameplate became CONSISTENT), +/-inf, and strings (``evaluate`` crashed
  with ``TypeError``);
* ``guppi.corroboration.instruments.utc`` read a naive ISO time (no offset) as *local* time, so a case file's receipt and
  period times depended on the host's timezone, although case times are UTC.
"""
from __future__ import annotations

import os
import time
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from fractions import Fraction

import pytest

import bf25_support as B
import exp02_support as E
from guppi.corroboration.instruments import utc
from guppi.expectations import ContextInput, ContextValue, evaluate

NAN = float("nan")
INF = float("inf")


# --------------------------------------------------------------------------- expectations: declaration version

@pytest.mark.parametrize("version", [True, 1.0, 2.0, 1.5, "1", "2", None, Fraction(1), Decimal(1)])
def test_an_expectation_version_that_is_not_an_integer_is_refused(version):
    with pytest.raises(ValueError):
        replace(B.PCT, version=version)


@pytest.mark.parametrize("version", [1, 2, 10])
def test_an_integer_expectation_version_is_still_accepted(version):
    assert replace(B.PCT, version=version).version == version


def test_expectation_versions_below_one_are_still_refused():
    for version in (0, -1, False):
        with pytest.raises(ValueError):
            replace(B.PCT, version=version)


# --------------------------------------------------------------------------- expectations: declared context range

BAD_BOUNDS = [NAN, INF, -INF, "1", "2500", b"1", True, False, 1.0, 2500.0]


def _context(**changes) -> ContextInput:
    return replace(B.PCT.context[0], **changes)


@pytest.mark.parametrize("bound", BAD_BOUNDS)
def test_a_context_minimum_that_is_not_an_exact_number_is_refused(bound):
    with pytest.raises(ValueError):
        _context(minimum=bound)


@pytest.mark.parametrize("bound", BAD_BOUNDS)
def test_a_context_maximum_that_is_not_an_exact_number_is_refused(bound):
    with pytest.raises(ValueError):
        _context(maximum=bound)


class _Decimal:                              # not decimal.Decimal, although it is named Decimal and claims to be finite
    __module__ = "elsewhere"

    def is_finite(self):
        return True


_Decimal.__name__ = "Decimal"
_Decimal.__qualname__ = "Decimal"


class _ContextLike:
    """Another class from the decimal module: not a Decimal, even if it answered is_finite."""
    __module__ = "decimal"

    def is_finite(self):
        return True


NONFINITE_DECIMALS = [Decimal("NaN"), Decimal("sNaN"), Decimal("Infinity"), Decimal("-Infinity")]


@pytest.mark.parametrize("bound", NONFINITE_DECIMALS)
def test_a_non_finite_decimal_context_bound_is_refused(bound):
    for side in ("minimum", "maximum"):
        with pytest.raises(ValueError):
            _context(**{side: bound})


def test_only_decimal_decimals_count_as_decimal_bounds():
    for side in ("minimum", "maximum"):
        with pytest.raises(ValueError):
            _context(**{side: _Decimal()})
        with pytest.raises(ValueError):
            _context(**{side: _ContextLike()})


@pytest.mark.parametrize("changes", [{}, {"minimum": None}, {"maximum": None}, {"minimum": 1}, {"maximum": 2500},
                                     {"minimum": Fraction(1, 2), "maximum": Fraction(5000, 2)}, {"minimum": Decimal(1)},
                                     {"minimum": -3, "maximum": 0}])
def test_exact_or_unbounded_context_bounds_are_still_accepted(changes):
    c = _context(**changes)
    for key, value in changes.items():
        assert getattr(c, key) == value


@pytest.fixture(scope="module")
def world():
    w, _, _ = E.documented_world()
    return w


def test_the_declared_range_still_bounds_the_context_exactly(world):
    """Differential anchor: the registered declaration behaves as before (negative and zero nameplates are context_invalid)."""
    k = world.kernel
    for v, invalid in [(Fraction(-5), True), (Fraction(0), True), (Fraction(1), False), (Fraction(2500), False),
                       (Fraction(2501), True)]:
        out = evaluate(k, B.PCT, resource_id=E.D1, now=E.EVALUATED_AT, context={"nameplate_w": ContextValue(v, "W", "t")})
        reasons = {why.value for a in out for _, why, _ in a.unevaluable}
        assert ("context_invalid" in reasons) == invalid, v


def test_a_nan_minimum_can_no_longer_let_a_negative_nameplate_through():
    with pytest.raises(ValueError):
        replace(B.PCT, context=(_context(minimum=NAN),))


# --------------------------------------------------------------------------- corroboration: case-file times are UTC

@pytest.fixture
def chicago_tz():
    old = os.environ.get("TZ")
    os.environ["TZ"] = "America/Chicago"
    time.tzset()
    try:
        yield
    finally:
        if old is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = old
        time.tzset()


@pytest.mark.parametrize("text", ["2026-10-05T12:00:00", "2026-10-05 12:00:00", "2026-10-05T12:00:00.250000", "2026-10-05"])
def test_a_naive_case_time_is_not_read_as_local_time(chicago_tz, text):
    with pytest.raises(ValueError):
        utc(text)


@pytest.mark.parametrize("text, expected", [
    ("2026-10-05T12:00:00Z", datetime(2026, 10, 5, 12, tzinfo=timezone.utc)),
    ("2026-10-05T12:00:00+00:00", datetime(2026, 10, 5, 12, tzinfo=timezone.utc)),
    ("2026-10-05T07:00:00-05:00", datetime(2026, 10, 5, 12, tzinfo=timezone.utc)),
    ("2026-10-05T17:30:00+05:30", datetime(2026, 10, 5, 12, tzinfo=timezone.utc)),
])
def test_offset_case_times_are_still_read_as_utc(chicago_tz, text, expected):
    got = utc(text)
    assert got == expected and got.utcoffset() == timedelta(0)
