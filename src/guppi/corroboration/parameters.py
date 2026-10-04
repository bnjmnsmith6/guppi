"""B-F2-3 experimental parameters, version 1: the machine-readable form of docs/experiments/02-b-f2-3-specification.md.

Pre-registered before any withheld case was generated.  Every value is derived from the declared synthetic instrument models
(specification sections 3 to 8), never from a real vendor specification.  A changed value or formula is a version 2, never an
edit: ``DIGEST`` is pinned by a test, and the experiment report records it with the commit that registered it.

Pure arithmetic in exact fractions; no I/O and no knowledge of any source, resource or property name.
"""
from __future__ import annotations

import hashlib
import json
from fractions import Fraction as F

VERSION = 1

# --------------------------------------------------------------------------- instrument models (specification section 3)
SUBJECT_CURRENT_GAIN = F(15, 1000)          # CW-3 current-sense gain error bound
SUBJECT_VOLTAGE_GAIN = F(4, 1000)           # CW-3 voltage-sense gain error bound
SUBJECT_ACCURACY = F(2, 100)                # a_s: total power gain error bound (the product is within 1.906 %)
SUBJECT_CLOCK_OFFSET_S = 5                  # o_s
REFERENCE_CURRENT_GAIN = F(3, 1000)         # RM-1 current-sense gain error bound
REFERENCE_VOLTAGE_GAIN = F(19, 10000)       # RM-1 voltage-sense gain error bound
REFERENCE_ACCURACY = F(5, 1000)             # a_m: class 0.5 (the product is within 0.4906 %)
REFERENCE_RESOLUTION_W = F(1)               # r_m
REFERENCE_WINDOW_S = 60                     # end-anchored mean on the meter clock; window ends on whole minutes
REFERENCE_CLOCK_OFFSET_S = 2                # o_m
REFERENCE_DELIVERY_S = 30                   # live bound: received within 30 s of the window end

# --------------------------------------------------------------------------- load and alignment (section 4)
LOAD_CONSTANCY = F(1, 100)                  # lambda
SETTLE_AFTER_STATE_CHANGE_S = 60
CONTAINMENT_MARGIN_S = SUBJECT_CLOCK_OFFSET_S + REFERENCE_CLOCK_OFFSET_S                       # 7 s
MAX_SKEW_S = REFERENCE_WINDOW_S + 2 * REFERENCE_CLOCK_OFFSET_S + 2 * SUBJECT_CLOCK_OFFSET_S      # 74 s
FROZEN_RUN = 4                              # the same value in this many consecutive windows of the meter grid
GUARD_STATES = ("running", "idle")          # a co-sampled state the relation applies to; "starting" is outside applicability

# --------------------------------------------------------------------------- tolerance (section 5)
TOLERANCE_COEFFICIENT = (SUBJECT_ACCURACY * (1 + LOAD_CONSTANCY) + LOAD_CONSTANCY + REFERENCE_ACCURACY) / (1 - REFERENCE_ACCURACY)

# --------------------------------------------------------------------------- discrimination (section 6)
S_MIN = F(10, 100)
ALTERNATIVE_W_PER_COUNT = (F(25), F(1), F(1000))         # 25 W per count, 1 W per count, 1 kW per count
ALTERNATIVE_PCT_OF_NAMEPLATE = True                       # 1 % of the context NP per count

# --------------------------------------------------------------------------- independence (section 7)
R5_PAIRS = 5                                # n
R5_REQUIRED = 4                             # k
R5_LAGS = (0, 1, 2, 3)                      # subject-sample lags tried for values_derived
R5_ROUNDING_W = REFERENCE_RESOLUTION_W / 2  # rho
REQUIRED_INDEPENDENCE = "evidenced"
LEVELS = ("same_payload", "same_source", "shared_lineage", "undetermined", "asserted", "evidenced")    # weakest first
ACCEPTED_COMMON_MODES = (
    ("firmware_data_path_identity", "the collector path, firmware and device identity are claimed, not authenticated"),
    ("calibration_lineage", "both calibrations may trace to one flawed standard; case provenance is free text"),
    ("adapter_helper_modules", "modules an adapter imports are not fingerprinted (until FW-7)"),
    ("rewiring_while_case_valid", "an element can be rewired after a separation case while that case is still in force"),
    ("shared_environment", "a shared environment, e.g. temperature drift of both CTs alike"),
    ("chance_agreement_within_s_min", "a wrong meaning that rescales by less than s_min is not excluded"),
    ("one_actor_two_names", "one actor may approve both mappings under two names (P5)"),
    ("forgery", "forged payloads or separation case files (FW-6)"),
)
WITHHOLDING_RESIDUALS = ("same_actor", "nameplate_claim_differs")

# --------------------------------------------------------------------------- separation cases (section 8)
ELEMENTS = ("current_sensor", "voltage_sense")
PERTURBATION = {"current_sensor": F(20, 100), "voltage_sense": F(-10, 100)}   # kappa: gain change applied at the element
MOVES = {"current_sensor": "current", "voltage_sense": "voltage"}             # the matching property besides power
STAYS = {"current_sensor": "voltage", "voltage_sense": "current"}
CASE_MIN_PERIOD_S = 300
CASE_MIN_REFERENCE_WINDOWS = 3
CASE_MIN_SUBJECT_SAMPLES = 3
CASE_DRIFT = F(1, 100)                      # lambda_case: drift of period means in steady running
CASE_MAX_AGE_S = 30 * 86400
CASE_VOLTAGE_STILL = (F(5, 1000), F(1, 10))     # |dV| <= 0.005 * V + 0.1 V
CASE_CURRENT_STILL = (F(2, 100), F(1, 100))     # |dI| <= 0.02 * I + 0.01 A


def tolerance(reference_w: F, subject_quantum_w: F) -> F:
    """T(R) = q_s/2 + r_m/2 + b (R + r_m/2): the worst-case two-sided tolerance for one pair (specification section 5)."""
    return subject_quantum_w / 2 + REFERENCE_RESOLUTION_W / 2 + TOLERANCE_COEFFICIENT * (reference_w + REFERENCE_RESOLUTION_W / 2)


def perturbed_power_response(kappa: F, baseline_power_w: F) -> F:
    """delta_P: the least |change| of the perturbed instrument's power (half the response its own gain change implies)."""
    return abs(kappa) * baseline_power_w / 2


def permitted_cross_response(baseline_power_w: F, other_quantum_w: F) -> F:
    """epsilon: the most |change| allowed in the other instrument's power while one element is perturbed."""
    return CASE_DRIFT * baseline_power_w + other_quantum_w


def record() -> dict:
    s = lambda x: str(x)                                                           # noqa: E731
    return {
        "version": VERSION,
        "subject": {"current_gain": s(SUBJECT_CURRENT_GAIN), "voltage_gain": s(SUBJECT_VOLTAGE_GAIN), "accuracy": s(SUBJECT_ACCURACY),
                    "clock_offset_s": SUBJECT_CLOCK_OFFSET_S},
        "reference": {"current_gain": s(REFERENCE_CURRENT_GAIN), "voltage_gain": s(REFERENCE_VOLTAGE_GAIN),
                      "accuracy": s(REFERENCE_ACCURACY), "resolution_w": s(REFERENCE_RESOLUTION_W), "window_s": REFERENCE_WINDOW_S,
                      "clock_offset_s": REFERENCE_CLOCK_OFFSET_S, "delivery_s": REFERENCE_DELIVERY_S},
        "load": {"constancy": s(LOAD_CONSTANCY), "settle_s": SETTLE_AFTER_STATE_CHANGE_S, "guard_states": list(GUARD_STATES)},
        "alignment": {"containment_margin_s": CONTAINMENT_MARGIN_S, "max_skew_s": MAX_SKEW_S, "frozen_run": FROZEN_RUN},
        "tolerance": {"formula": "q_s/2 + r_m/2 + b*(R + r_m/2)", "b": s(TOLERANCE_COEFFICIENT)},
        "discrimination": {"s_min": s(S_MIN), "w_per_count": [s(x) for x in ALTERNATIVE_W_PER_COUNT],
                           "pct_of_nameplate": ALTERNATIVE_PCT_OF_NAMEPLATE},
        "independence": {"required": REQUIRED_INDEPENDENCE, "levels": list(LEVELS), "r5_pairs": R5_PAIRS, "r5_required": R5_REQUIRED,
                         "r5_lags": list(R5_LAGS), "r5_rounding_w": s(R5_ROUNDING_W),
                         "accepted_common_modes": [list(m) for m in ACCEPTED_COMMON_MODES],
                         "withholding_residuals": list(WITHHOLDING_RESIDUALS)},
        "separation": {"elements": list(ELEMENTS), "perturbation": {k: s(v) for k, v in PERTURBATION.items()}, "moves": MOVES,
                       "stays": STAYS, "min_period_s": CASE_MIN_PERIOD_S, "min_reference_windows": CASE_MIN_REFERENCE_WINDOWS,
                       "min_subject_samples": CASE_MIN_SUBJECT_SAMPLES, "drift": s(CASE_DRIFT), "max_age_s": CASE_MAX_AGE_S,
                       "voltage_still": [s(x) for x in CASE_VOLTAGE_STILL], "current_still": [s(x) for x in CASE_CURRENT_STILL],
                       "delta_formula": "|kappa| * P/2", "epsilon_formula": "drift * P + q_other"},
    }


DIGEST = hashlib.sha256(json.dumps(record(), sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest()
