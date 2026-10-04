"""B-F2-3 experimental parameters, version 1: the machine-readable form of docs/experiments/02-b-f2-3-specification.md.

Pre-registered (by the commit that pins ``DIGEST`` in tests/corroboration/test_parameters.py as registered) before any
withheld case was generated and before any B-F2-3 detection code was written.  Every value is
derived from the declared synthetic instrument and load models (specification sections 2 to 8), never from a real vendor
specification; the two false-positive rates are measured by the registered simulation (``tools/bf23_false_positives.py``).
A changed value, formula or rule is a version 2, never an edit: ``DIGEST`` is pinned by a test, and the experiment report
records it with the commit that registered it.

Pure arithmetic in exact fractions, plus the declared relations as data.  No I/O, no kernel.
"""
from __future__ import annotations

import hashlib
import json
from fractions import Fraction as F

VERSION = 1

# --------------------------------------------------------------------------- instrument models (section 3)
SUBJECT_CURRENT_GAIN = F(15, 1000)          # CW-3 current-sense gain error bound
SUBJECT_VOLTAGE_GAIN = F(4, 1000)           # CW-3 voltage-sense gain error bound
SUBJECT_ACCURACY = F(2, 100)                # a_s: total power gain error bound (the product is within 1.906 %)
SUBJECT_CLOCK_OFFSET_S = 5                  # o_s
SUBJECT_PERIOD_S = 120                      # p: sampling period
SUBJECT_BATCH = 5                           # B: samples per frame; a frame is sent with its last sample
SUBJECT_DELIVERY_BOUND_S = 120              # vendor bound on delivery after TB
SUBJECT_CURRENT_QUANTUM_A = F(1, 100)       # IC: 0.01 A per count
SUBJECT_VOLTAGE_QUANTUM_V = F(1, 10)        # VL: 0.1 V per count
REFERENCE_CURRENT_GAIN = F(3, 1000)         # RM-1 current-sense gain error bound
REFERENCE_VOLTAGE_GAIN = F(19, 10000)       # RM-1 voltage-sense gain error bound
REFERENCE_ACCURACY = F(5, 1000)             # a_m: class 0.5 (the product is within 0.4906 %)
REFERENCE_RESOLUTION_W = F(1)               # r_m
REFERENCE_WINDOW_S = 60                     # end-anchored mean; window ends exactly on whole minutes of the meter clock
REFERENCE_CLOCK_OFFSET_S = 2                # o_m
REFERENCE_DELIVERY_S = 30                   # live bound: received within 30 s (+ o_m) of the window end
SIMULATED_DELIVERY_S = (1, 10)              # genuine delivery delay drawn in the simulations, both instruments

# --------------------------------------------------------------------------- the load process (section 2)
IDLE_LEVEL_W = (F(30), F(70))
RUNNING_LEVEL_W = (F(1000), F(3200))
STARTING_MAX_S, STARTING_MAX_W = 20, F(2400)
WINDOW_MEAN_RELATIVE = F(5, 1000)           # u: 60 s window means are P_L (1 + u_w) + v_w, |u_w| <= 0.5 %
WINDOW_MEAN_ABSOLUTE_W = F(2)               # v:                                            |v_w| <= 2 W
LOAD_CONSTANCY = F(1, 100)                  # lambda: an instant is P_w (1 + e) + a, |e| <= 1 %
LOAD_CONSTANCY_ABSOLUTE_W = F(3)            # lambda_abs:                         |a| <= 3 W
STEADY_SPAN = ("no level change between the CW-3 samples adjacent to the subject, nor inside the meter windows ending "
               "t_r* - 60 s, t_r* and t_r* + 60 s")      # a sample's applicability (section 2); A-8 and A-9 check it
VOLTAGE_LEVEL_V = (F(225), F(250))
VOLTAGE_WINDOW_RELATIVE = F(2, 1000)        # window means of RMS voltage within +-0.2 % of the level
VOLTAGE_INSTANT_RELATIVE = F(3, 1000)       # instants within +-0.3 % of the window mean
POWER_FACTOR_RUNNING = (F(80, 100), F(95, 100))
POWER_FACTOR_IDLE = F(90, 100)
POWER_FACTOR_CASE_RELATIVE = F(5, 1000)     # constant within +-0.5 % over a case

# --------------------------------------------------------------------------- alignment, liveness, applicability (section 4)
CONTAINMENT_MARGIN_S = SUBJECT_CLOCK_OFFSET_S + REFERENCE_CLOCK_OFFSET_S          # 7 s at both ends of the window
LIVE_AFTER_END_S = REFERENCE_DELIVERY_S + REFERENCE_CLOCK_OFFSET_S                # 32 s
LIVE_BEFORE_END_S = REFERENCE_CLOCK_OFFSET_S                                      # 2 s
FROZEN_RUN = 4                              # equal values in this many consecutive grid windows ending at the reference's
GUARD_STATES = ("running", "idle")          # co-sampled states the relation applies to; any other is outside applicability

# --------------------------------------------------------------------------- tolerance (section 5)
TOLERANCE_COEFFICIENT = (SUBJECT_ACCURACY * (1 + LOAD_CONSTANCY) + LOAD_CONSTANCY + REFERENCE_ACCURACY) / (1 - REFERENCE_ACCURACY)

# --------------------------------------------------------------------------- discrimination (section 6)
S_MIN = F(10, 100)
ALTERNATIVE_W_PER_COUNT = (F(25), F(1), F(1000))         # 25 W, 1 W and 1 kW per count
ALTERNATIVE_PCT_OF_NAMEPLATE = True                       # and 1 % of the plan's NP per count
NAMEPLATE_RANGE_W = (F(1000), F(2500))                    # a plan's NP context (B-F2-1 v1 allows at most 2500 W)

# --------------------------------------------------------------------------- independence (section 7)
REQUIRED_INDEPENDENCE = "evidenced"
LEVELS = ("same_source", "different_measurand", "shared_lineage", "undetermined", "asserted", "evidenced")    # weakest first
R5_PAIRS = 8                                # n: aligned pairs, windows ending at or before the subject's
R5_REQUIRED = 7                             # k: pairs that must share one constant multiple
R5_RANK_LAGS = tuple(range(10))             # receipt-rank lags: the L-th most recent received sample, window start to receipt
R5_SAMPLE_LAGS = tuple(range(1, 10))        # sample lags: the sample L positions before the aligned one, by instant
R5_DISTINCT = 3                             # decisive only if the n reference readings take at least this many values
R5_ROUNDING_W = REFERENCE_RESOLUTION_W / 2  # rho
GENERIC_MODULES = ("guppi.kernel", "guppi.sources._wire")       # R-2b: shared generic helpers that do not count
WITHHOLDING_RESIDUALS = ("same_actor", "nameplate_claim_differs")

# The registered simulation (seed, installations per cell) and its results, specification section 7.  Columns: readings,
# load, quantum, fraction not decisive, fraction values_derived among decisive assessments, fraction frozen, fraction refused
# by any of the three.  Exactly as printed by ``python3 tools/bf23_false_positives.py``.
SIMULATION_SEED, SIMULATION_TRIALS = 20261004, 4000
SIMULATION_RESULTS = (
    ('genuine', '40 W', '25 W', '0.0143', '0.06467', '0.01350', '0.08925'),
    ('genuine', '40 W', '1 W', '0.0150', '0.11371', '0.01450', '0.13800'),
    ('genuine', '1000 W', '25 W', '0.0000', '0.00025', '0.00050', '0.00075'),
    ('genuine', '1000 W', '10 W', '0.0000', '0.00050', '0.00175', '0.00225'),
    ('genuine', '1850 W', '25 W', '0.0000', '0.00000', '0.00000', '0.00000'),
    ('genuine', '1850 W', '10 W', '0.0000', '0.00000', '0.00025', '0.00025'),
    ('genuine', '2400 W', '25 W', '0.0000', '0.00000', '0.00025', '0.00025'),
    ('genuine', '2400 W', '10 W', '0.0000', '0.00000', '0.00000', '0.00000'),
    ('genuine', '3000 W', '25 W', '0.0000', '0.00000', '0.00025', '0.00025'),
    ('echo aligned:0', '1850 W', '25 W', '0.6290', '1.00000', '0.25525', '1.00000'),
    ('echo aligned:0', '1850 W', '10 W', '0.0165', '1.00000', '0.05525', '1.00000'),
    ('echo rank:0', '1850 W', '25 W', '0.9740', '1.00000', '0.79075', '1.00000'),
    ('echo rank:0', '1850 W', '10 W', '0.8245', '1.00000', '0.68350', '1.00000'),
    ('echo rank:1', '1850 W', '25 W', '0.9685', '1.00000', '0.78775', '1.00000'),
    ('echo rank:1', '1850 W', '10 W', '0.8193', '1.00000', '0.68575', '1.00000'),
    ('echo rank:4', '1850 W', '25 W', '0.9675', '1.00000', '0.79675', '1.00000'),
    ('echo rank:4', '1850 W', '10 W', '0.8193', '1.00000', '0.69825', '1.00000'),
    ('echo rank:9', '1850 W', '25 W', '0.9698', '1.00000', '0.79850', '1.00000'),
    ('echo rank:9', '1850 W', '10 W', '0.8175', '1.00000', '0.67725', '1.00000'),
    ('echo lag:4', '1850 W', '25 W', '0.6160', '1.00000', '0.25975', '1.00000'),
    ('echo lag:4', '1850 W', '10 W', '0.0165', '1.00000', '0.05025', '1.00000'),
    ('echo lag:9', '1850 W', '25 W', '0.6210', '1.00000', '0.27100', '1.00000'),
    ('echo lag:9', '1850 W', '10 W', '0.0138', '1.00000', '0.04875', '1.00000'),
    ('echo early:0', '1850 W', '25 W', '0.9690', '1.00000', '0.89075', '1.00000'),
    ('echo early:0', '1850 W', '10 W', '0.8107', '1.00000', '0.84400', '1.00000'),
    ('echo dither:0', '1850 W', '25 W', '0.4155', '0.06630', '0.09950', '0.49875'),
    ('echo dither:0', '1850 W', '10 W', '0.1603', '0.06698', '0.08025', '0.27350'),
    ('echo rank:0, CW-3 delivery up to 120 s', '1850 W', '25 W', '0.9680', '1.00000', '0.83725', '1.00000'),
    ('echo rank:0, CW-3 delivery up to 120 s', '1850 W', '10 W', '0.8195', '1.00000', '0.77475', '1.00000'),
    ('echo rank:4, CW-3 delivery up to 120 s', '1850 W', '25 W', '0.9685', '1.00000', '0.84275', '1.00000'),
    ('echo rank:4, CW-3 delivery up to 120 s', '1850 W', '10 W', '0.8150', '1.00000', '0.75650', '1.00000'),
    ('echo lag:4 switching to the latest value when that sample is late, CW-3 delivery up to 120 s', '1850 W', '25 W', '0.6733', '0.90589', '0.30700', '0.97450'),
    ('echo lag:4 switching to the latest value when that sample is late, CW-3 delivery up to 120 s', '1850 W', '10 W', '0.0318', '0.80403', '0.08150', '0.82825'),
    ('echo lag:5, CW-3 delivery up to 120 s', '1850 W', '25 W', '0.6208', '1.00000', '0.26225', '1.00000'),
    ('echo lag:5, CW-3 delivery up to 120 s', '1850 W', '10 W', '0.0127', '1.00000', '0.05050', '1.00000'),
)

# --------------------------------------------------------------------------- separation and common response (section 8)
ELEMENTS = ("current_sensor", "voltage_sense")
INSTRUMENTS = ("subject", "reference")
PERTURBATION = {"current_sensor": F(20, 100), "voltage_sense": F(15, 100)}   # kappa: gain change applied at the element
MOVES = {"current_sensor": "current", "voltage_sense": "voltage"}            # the CW-3 property that moves with power
STAYS = {"current_sensor": "voltage", "voltage_sense": "current"}            # the CW-3 property that must not move
CASE_MIN_PERIOD_S = max(300, 3 * SUBJECT_PERIOD_S + 2 * SUBJECT_CLOCK_OFFSET_S)  # 370 s
CASE_MIN_REFERENCE_WINDOWS = 3
CASE_MIN_SUBJECT_SAMPLES = 3
CASE_MIN_READING_W = F(1000)                # every reference reading in a case period
CASE_STEP = F(5, 4)                         # common response: a step of at least 25 % (ratio >= 5/4 or <= 4/5)
CASE_MAX_AGE_S = 30 * 86400
CASE_FRAME_GAP_S = SUBJECT_BATCH * SUBJECT_PERIOD_S + SUBJECT_DELIVERY_BOUND_S   # 720 s: a longer receipt gap is a restart


def case_min_level_w() -> F:
    """The least true running level when every reference reading in a period is at least ``CASE_MIN_READING_W``."""
    return ((CASE_MIN_READING_W - REFERENCE_RESOLUTION_W / 2) / (1 + REFERENCE_ACCURACY) - WINDOW_MEAN_ABSOLUTE_W) / \
        (1 + WINDOW_MEAN_RELATIVE)


def case_deltas() -> dict[str, F]:
    """The relative bound on how far one reading can sit from its true level during a case (section 8): the meter's window
    means, the CW-3's instants of power, voltage and current."""
    level = case_min_level_w()
    u, v, lam, lam_abs = WINDOW_MEAN_RELATIVE, WINDOW_MEAN_ABSOLUTE_W, LOAD_CONSTANCY, LOAD_CONSTANCY_ABSOLUTE_W
    meter = u + v / level
    subject = u + lam * (1 + u) + (v * (1 + lam) + lam_abs) / level
    voltage = (1 + VOLTAGE_WINDOW_RELATIVE) * (1 + VOLTAGE_INSTANT_RELATIVE) - 1
    current = (1 + subject) / ((1 - voltage) * (1 - POWER_FACTOR_CASE_RELATIVE)) - 1
    return {"reference_power": meter, "subject_power": subject, "subject_voltage": voltage, "subject_current": current}


def ratio_interval(numerator: F, denominator: F, delta: F, half_quantum: F) -> tuple[F, F]:
    """Every true level ratio consistent with two observed period means of one instrument (same gain), each within ``delta``
    of its level (relative) and rounded to within ``half_quantum``.  The gain cancels."""
    if denominator - half_quantum <= 0 or numerator - half_quantum < 0:
        raise ValueError("period means must exceed the rounding")
    low = (numerator - half_quantum) / (denominator + half_quantum) * (1 - delta) / (1 + delta)
    high = (numerator + half_quantum) / (denominator - half_quantum) * (1 + delta) / (1 - delta)
    return low, high


def worst_case_low(level: F, kappa: F, delta: F, half_quantum: F = F(1, 2)) -> F:
    """The lowest ``ratio_interval(B, A)`` lower end a reading whose gain moved by ``kappa`` can produce, at a gain-scaled level
    ``level`` (in its own units): B reads ``(1 + kappa) level (1 - delta) - h``, A reads ``level (1 + delta) + h``."""
    return ratio_interval((1 + kappa) * level * (1 - delta) - half_quantum, level * (1 + delta) + half_quantum, delta,
                          half_quantum)[0]


def minimum_responsive_level(kappa: F, delta: F, step: F = F(1, 4)) -> F:
    """The least gain-scaled level (on a grid of ``step``, from one count) at which a reading moved by ``kappa`` always clears 1
    (S-4 for the perturbed instrument; S-6 for a fully shared element)."""
    level = F(1)
    while worst_case_low(level, kappa, delta) <= 1:
        level += step
    return level


def hidden_coupling(kappa: F, delta: F, level: F, step: F = F(1, 1000)) -> F:
    """The largest fraction ``c`` (on a grid of ``step``) of a perturbation ``kappa`` that can reach the other instrument and
    still leave 1 inside its interval in the worst case of the bounded noise (accepted mode partial_coupling_below_epsilon)."""
    c = F(0)
    while worst_case_low(level, (c + step) * kappa, delta) <= 1:
        c += step
    return c


# --------------------------------------------------------------------------- tolerance and guards


def tolerance(reference_w: F, subject_quantum_w: F) -> F:
    """T(R) = q_s/2 + r_m/2 + (1 + a_s) lambda_abs + b (R + r_m/2): the worst-case two-sided tolerance for one pair."""
    return subject_quantum_w / 2 + REFERENCE_RESOLUTION_W / 2 + (1 + SUBJECT_ACCURACY) * LOAD_CONSTANCY_ABSOLUTE_W + \
        TOLERANCE_COEFFICIENT * (reference_w + REFERENCE_RESOLUTION_W / 2)


def step_bound(reference_w: F) -> F:
    """D(R): the most two genuine meter readings of adjacent windows at one level can differ by, given one of them is R."""
    mean = (reference_w + REFERENCE_RESOLUTION_W / 2) / (1 - REFERENCE_ACCURACY)
    level = (mean + WINDOW_MEAN_ABSOLUTE_W) / (1 - WINDOW_MEAN_RELATIVE)
    return (1 + REFERENCE_ACCURACY) * 2 * (WINDOW_MEAN_RELATIVE * level + WINDOW_MEAN_ABSOLUTE_W) + REFERENCE_RESOLUTION_W


# --------------------------------------------------------------------------- vocabulary (section 11)
UNEVALUABLE_CODES = (
    "input_missing", "input_invalid", "input_ambiguous", "unit_mismatch", "context_missing", "context_invalid", "not_aligned",
    "reference_off_grid", "reference_not_live", "receipt_bounded", "steadiness_unverified",
    "outside_applicability:load_constancy", "outside_applicability:clock_offset_bounds", "approval_not_in_force",
    "derivation_unverified", "calibration_sample", "reference_not_admissible",
)
INDEPENDENCE_CODES = (
    "same_source", "adapter_shared", "target_shared", "circular_calibration", "lineage_undeclared", "payload_shared",
    "values_derived", "r5_undetermined", "case_unverifiable", "common_response_failed", "common_response_missing",
    # parametrised: "shared_element:<instrument>.<element>", "separation_missing:<instrument>.<element>"
)
CONSISTENT_CODES = ("not_discriminating", "residual_occurred:same_actor", "residual_occurred:nameplate_claim_differs")
REFUSAL_CODES = ("plan_not_registered", "plan_superseded", "plan_after_reading", "plan_invalid", "reference_not_in_plan",
                 "now_before_horizon")

ACCEPTED_COMMON_MODES = (
    ("firmware_data_path_identity", "the collector path, firmware and device identity are claimed, not authenticated; includes "
                                    "an echo or derived feed that starts after an in-force case with no restart, firmware or "
                                    "mapping change while R-5 cannot refuse it (exact on fewer than k of the n pairs, or not an "
                                    "exact multiple)"),
    ("calibration_lineage", "both calibrations may trace to one flawed standard; case provenance and lineage are free text"),
    ("undeclared_circular_calibration", "a meaning or gain fitted to the partner's readings under honest-looking lineage, or "
                                        "partner-format case payloads the partner never ingested"),
    ("adapter_helper_modules", "helper code shared below the import scan"),
    ("adapter_code_copied", "the partner adapter's code copied into a new module"),
    ("rewiring_while_case_valid", "an element rewired after a case while that case is still in force"),
    ("perturbation_location_asserted", "where a case's perturbation was applied is the case author's claim"),
    ("partial_coupling_below_epsilon", "coupling c of a perturbation into the other instrument at or below hidden_coupling(kappa, "
                                       "delta, G) at the case's own lowest gain-scaled level"),
    ("shared_environment", "a shared environment, e.g. temperature drift of both CTs alike"),
    ("same_quantity_definition", "distortion that moves PWR and total active power alike, or makes them differ"),
    ("wrong_feed_same_steps", "a meter on another feed with a step at the same time whose ratio lies inside the S-7 overlap"),
    ("chance_agreement_within_s_min", "an undeclared rescaling or NP error below s_min, or an additive offset within T"),
    ("dithered_or_smoothed_echo", "an echo that is not an exact multiple, active only outside cases"),
    ("undetected_level_change", "a level change or excursion inside the steady span that A-8 and A-9 do not detect: R shifted "
                                "by up to 2 D(R) (a wrong meaning up to about k 1.13 at 1850 W), or a transient at the subject "
                                "instant (any k)"),
    ("clock_behind", "a device clock running behind true time"),
    ("lost_h_frame", "a restart whose H frame was lost and that left no frame gap"),
    ("commissioning_change", "NP, sampling period or batch size changed without an in-band signal"),
    ("case_selection", "a failing case left out of the declaration (P5)"),
    ("one_actor_two_names", "one actor approving both mappings under two names (P5)"),
    ("forgery", "forged payloads, case files or plan registrations (FW-6)"),
)
ACCEPTED_MODE_EXPECTATION = ("a withheld query built from an accepted mode is expected to be CORROBORATED when it is otherwise "
                             "in-model; it is tabulated as intrinsically unidentifiable, never as a detection or a miss")

# --------------------------------------------------------------------------- the rules, by identifier (sections 4 to 12)
RULES = {
    "A-1": "subject event time: a device-clock instant is required (receipt-bounded: receipt_bounded); TB ahead of receipt by "
           "more than o_s: outside_applicability:clock_offset_bounds",
    "A-2": "reference grid: with no candidate at t_r*, a reading of this reference source known at upto_seq whose end lies "
           "strictly between t_r* - 60 s and t_r* and is not on a whole minute gives reference_off_grid instead of input_missing",
    "A-3": "containment: t_r* = the first whole minute strictly after t_s; aligned iff 7 s <= t_r* - t_s <= 53 s, else not_aligned",
    "A-4": "candidates: this reference source's meter_power_w observations at t_r*, deduplicated by payload sha256; none: "
           "input_missing; several: input_ambiguous; stored invalid: input_invalid; not W: unit_mismatch",
    "A-5": "liveness: received - end <= 32 s and end - received <= 2 s, else reference_not_live",
    "A-6": "frozen: equal values in >= 4 consecutive grid windows ending at t_r*, known at upto_seq: reference_not_live",
    "A-7": "state guard: the co-sampled CW-3 state present (input_missing), valid (input_invalid), and running or idle "
           "(else outside_applicability:load_constancy)",
    "A-8": "CW-3 neighbours: the subject source's state samples immediately before and after t_s, known at upto_seq, equal the "
           "guard state; missing: steadiness_unverified; different: outside_applicability:load_constancy",
    "A-9": "meter neighbours: readings at t_r* - 60 s and t_r* + 60 s present, live, known at upto_seq and within D(R) of R; "
           "missing or not live: steadiness_unverified; beyond D(R): outside_applicability:load_constancy",
    "A-10": "a known violation of A-1 to A-9 is UNEVALUABLE, never CONSISTENT or CONTRADICTED",
    "T-1": "CONTRADICTED iff |lhs - R| > T(R), exact; a gap of exactly T is CONSISTENT",
    "D-1": "discriminating iff lhs x (1 - s_min) and lhs x (1 + s_min) are both CONTRADICTED, each at its own tolerance "
           "T(R, max(q_s, k q_s)), and no declared alternative is classified not_discriminating; lhs = 0 is never discriminating",
    "D-0": "k = correct watts / lhs throughout (Headline 1, wrong_meaning_k, chance_agreement_within_s_min)",
    "D-2": "alternatives: 25, 1 and 1000 W per count, 1 % of the plan NP per count, and every meaning of the subject property in "
           "the subject source's mapping revisions approved at or before upto_seq; k_alt = alt/lhs: exactly 1 equivalent_here; "
           "|k_alt - 1| >= s_min excluded_by_s_min (implied by D-1 at its own quantum k_alt q_s); otherwise not_discriminating",
    "I-1": "R-1 different source, else same_source",
    "I-2": "R-2a adapter identities disjoint (no common [module, qualname], no common module source hash): adapter_shared",
    "I-3": "R-2b no object in the globals of either adapter's identity modules, or of the guppi.* modules they import (not "
           "guppi.kernel.*, guppi.sources._wire), belongs to the partner's identity modules: adapter_shared",
    "I-4": "R-2c the reference mapping targets no (resource, property) any subject-source mapping targets: target_shared",
    "I-5": "R-3a no approval of either source (seq <= upto_seq) records a case payload sha256 equal to a partner raw payload "
           "known at upto_seq: circular_calibration",
    "I-6": "R-3b the declaration states the lineage of the approvals of the mappings that interpreted the subject and the "
           "reference observation; naming the partner source or device: "
           "circular_calibration; missing: lineage_undeclared (undetermined)",
    "I-7": "R-4 over the cases the pair's declaration in force lists: per instrument and element at least one in-force "
           "separation case, no failing in-force case and the element not in the declaration's shared_elements, plus one "
           "in-force passing common-response case: shared_element (failing or declared), separation_missing (asserted), "
           "common_response_failed (different_measurand), common_response_missing (asserted), case_unverifiable (undetermined, "
           "for any listed case that fails S-1, or is in force and fails S-2 to S-5); both element codes name the perturbed "
           "instrument and element",
    "I-8": "R-5a payload sha256 differ: payload_shared",
    "I-9": "R-5b the 8 aligned pairs with windows ending at or before t_r*, known at upto_seq (fewer: r5_undetermined); "
           "hypotheses aligned, rank0..rank9 (every count that was the L-th most recent received sample at some instant from "
           "the window start less o_m to the reading's receipt) and lag1..lag9 (the sample L positions before the aligned one, "
           "by instant); values_derived iff under one hypothesis >= 7 of the 8 intervals "
           "[(R - 0.5)/n, (R + 0.5)/n] share a point; fewer than 3 distinct readings: r5_undetermined",
    "I-10": "levels: same_source < different_measurand < shared_lineage < undetermined < asserted < evidenced; the weakest that "
            "applies wins; only evidenced is admissible; an inadmissible reference: UNEVALUABLE reference_not_admissible with "
            "independence_<level> and every failing check code",
    "I-11": "evaluability: approval_not_in_force, derivation_unverified, calibration_sample (an input payload is a recorded "
            "conformance-case payload or a captured separation-case payload)",
    "S-1": "a case is read with the adapters the named revisions pinned, whatever their status (module_sha256 equal to the "
           "pinned adapter_sha256, else case_unverifiable); its identity derives "
           "from its payloads (resource, CW-3 device, meter, one full FV, one RM-1 fw and boot, times inside the periods); "
           "otherwise case_unverifiable; a case without payloads is an assertion",
    "S-2": "periods A1, B, A2 (common response: A, B) each >= 370 s with >= 3 complete meter windows and >= 3 CW-3 samples; "
           "every reference reading >= 1000 W",
    "S-3": "stationarity: 1 lies in each instrument's power ratio interval (A2 over A1), else case_unverifiable",
    "S-4": "the perturbed instrument's power ratio interval (B over the mean of A1 and A2) lies entirely on kappa's side of 1; "
           "for the CW-3, so does the matching property's",
    "S-5": "the CW-3's non-matching property's interval contains 1",
    "S-6": "the other instrument's power interval contains 1; otherwise the case fails (shared element)",
    "S-7": "common response: valid iff one instrument's point ratio B/A is >= 5/4 or <= 4/5 (else case_unverifiable); passes iff "
           "the two instruments' ratio intervals overlap; fails: common_response_failed",
    "S-8": "in force iff the case ends before the subject, the subject is within 30 days of its end, and between them, known at "
           "upto_seq, no CW-3 restart (H frame, an R frame with SQ = 0 not following SQ = 65535, a reset_reason claim, a receipt "
           "gap > 720 s), device change (a reference reading of another dev, a subject frame of another ID), RM-1 boot change "
           "of the case's meter, firmware change (FV, fw) or mapping change (schema version, revision: a case whose named "
           "revision is no longer the approved one is not in force)",
    "S-9": "any failing in-force case for an element gives shared_element, however many pass; per case the rules run in the "
           "order S-1, S-8 (not in force: ignored), S-2, S-3, S-6 (fails), S-4, S-5, and the first failure decides",
    "C-1": "corroborates iff admissible, CONSISTENT, discriminating and no residual occurred",
    "C-2": "residuals: same_actor (equal actor strings of the approvals of the mappings that interpreted the subject and the "
           "reference); nameplate_claim_differs (% binding: the "
           "latest device NP claim, valid or not, at or before the subject's event time, known at upto_seq, differs from the plan NP)",
    "C-3": "Standing: CONTRADICTED (any B-F2-1 or admissible B-F2-3 assessment implicating the sample) > CORROBORATED (the "
           "sample is the subject of a corroborating assessment) > UNCORROBORATED (any CONSISTENT) > UNEVALUABLE",
    "C-4": "standing_at evaluates its registered plan itself at one upto_seq and one now; the plan in force for (resource, "
           "subject source) is the latest registered at or before upto_seq; it refuses: plan_not_registered (not registered at "
           "or before upto_seq), plan_superseded (another plan is in force), plan_after_reading (registered after a raw of any "
           "source that yields meter_power_w on the resource), "
           "plan_invalid (another parameters digest, an unknown relation digest, or NP outside 1000 to 2500 W), "
           "reference_not_in_plan, now_before_horizon (now earlier than the receipt of a raw known at upto_seq)",
    "C-6": "the declaration in force for a pair at upto_seq is the highest version registered at or before upto_seq",
    "E-1": "step 1 checks a rule only when its inputs exist: the subject first (input_missing, input_ambiguous, input_invalid, "
           "receipt_bounded; if any applies it alone is reported); then A-1, A-3, A-7, A-8 (guard valid), I-11 for the subject; "
           "when A-3 holds A-4 with A-2; with one valid candidate in W, A-5, A-6, A-9 and I-11 for the reference; inputs whose "
           "mapping is not approved at upto_seq or not valid at the sample time give approval_not_in_force, never input_missing; "
           "every other evidence read (the A-6 run, A-8 and A-9 neighbours, R-5 pairs, S-8) includes such observations",
    "E-2": "step 2: when I-1 fails, same_source alone; otherwise I-2 to I-9 all run and every failing code is listed; steps 4 "
           "and 5 both run on a CONSISTENT outcome and every applicable code is listed",
    "E-3": "the subject sample: the subject source's observations of the property at the device-clock instant, latest "
           "interpretation known at upto_seq; identical payloads collapse to the earliest received; different values give "
           "input_ambiguous; equal values from different payloads collapse to the earliest received; with none at the instant, a "
           "receipt-bounded observation whose event-time interval contains it gives receipt_bounded, otherwise input_missing",
    "C-5": "no B-F2-3 output reaches B-F2-5; guppi.eligibility never imports guppi.corroboration",
}

# --------------------------------------------------------------------------- the declared relations (section 10)
_ASSUMPTIONS = (
    ("same_measurand", "Both instruments measure the one feed of this compressor."),
    ("same_quantity_definition", "PWR, computed from the sensed current, voltage and phase angle, equals total active power."),
    ("load_constancy", "The instant is within lambda x P_w + lambda_abs of the meter window's mean (section 2), evidenced by "
                       "the state guard and the steadiness checks."),
    ("clock_offset_bounds", "The CW-3 clock is within 5 s of true time and the meter clock within 2 s."),
    ("subject_accuracy", "The CW-3's power gain error is within 2 %, its rounding within half a count."),
    ("reference_accuracy", "The meter's power gain error is within 0.5 %, its rounding within 0.5 W."),
    ("reference_meaning", "meter_power_w is the 60 s end-anchored mean real power in W."),
)
_NOT_DISTINGUISHED = (
    "the subject's meaning changed", "the device's NP differs from the context", "a meter error, or a changed meter meaning",
    "a different measurand or quantity definition", "a load change the guards missed", "a clock offset beyond its bound",
    "the CW-3's current or voltage sensing", "a reference derived from the subject, or not independent of it",
)


def _relation(binding: str) -> dict:
    pct = binding == "pct"
    return {
        "relation_id": "electrical_reference.power_vs_reference_meter." + ("power_pct_of_nameplate" if pct else "power_w"),
        "version": 1,
        "statement": ("power_pct_of_nameplate x nameplate_w / 100" if pct else "power_w") + " agrees with meter_power_w within T(R)",
        "subject": {"property": "power_pct_of_nameplate" if pct else "power_w", "unit": "%" if pct else "W",
                    "source": "the subject source"},
        "reference": {"property": "meter_power_w", "unit": "W", "source": "the reference source assessed"},
        "guard": {"property": "state", "co_sampled_with": "subject", "states": list(GUARD_STATES)},
        "context": [["nameplate_w", "W", str(NAMEPLATE_RANGE_W[0]), str(NAMEPLATE_RANGE_W[1])]] if pct else [],
        "subject_quantum": "nameplate_w / 100" if pct else "the subject mapping's watts per count",
        "sidedness": "two_sided", "tolerance": "T(R)", "alignment": "within_window",
        "required_independence": REQUIRED_INDEPENDENCE,
        "assumptions": [list(a) for a in _ASSUMPTIONS] + ([["nameplate_context", "The plan's NP is the NP programmed in the "
                                                             "device (PWR's divisor)."]] if pct else []),
        "not_distinguished": list(_NOT_DISTINGUISHED),
    }


RELATIONS = {"pct": _relation("pct"), "w": _relation("w")}


def _canon(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def relation_digest(binding: str) -> str:
    return hashlib.sha256(_canon(RELATIONS[binding])).hexdigest()


def record() -> dict:
    s = str
    deltas = case_deltas()
    return {
        "version": VERSION,
        "subject": {"current_gain": s(SUBJECT_CURRENT_GAIN), "voltage_gain": s(SUBJECT_VOLTAGE_GAIN), "accuracy": s(SUBJECT_ACCURACY),
                    "clock_offset_s": SUBJECT_CLOCK_OFFSET_S, "period_s": SUBJECT_PERIOD_S, "batch": SUBJECT_BATCH,
                    "delivery_bound_s": SUBJECT_DELIVERY_BOUND_S, "current_quantum_a": s(SUBJECT_CURRENT_QUANTUM_A),
                    "voltage_quantum_v": s(SUBJECT_VOLTAGE_QUANTUM_V)},
        "reference": {"current_gain": s(REFERENCE_CURRENT_GAIN), "voltage_gain": s(REFERENCE_VOLTAGE_GAIN),
                      "accuracy": s(REFERENCE_ACCURACY), "resolution_w": s(REFERENCE_RESOLUTION_W), "window_s": REFERENCE_WINDOW_S,
                      "clock_offset_s": REFERENCE_CLOCK_OFFSET_S, "delivery_s": REFERENCE_DELIVERY_S},
        "simulated_delivery_s": list(SIMULATED_DELIVERY_S),
        "load": {"idle_w": [s(x) for x in IDLE_LEVEL_W], "running_w": [s(x) for x in RUNNING_LEVEL_W],
                 "starting": [STARTING_MAX_S, s(STARTING_MAX_W)], "u": s(WINDOW_MEAN_RELATIVE), "v_w": s(WINDOW_MEAN_ABSOLUTE_W),
                 "lambda": s(LOAD_CONSTANCY), "lambda_abs_w": s(LOAD_CONSTANCY_ABSOLUTE_W), "steady_span": STEADY_SPAN,
                 "voltage_v": [s(x) for x in VOLTAGE_LEVEL_V], "voltage_window": s(VOLTAGE_WINDOW_RELATIVE),
                 "voltage_instant": s(VOLTAGE_INSTANT_RELATIVE), "pf_running": [s(x) for x in POWER_FACTOR_RUNNING],
                 "pf_idle": s(POWER_FACTOR_IDLE), "pf_case": s(POWER_FACTOR_CASE_RELATIVE)},
        "alignment": {"containment_margin_s": CONTAINMENT_MARGIN_S, "live_after_end_s": LIVE_AFTER_END_S,
                      "live_before_end_s": LIVE_BEFORE_END_S, "frozen_run": FROZEN_RUN, "guard_states": list(GUARD_STATES),
                      "step_bound": "(1 + a_m) 2 (u P_L + v) + r_m, P_L = ((R + r_m/2)/(1 - a_m) + v)/(1 - u)"},
        "tolerance": {"formula": "q_s/2 + r_m/2 + (1 + a_s) lambda_abs + b (R + r_m/2)", "b": s(TOLERANCE_COEFFICIENT)},
        "discrimination": {"s_min": s(S_MIN), "w_per_count": [s(x) for x in ALTERNATIVE_W_PER_COUNT],
                           "pct_of_nameplate": ALTERNATIVE_PCT_OF_NAMEPLATE, "nameplate_w": [s(x) for x in NAMEPLATE_RANGE_W]},
        "independence": {"required": REQUIRED_INDEPENDENCE, "levels": list(LEVELS), "r5_pairs": R5_PAIRS, "r5_required": R5_REQUIRED,
                         "r5_lags": list(R5_RANK_LAGS), "r5_sample_lags": list(R5_SAMPLE_LAGS), "r5_distinct": R5_DISTINCT, "r5_rounding_w": s(R5_ROUNDING_W),
                         "generic_modules": list(GENERIC_MODULES), "withholding_residuals": list(WITHHOLDING_RESIDUALS),
                         "simulation": {"seed": SIMULATION_SEED, "trials": SIMULATION_TRIALS,
                                        "results": [list(map(str, row)) for row in SIMULATION_RESULTS]}},
        "separation": {"elements": list(ELEMENTS), "perturbation": {k: s(x) for k, x in PERTURBATION.items()}, "moves": MOVES,
                       "stays": STAYS, "min_period_s": CASE_MIN_PERIOD_S, "min_reference_windows": CASE_MIN_REFERENCE_WINDOWS,
                       "min_subject_samples": CASE_MIN_SUBJECT_SAMPLES, "min_reading_w": s(CASE_MIN_READING_W),
                       "step": s(CASE_STEP), "max_age_s": CASE_MAX_AGE_S, "frame_gap_s": CASE_FRAME_GAP_S,
                       "deltas": {k: s(x) for k, x in deltas.items()},
                       "ratio_interval": "[(x_n - h)/(x_d + h) (1 - d)/(1 + d), (x_n + h)/(x_d - h) (1 + d)/(1 - d)]"},
        "vocabulary": {"unevaluable": list(UNEVALUABLE_CODES), "independence": list(INDEPENDENCE_CODES),
                       "consistent": list(CONSISTENT_CODES), "refusal": list(REFUSAL_CODES)},
        "accepted_common_modes": [list(m) for m in ACCEPTED_COMMON_MODES], "accepted_mode_expectation": ACCEPTED_MODE_EXPECTATION,
        "rules": RULES,
        "relations": {k: relation_digest(k) for k in sorted(RELATIONS)},
    }


DIGEST = hashlib.sha256(_canon(record())).hexdigest()
