"""B-F2-3's registered parameters (docs/experiments/02-b-f2-3-specification.md, version 1): pinned, and every derived number the
specification quotes reproduced from ``guppi.corroboration.parameters``.

A failure here means the parameters changed after registration (that is a version 2, never an edit) or the specification
quotes a number its own formulas do not give.
"""
from __future__ import annotations

import re
from fractions import Fraction as F
from pathlib import Path

import pytest

from guppi.corroboration import parameters as P

ROOT = Path(__file__).resolve().parents[2]
SPEC = (ROOT / "docs" / "experiments" / "02-b-f2-3-specification.md").read_text()

REGISTERED_DIGEST = "8e80ced07c018661584502cef9064c497c9176aa37f6ed35c46aace6eb1af860"            # the version 1 candidate; re-pinned at registration


def test_the_registered_parameters_are_pinned():
    assert P.VERSION == 1
    assert P.DIGEST == REGISTERED_DIGEST


def test_the_relation_declarations_are_pinned_and_quoted():
    for binding in ("pct", "w"):
        assert P.relation_digest(binding) in SPEC
        assert P.record()["relations"][binding] == P.relation_digest(binding)
    assert P.RELATIONS["pct"]["context"] == [["nameplate_w", "W", "1000", "2500"]]
    assert P.RELATIONS["w"]["context"] == []


@pytest.mark.parametrize("reading, coarse, ten, fine", [(40, "17.49", "9.99", "5.49"), (200, "23.15", "15.65", "11.15"),
                                                        (1000, "51.45", "43.95", None), (1850, "81.52", "74.02", None),
                                                        (2950, "120.44", None, None)])
def test_the_tolerance_table(reading, coarse, ten, fine):
    """None: PWR saturates (255 counts) before that reading at that quantum, so the specification shows no tolerance."""
    assert P.TOLERANCE_COEFFICIENT == F(176, 4975)
    row = next(line for line in SPEC.splitlines() if line.startswith(f"| {reading} W | "))
    cells = [c.strip().strip("*") for c in row.strip().strip("|").split("|")][1:]
    for cell, quantum, expected in zip(cells, (F(25), F(10), F(1)), (coarse, ten, fine)):
        if expected is None:
            assert cell == "(saturated)" and reading > 254 * quantum
        else:
            assert f"{float(P.tolerance(F(reading), quantum)):.2f}" == expected and cell.startswith(f"{expected} W")


def _floor(quantum: F, guaranteed: bool) -> int:
    reading = 1
    while True:
        t, t_up = P.tolerance(F(reading), quantum), P.tolerance(F(reading), (1 + P.S_MIN) * quantum)
        if (P.S_MIN * (reading - t) > 2 * t + P.S_MIN * quantum / 2) if guaranteed else (P.S_MIN * reading > t_up):
            return reading
        reading += 1


def test_the_discrimination_floors_and_the_choice_of_s_min():
    floors = [(_floor(q, False), _floor(q, True)) for q in (F(25), F(10), F(1))]
    assert floors == [(269, 1362), (141, 721), (64, 336)]
    assert "| Possible (gap 0): `s_min·R > T(R, (1 + s_min)·q_s)` | 269 W | 141 W | 64 W |" in SPEC
    assert "| Guaranteed for any gap within T: `s_min·(R − T) > 2T + s_min·q_s/2` | 1362 W | 721 W | 336 W (beyond its 254 W range) |" in SPEC
    t = P.tolerance(F(1850), F(25))
    needed = 2 * t / (1850 - t - F(25, 2))
    assert f"{float(needed) * 100:.2f}" == "9.29" and needed < P.S_MIN
    assert all(P.tolerance(F(r), F(25)) >= P.S_MIN * r for r in range(30, 71))          # idle never corroborates


def test_contradicting_both_endpoints_contradicts_every_larger_rescaling():
    """Section 6: with each hypothesis at its own quantum, contradicting k = 1 +- s_min contradicts every |k - 1| >= s_min."""
    for q in (F(25), F(1), F(2272, 100)):
        for count in range(1, 140, 3):
            lhs = count * q
            for reading in range(max(1, int(lhs * F(8, 10))), int(lhs * F(12, 10)) + 2, 7):
                r = F(reading)
                t = lambda k: P.tolerance(r, max(q, k * q))                                    # noqa: E731
                if abs(lhs - r) > t(F(1)):
                    continue
                if all(abs(k * lhs - r) > t(k) for k in (1 - P.S_MIN, 1 + P.S_MIN)):
                    for k in (F(1, 25), F(1, 2), F(8, 10), F(89, 100), F(111, 100), F(5, 4), F(25), F(1000)):
                        assert abs(k * lhs - r) > t(k), (q, count, reading, k)


def test_the_alternative_band_for_25_w_per_count_under_the_pct_binding():
    within = [np for np in range(1000, 2501) if 0 < abs(F(2500, np) - 1) < P.S_MIN]
    assert (within[0], within[-1]) == (2273, 2499)


@pytest.mark.parametrize("reading, bound", [(1850, "23.83"), (1000, "15.20"), (40, "5.45")])
def test_the_step_bound(reading, bound):
    assert f"{float(P.step_bound(F(reading))):.2f}" == bound and f"{bound} W at" in SPEC


def test_the_phase_dead_zone():
    def aligned(second: int) -> bool:
        gap = 60 - second if second else 60
        return P.CONTAINMENT_MARGIN_S <= gap <= 60 - P.CONTAINMENT_MARGIN_S
    dead = [s for s in range(60) if not aligned(s)]
    assert dead == [0, 1, 2, 3, 4, 5, 6, 54, 55, 56, 57, 58, 59] and aligned(30)


def test_the_case_deltas_and_minimum_level():
    assert f"{float(P.case_min_level_w()):.2f}" == "987.59"
    shown = {k: f"{float(v) * 100:.4f} %" for k, v in P.case_deltas().items()}
    assert shown == {"reference_power": "0.7025 %", "subject_power": "2.0133 %", "subject_voltage": "0.5006 %",
                     "subject_current": "3.0418 %"}
    for value in shown.values():
        assert value in SPEC
    assert P.CASE_MIN_PERIOD_S == 370 and P.CASE_FRAME_GAP_S == 720


def test_the_separation_levels_and_hidden_coupling():
    d = P.case_deltas()
    levels = {element: (P.minimum_responsive_level(kappa, d["subject_power"]), P.minimum_responsive_level(kappa, d["reference_power"]),
                        P.minimum_responsive_level(kappa, d["subject_" + P.MOVES[element]]))
              for element, kappa in P.PERTURBATION.items()}
    assert levels == {"current_sensor": (18, 12, F(121, 4)), "voltage_sense": (F(127, 4), F(67, 4), F(63, 4))}
    # A case at the 1000 W reading floor meets every level, for every quantum up to 25 W per count (NP up to 2500 W).
    lowest_counts = P.case_min_level_w() * (1 - P.SUBJECT_ACCURACY) / 25
    assert all(lowest_counts >= s and P.case_min_level_w() * (1 - P.REFERENCE_ACCURACY) >= m for s, m, _ in levels.values())
    floor_meter = P.case_min_level_w() * (1 - P.REFERENCE_ACCURACY)
    floor_cw3 = lambda q: P.case_min_level_w() * (1 - P.SUBJECT_ACCURACY) / q              # noqa: E731
    levels_quoted = (("reference_power", floor_meter), ("reference_power", F(1850)), ("subject_power", floor_cw3(25)),
                     ("subject_power", floor_cw3(10)), ("subject_power", F(74)), ("subject_power", F(185)))
    hidden = {element: tuple(f"{float(P.hidden_coupling(kappa, d[k], level)) * 100:.1f}" for k, level in levels_quoted)
              for element, kappa in P.PERTURBATION.items()}
    assert hidden == {"current_sensor": ("15.2", "14.7", "68.8", "52.6", "56.0", "47.5"),
                      "voltage_sense": ("20.3", "19.7", "91.7", "70.2", "74.6", "63.4")}
    for ct, vt in zip(hidden["current_sensor"], hidden["voltage_sense"]):
        assert f"| c = {ct} % | c = {vt} % |" in SPEC


def test_a_genuine_case_always_passes_its_ratio_checks():
    """Spot-check the derivation's claim: every genuine reading inside its bounds gives an interval containing the true ratio."""
    d, h = P.case_deltas()["subject_power"], F(1, 2)
    for level in (F(39), F(74), F(1850)):
        for a in (1 - d, 1, 1 + d):
            for b in (1 - d, 1, 1 + d):
                for ra in (-h, 0, h):
                    for rb in (-h, 0, h):
                        low, high = P.ratio_interval(level * b + rb, level * a + ra, d, h)
                        assert low <= 1 <= high


def test_the_registered_simulation_is_the_one_quoted():
    rows = [tuple(c.strip() for c in line.strip().strip("|").split("|")) for line in SPEC.splitlines()
            if line.startswith(("| genuine |", "| echo "))]
    assert rows == list(P.SIMULATION_RESULTS) and len(rows) == len(P.SIMULATION_RESULTS)
    assert (P.SIMULATION_SEED, P.SIMULATION_TRIALS) == (20261004, 4000) and "seed 20261004" in SPEC


def test_every_rule_mode_and_code_is_in_the_specification():
    for rule in P.RULES:
        assert re.search(rf"\b{re.escape(rule)}\b", SPEC), rule
    section9 = SPEC[SPEC.index("## 9."):SPEC.index("## 10.")]
    for name, _ in P.ACCEPTED_COMMON_MODES:
        assert f"| `{name}` |" in section9, name
    for code in (*P.UNEVALUABLE_CODES, *P.INDEPENDENCE_CODES, "not_discriminating"):
        assert code.split(":")[0] in SPEC, code
    assert P.LEVELS == ("same_source", "different_measurand", "shared_lineage", "undetermined", "asserted", "evidenced")


def test_a_meter_on_another_feed_fails_the_common_response_case():
    """S-7: at the case floor and 25 W per count, a true 25 % step keeps the CW-3's interval above 1.10, and a meter that saw
    no step keeps its interval below 1.031, so the intervals cannot overlap."""
    d, h = P.case_deltas(), F(1, 2)
    cw3_level = P.case_min_level_w() * (1 - P.SUBJECT_ACCURACY) / 25
    low = P.ratio_interval(P.CASE_STEP * cw3_level * (1 - d["subject_power"]) - h, cw3_level * (1 + d["subject_power"]) + h,
                           d["subject_power"], h)[0]
    meter_level = P.case_min_level_w() * (1 - P.REFERENCE_ACCURACY)
    high = P.ratio_interval(meter_level * (1 + d["reference_power"]) + h, meter_level * (1 - d["reference_power"]) - h,
                            d["reference_power"], h)[1]
    assert low > F(110, 100) > F(1031, 1000) > high
