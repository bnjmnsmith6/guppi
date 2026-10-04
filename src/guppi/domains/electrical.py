"""Declared electrical expectations.

Real power within apparent power, version 1 (docs/experiments/02-expectation-contract.md, "The declared expectation").

For one sample of one single-phase feed, the mean of v(t) x i(t) cannot exceed V_rms x I_rms (Cauchy-Schwarz, any
waveform).  So a real-power interpretation P must satisfy ``P <= V x I + allowance``.  This is a *necessary* condition only:
it is an upper bound, and its inputs come from one payload of one device, so passing it is internal consistency, never
corroboration.

The declaration binds the law to resource *properties* (the ``hvac.compressor`` vocabulary), never to an adapter or a
wire format.  It knows nothing about how a device encodes them.
"""
from __future__ import annotations

from fractions import Fraction

from guppi.expectations.contract import (
    Assumption, ContextInput, Expectation, ObservedInput, Sidedness, Term,
)

LAW_ID = "electrical.real_power_le_apparent_power"
VERSION = 1
ALLOWANCE_W = Fraction(25)

ALLOWANCE_RATIONALE = (
    "One PWR count of the documented meaning (25 W per count in firmware 1.x; 1 % of NP when NP = 2500 W). It covers PWR "
    "rounding (at most half a count: 12.5 W at 25 W per count), IC and VL quantisation (at most V x 5 mA + I x 0.05 V + "
    "5 mA x 0.05 V, about 1.7 W at 240 V and 10 A) and the synthetic ground truth's own rounding (its true P exceeds its true "
    "V x I by up to 0.875 W, which is physically impossible and comes from rounding, not from a modelled measurement error). "
    "Some allowance is necessary: without one, idle controls false-alarm. On the regression fixture any allowance of at least "
    "11.8 W suffices (the largest excess of a correct reading over V x I: 11.8 W in firmware 1.x, 11.6 W in the firmware 2.x "
    "controls); 25 W is the declared value."
)

ASSUMPTIONS = (
    Assumption("single_phase", "A two-wire single-phase load: the voltage input is measured across the conductors whose current "
                               "the current input senses, so |P| <= V_rms x I_rms."),
    Assumption("same_point_same_window", "Real power, voltage and current describe the same feed over the same averaging window "
                                         "(assumed: the vendor says PWR is computed on the device from the sensed current, "
                                         "voltage and phase angle, but does not state the window)."),
    Assumption("rms_quantities", "The voltage and current inputs are RMS values over that window."),
    Assumption("approved_scalings", "The current and voltage interpretations are those the approved mapping states."),
    Assumption("error_budget", "Rounding, quantisation and measurement error together stay within the allowance."),
)
NAMEPLATE_ASSUMPTION = Assumption(
    "nameplate_context", "The context is the NP value programmed into the monitoring device (the divisor of PWR's percentage), "
                         "as the operator declares it. It has no validity interval, and NP can change without any in-band signal.")

NOT_DISTINGUISHED = (
    "real power overstated (for example, a changed meaning of the power field)",
    "current understated",
    "voltage understated",
    "an assumption does not hold (single_phase, same_point_same_window, rms_quantities, error_budget)",
)
NAMEPLATE_TOO_HIGH = "the declared nameplate context higher than the NP programmed in the device"
# The % binding is declared only where one count (NP / 100) is at most the 25 W allowance, the basis of the error budget.
NAMEPLATE_MAXIMUM_W = Fraction(2500)

APPLICABILITY = (
    "One sample of one single-phase feed whose real power, RMS voltage and RMS current are reported together (co-sampled), "
    "and only where the declared assumptions, including the 25 W error budget, hold. Not valid for three-phase feeds, nor "
    "where combined relative measurement error can exceed the allowance (for example 1 % at 2500 VA and a power factor near 1)."
)

_V = ObservedInput("V", "line_voltage_v", "V")
_I = ObservedInput("I", "current_a", "A")
_RHS = (Term(Fraction(1), ("V", "I")),)


def real_power_le_apparent_power(power_property: str) -> Expectation:
    """The law bound to one representation of real power: ``power_w`` [W], or ``power_pct_of_nameplate`` [%] x nameplate."""
    common = dict(version=VERSION, rhs=_RHS, unit="W", sidedness=Sidedness.UPPER_BOUND, tolerance=ALLOWANCE_W,
                  tolerance_rationale=ALLOWANCE_RATIONALE, applicability=APPLICABILITY)
    if power_property == "power_w":
        return Expectation(
            expectation_id=f"{LAW_ID}.power_w",
            statement="Real power cannot exceed RMS voltage x RMS current (+ 25 W): power_w <= line_voltage_v x current_a + 25 W.",
            subject="P", inputs=(ObservedInput("P", "power_w", "W"), _V, _I), context=(), lhs=(Term(Fraction(1), ("P",)),),
            assumptions=ASSUMPTIONS, not_distinguished=NOT_DISTINGUISHED, **common)
    if power_property == "power_pct_of_nameplate":
        return Expectation(
            expectation_id=f"{LAW_ID}.power_pct_of_nameplate",
            statement="Real power cannot exceed RMS voltage x RMS current (+ 25 W): "
                      "power_pct_of_nameplate x nameplate_w / 100 <= line_voltage_v x current_a + 25 W.",
            subject="P_pct", inputs=(ObservedInput("P_pct", "power_pct_of_nameplate", "%"), _V, _I),
            context=(ContextInput("nameplate_w", "W", "the NP value programmed into the monitoring device (PWR's percentage "
                                                      "divisor), as declared by the operator; at most 2500 W so that one "
                                                      "count stays within the 25 W allowance",
                                  minimum=Fraction(1), maximum=NAMEPLATE_MAXIMUM_W),),
            lhs=(Term(Fraction(1, 100), ("P_pct", "nameplate_w")),),
            assumptions=(*ASSUMPTIONS, NAMEPLATE_ASSUMPTION), not_distinguished=(*NOT_DISTINGUISHED, NAMEPLATE_TOO_HIGH), **common)
    raise ValueError("declared bindings: power_w, power_pct_of_nameplate")


REAL_POWER_W = real_power_le_apparent_power("power_w")
REAL_POWER_PCT_OF_NAMEPLATE = real_power_le_apparent_power("power_pct_of_nameplate")
BINDINGS = (REAL_POWER_PCT_OF_NAMEPLATE, REAL_POWER_W)
