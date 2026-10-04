"""R-5's registered value checks (``guppi.corroboration.derivation``; specification section 7): exact, and catching what they
claim to catch."""
from __future__ import annotations

import random
from fractions import Fraction as F

from guppi.corroboration import parameters as P
from guppi.corroboration.derivation import decisive, frozen_run, multiple_intervals, stabbing_depth, values_derived


def test_stabbing_counts_labels_once_and_treats_intervals_as_closed():
    assert stabbing_depth([(F(0), F(1), 0), (F(1), F(2), 1), (F(2), F(3), 2)]) == 2      # touching ends share a point
    assert stabbing_depth([(F(0), F(1), 0), (F(0), F(1), 0), (F(0), F(1), 1)]) == 2      # one label counts once
    assert stabbing_depth([(F(0), F(1), 0), (F(2), F(3), 1)]) == 1
    assert multiple_intervals(F(10), F(0), F(1, 2)) is None                              # a zero count constrains nothing


def _rows(references, counts, hypothesis="aligned"):
    return [(r, {hypothesis: [n]}) for r, n in zip(references, counts)]


def test_an_echo_of_any_constant_multiple_is_derived():
    rng = random.Random(7)
    for multiple in (F(25), F(2500, 100), F(18), F(1)):
        counts = [F(rng.randrange(40, 120)) for _ in range(P.R5_PAIRS)]
        references = [F(round(multiple * n)) for n in counts]
        assert values_derived(_rows(references, counts), required=P.R5_REQUIRED, rho=P.R5_ROUNDING_W) == "aligned"


def test_a_lagged_echo_is_found_under_its_lag_only():
    counts = [F(n) for n in (70, 71, 74, 73, 72, 75, 76, 74, 73, 77)]
    references = [25 * counts[i - 2] for i in range(2, 10)]
    rows = [(references[i], {"aligned": [counts[i + 2]], "rank2": [counts[i]]}) for i in range(8)]
    assert values_derived(rows, required=7, rho=F(1, 2)) == "rank2"


def test_genuine_readings_are_not_derived():
    counts = [F(n) for n in (74, 74, 75, 73, 74, 74, 75, 74)]                 # 25 W per count around 1850 W
    references = [F(n) for n in (1852, 1838, 1861, 1847, 1843, 1856, 1849, 1840)]
    assert decisive(references, distinct=P.R5_DISTINCT)
    assert values_derived(_rows(references, counts), required=P.R5_REQUIRED, rho=P.R5_ROUNDING_W) is None


def test_the_decisiveness_gate():
    assert not decisive([F(1850)] * 6 + [F(1851)] * 2, distinct=3)
    assert decisive([F(1850), F(1851), F(1852)], distinct=3)


def test_the_frozen_run_ends_at_the_last_window():
    assert frozen_run([F(1), F(2), F(2), F(2), F(2)]) == 4
    assert frozen_run([F(2), F(2), F(2), F(2), F(3)]) == 1                     # an earlier run does not count
    assert frozen_run([F(2), F(2), None, F(2), F(2)]) == 2                     # a missing window ends a run
    assert frozen_run([F(2), None]) == 0 and frozen_run([]) == 0
