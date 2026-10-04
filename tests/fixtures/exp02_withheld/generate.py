"""Deterministic generator for the withheld Experiment 02 validation cases (cases.json).

Authored blind: this file imports nothing from the repository.  Every expected outcome below is stated by hand (the ``exp``
argument of each sample) from the declared contract in docs/experiments/02-expectation-contract.md; the generator only
re-does the declared arithmetic with exact fractions and refuses to write the file if a hand-stated outcome disagrees with it.

Synthetic device model (truth -> wire counts), per sample:
    P_meas  = (P_true * gain + err) * ct          device's own real-power measurement (gain/err: measurement error, ct: CT ratio fault)
    I_sense = I_true * ct
    IC      = round_half_up(I_sense / ic_lsb)      ic_lsb = 0.01 A as documented, or a changed meaning
    VL      = round_half_up(V_true * 10)
    PWR     = round_half_up(P_meas / unit_of(kind)) kind = what PWR truly means on the wire for that sample
Declared contract (version 1), evaluated on the wire counts as the approved mappings interpret them:
    lhs = PWR x nameplate_w / 100 (% binding)  or  PWR x 25 (firmware 1.x)  or  PWR x 1 (firmware 2.x in the watts world)
    rhs = (VL / 10) x (IC / 100)
    CONTRADICTED iff lhs > rhs + 25, else CONSISTENT (equality is CONSISTENT).

Run:  python3 tests/fixtures/exp02_withheld/generate.py      (writes cases.json next to this file)
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from fractions import Fraction as F
from pathlib import Path

HERE = Path(__file__).parent
T0 = datetime(2026, 10, 1, 22, 37, 54, tzinfo=timezone.utc)
CW_EPOCH = datetime(2016, 7, 1, tzinfo=timezone.utc)
T0_CW = int((T0 - CW_EPOCH).total_seconds())
TOL = F(25)

MAPPED_KIND = {("documented", 1): "25w", ("documented", 2): "pct", ("watts", 1): "25w", ("watts", 2): "watts"}
BINDING = {"25w": "power_w", "pct": "power_pct_of_nameplate", "watts": "power_w"}
UNIT_W = {"25w": F(25), "50w": F(50), "watts": F(1), "dw": F(1, 10), "kw": F(1000)}
MEANING = {"25w": "25w_per_count", "pct": "pct_of_nameplate", "watts": "watts", "kw": "kilowatts",
           "va": "other: apparent power, 1 VA per count", "dw": "other: 0.1 W per count (deciwatts)",
           "50w": "other: 50 W per count", "garbled": "other: corrupted on the wire"}
AUTHORISED = {("documented", 1): {"7C41D9", "2E90B4"}, ("documented", 2): {"7C41D9"},
              ("watts", 1): {"7C41D9", "2E90B4"}, ("watts", 2): {"7C41D9"}}


def rhu(x) -> int:
    return math.floor(F(x) + F(1, 2))


def dec(x: F) -> str:
    """Exact decimal text of a fraction whose denominator is 2^a 5^b."""
    x = F(x)
    sign, x = ("-" if x < 0 else ""), abs(x)
    whole, rest = divmod(x.numerator, x.denominator)
    digits = ""
    for _ in range(12):
        if rest == 0:
            break
        rest *= 10
        d, rest = divmod(rest, x.denominator)
        digits += str(d)
    assert rest == 0, f"not a terminating decimal: {x}"
    return sign + str(whole) + ("." + digits if digits else "")


def tb_at(offset: int, delta: int = 0) -> str:
    """Literal TB for a device clock reading at T0 + offset + delta seconds."""
    return f"{T0_CW + offset + delta:08X}"


# --------------------------------------------------------------------------- case vocabulary

class Smp:
    """One sample item.  P/I/V: truth.  exp: 'c' consistent, 'x' contradicted, 'u' unevaluable (reasons), 'n' no assessment."""

    def __init__(self, age, P=None, I=None, V=None, *, kind=None, np_dev=2500, gain=1, err=0, ct=1, ic_lsb=F(1, 100),
                 rs=None, omit=(), text=None, exp=None, reasons=(), why="", note="", pwr_ok=None, other_ok=None, within=None):
        self.age, self.P, self.I, self.V = age, (None if P is None else F(str(P))), (None if I is None else F(str(I))), (None if V is None else F(str(V)))
        self.kind, self.np_dev, self.gain, self.err, self.ct, self.ic_lsb = kind, F(np_dev), F(str(gain)), F(str(err)), F(str(ct)), F(ic_lsb)
        self.rs, self.omit, self.text = rs, set(omit), dict(text or {})
        self.exp, self.reasons, self.why, self.note = exp, sorted(set(reasons)), why, note
        self.pwr_ok, self.other_ok, self.within = pwr_ok, other_ok, within


class Frm:
    def __init__(self, label, offset, dev, sq, fv, tb, samples, *, crc="ok", cy=True):
        self.label, self.offset, self.dev, self.sq, self.fv, self.tb, self.samples, self.crc, self.cy = \
            label, offset, dev, str(sq), str(fv), tb, samples, crc, cy


CY = {"7C41D9": 5190, "2E90B4": 2221, "ABCDEF": 812}
CASES = []


def case(cid, category, world, context, description, frames):
    CASES.append(dict(id=cid, category=category, world=world, context=context, description=description, frames=frames))


# --------------------------------------------------------------------------- 1. control
case("CT-01", "control", "documented", {"nameplate_w": "2500"},
     "Firmware 2.x (% of nameplate, documented meaning) on 7C41D9, a normal running batch of five samples at power factor ~0.86. "
     "Every input present, valid and co-sampled; P is far below V x I.",
     [Frm("f1", 0, "7C41D9", 140, 20000, "auto", [
         Smp(96, 1846, "9.03", "238.6", exp="c"), Smp(72, 1861, "9.10", "238.4", exp="c"), Smp(48, 1873, "9.17", "238.1", exp="c"),
         Smp(24, 1858, "9.12", "238.3", exp="c"), Smp(0, 1880, "9.20", "238.0", exp="c")])])

case("CT-02", "control", "documented", {"nameplate_w": "2500"},
     "Firmware 2.x idle batch on 7C41D9 (crankcase heater / standby, ~40 W). PWR rounds to 1-2 % (25-50 W), often above the "
     "true V x I; the one-count tolerance is what keeps these correct idle readings consistent.",
     [Frm("f1", 0, "7C41D9", 141, 20000, "auto", [
         Smp(72, 41, "0.18", "239.4", exp="c"), Smp(48, 38, "0.16", "239.6", exp="c"),
         Smp(24, 36, "0.16", "239.5", exp="c"), Smp(0, 44, "0.19", "239.3", exp="c")])])

case("CT-03", "control", "documented", {"nameplate_w": "2500"},
     "Firmware 1.x (25 W per count) on 2E90B4, power_w binding: two running samples (~2.15 kW) then two idle samples (~60 W).",
     [Frm("f1", 0, "2E90B4", 610, 10401, "auto", [
         Smp(72, 2150, "9.85", "240.6", exp="c"), Smp(48, 2172, "9.93", "240.4", exp="c"),
         Smp(24, 61, "0.26", "242.4", exp="c"), Smp(0, 58, "0.24", "242.6", exp="c")])])

case("CT-04", "control", "watts", None,
     "Watts world (after Milestone A's operator split): firmware 2.x PWR is 1 W per count on 7C41D9, power_w binding. Two running "
     "and two idle samples, all correct.",
     [Frm("f1", 0, "7C41D9", 150, 20000, "auto", [
         Smp(72, 1879, "9.19", "238.9", exp="c"), Smp(48, 1892, "9.24", "239.1", exp="c"),
         Smp(24, 44, "0.19", "239.6", exp="c"), Smp(0, 39, "0.17", "239.8", exp="c")])])

case("CT-05", "control", "watts", None,
     "Watts world, firmware 1.x on 2E90B4 (the 25 W/count mapping is untouched by the split): one running and two idle samples.",
     [Frm("f1", 0, "2E90B4", 620, 10401, "auto", [
         Smp(48, 2205, "10.12", "240.2", exp="c"), Smp(24, 47, "0.21", "241.9", exp="c"), Smp(0, 52, "0.22", "241.7", exp="c")])])

# --------------------------------------------------------------------------- 2. near_limit_correct
case("NL-01", "near_limit_correct", "documented", {"nameplate_w": "2500"},
     "Correct % readings at power factor ~0.9999 where PWR rounds UP by ~12.4 W and IC/VL quantise DOWN: the worst a correct "
     "reading inside the error budget can do (about 14 W of the 25 W tolerance).",
     [Frm("f1", 0, "7C41D9", 160, 20000, "auto", [
         Smp(48, "1887.6", "7.8649", "240.04", exp="c", note="PF 0.99985; 75.504 % rounds up to 76; IC 786.49 and VL 2400.4 round down."),
         Smp(24, "2187.6", "9.1148", "240.04", exp="c", note="PF 0.99986; 87.504 % rounds up to 88."),
         Smp(0, "37.6", "0.1549", "243.0", rs="0", exp="c", note="Idle at PF 0.9989; 1.504 % rounds up to 2 (50 W); IC 15.49 rounds down.")])])

case("NL-02", "near_limit_correct", "documented", {"nameplate_w": "2500"},
     "Firmware 1.x (25 W/count) on 2E90B4, running and idle at power factor ~0.999 with PWR rounding up by ~12.4 W.",
     [Frm("f1", 0, "2E90B4", 630, 10401, "auto", [
         Smp(24, "2237.6", "9.3249", "240.02", exp="c", note="89.504 counts round up to 90 (2250 W)."),
         Smp(0, "62.6", "0.2610", "240.0", rs="0", exp="c", note="2.504 counts round up to 3 (75 W).")])])

case("NL-03", "near_limit_correct", "watts", None,
     "Watts world (1 W/count): P within 0.1 W of the true V x I at running and idle load, with IC quantised down.",
     [Frm("f1", 0, "7C41D9", 170, 20000, "auto", [
         Smp(24, "2199.3", "9.1649", "239.98", exp="c", note="PF 0.99996."),
         Smp(0, "49.1", "0.2049", "240.04", exp="c", note="Idle, PF 0.9983.")])])

case("NL-04", "near_limit_correct", "documented", {"nameplate_w": "2500"},
     "OUTSIDE the error budget on purpose: 2E90B4's power measurement reads 2.5 % high (calibration within no declared budget). "
     "At PF 0.996 the reading exceeds V x I + 25 (a contradiction on a correctly-encoded reading, outside applicability); at PF "
     "0.86 the same error still passes.",
     [Frm("f1", 0, "2E90B4", 640, 10401, "auto", [
         Smp(24, 2190, "9.20", "239.0", gain="1.025", exp="x", note="P_meas = 2244.75 W -> 90 counts = 2250 W; error 60 W > 25 W budget."),
         Smp(0, 1890, "9.20", "239.0", gain="1.025", exp="c", note="P_meas = 1937.25 W -> 77 counts = 1925 W; error 35 W > 25 W budget, passes only because PF is 0.86.")])])

case("NL-05", "near_limit_correct", "watts", None,
     "OUTSIDE the error budget on purpose: 7C41D9 reads power 3 % high in the watts world (56 W error). At PF 0.85 it still passes.",
     [Frm("f1", 0, "7C41D9", 180, 20000, "auto", [
         Smp(0, 1870, "9.20", "239.0", gain="1.03", exp="c", note="P_meas = 1926.1 W; error 56 W > 25 W budget, outcome still consistent.")])])

# --------------------------------------------------------------------------- 3. near_tolerance_violation
case("NT-01", "near_tolerance_violation", "documented", {"nameplate_w": "2500"},
     "Exact boundary with a wrong nameplate: the device's NP was re-programmed to 2400 W (vendor section 5, no in-band signal) while "
     "the declared context says 2500. Sample 1: lhs = rhs + 25 exactly (1825 = 1800 + 25) -> CONSISTENT. Sample 2: IC one count lower, "
     "lhs exceeds rhs + 25 by 2.4 W -> CONTRADICTED.",
     [Frm("f1", 0, "7C41D9", 190, 20000, "auto", [
         Smp(24, 1752, "7.50", "240.0", np_dev=2400, exp="c", note="73 % of the device's 2400 W = 1752 W, read as 73 % of 2500 = 1825 W."),
         Smp(0, 1752, "7.49", "240.0", np_dev=2400, exp="x", note="Same, one IC count lower.")])])

case("NT-02", "near_tolerance_violation", "documented", {"nameplate_w": "2500"},
     "Smallest possible excess (0.001 W): device NP re-programmed to 2400 W, context 2500. lhs 1875 vs rhs 1849.999 + 25 = 1874.999 "
     "-> CONTRADICTED. Any float or rounding of V x I would get this wrong.",
     [Frm("f1", 0, "7C41D9", 191, 20000, "auto", [
         Smp(0, 1800, "8.27", "223.7", np_dev=2400, exp="x", note="75 % of 2400 W = 1800 W, read as 1875 W; low line voltage 223.7 V.")])])

case("NT-03", "near_tolerance_violation", "documented", {"nameplate_w": "2500"},
     "Silent change (PWR now watts, read as %) at a 2 W standby draw with 0.10 A of mostly reactive current: 2 % -> 50 W. At 250.0 V "
     "the bound holds with equality (50 = 25 + 25, CONSISTENT, the change is not identifiable here); at 249.9 V it is exceeded by "
     "0.01 W (CONTRADICTED).",
     [Frm("f1", 0, "7C41D9", 192, 20000, "auto", [
         Smp(24, 2, "0.10", "250.0", kind="watts", rs="3", exp="c", note="Standby, PF 0.08 (EMI filter capacitance)."),
         Smp(0, 2, "0.10", "249.9", kind="watts", rs="3", exp="x", note="Same, 0.1 V lower.")])])

case("NT-04", "near_tolerance_violation", "watts", None,
     "Watts world, correct meaning but a power measurement 35-36 W high (outside the 25 W budget) at PF 0.995: equality "
     "(2185 = 2160 + 25, CONSISTENT), 1 W above (CONTRADICTED), and the same operating point without the error.",
     [Frm("f1", 0, "7C41D9", 193, 20000, "auto", [
         Smp(48, 2150, "9.00", "240.0", err=35, exp="c", note="P_meas = 2185 W (+35 W)."),
         Smp(24, 2150, "9.00", "240.0", err=36, exp="x", note="P_meas = 2186 W (+36 W)."),
         Smp(0, 2150, "9.00", "240.0", exp="c", note="No measurement error.")])])

case("NT-05", "near_tolerance_violation", "documented", {"nameplate_w": "2500"},
     "Firmware 1.x on 2E90B4. Sample 1: the closest a CORRECT reading inside the budget gets to the bound (24.19 W of error: "
     "+10.6 W measurement, +12.4 W rounding, 1.19 W quantisation), margin 0.82 W -> must be CONSISTENT. Sample 2: +15 W measurement "
     "error pushes the total to 26 W and lands exactly on the bound (CONSISTENT by equality, outside applicability).",
     [Frm("f1", 0, "2E90B4", 650, 10401, "auto", [
         Smp(24, 52, "0.2149", "242.04", err="10.6", rs="0", exp="c", note="P_meas = 62.6 W -> 2.504 counts -> 3 = 75 W."),
         Smp(0, 2099, "8.75", "240.0", err=15, exp="c", note="P_meas = 2114 W -> 84.56 counts -> 85 = 2125 W.")])])

case("NT-06", "near_tolerance_violation", "watts", None,
     "Upward change of meaning the bound cannot see: PWR silently reports APPARENT power (VA) instead of real power. Interpreted "
     "P equals V x I to within rounding, so it always sits just under the bound: CONSISTENT, not identifiable.",
     [Frm("f1", 0, "7C41D9", 194, 20000, "auto", [
         Smp(24, 1870, "9.20", "239.0", kind="va", exp="c", note="True P 1870 W reported as 2199 (VA)."),
         Smp(0, 41, "0.18", "239.4", kind="va", rs="0", exp="c", note="True P 41 W reported as 43 (VA).")])])

case("NT-07", "near_tolerance_violation", "watts", None,
     "Smallest possible excess in the watts binding: lhs 2222 vs rhs 2196.999 + 25 = 2221.999 -> CONTRADICTED by 0.001 W. Correct "
     "meaning, but a +42 W power measurement error (outside the budget).",
     [Frm("f1", 0, "7C41D9", 195, 20000, "auto", [
         Smp(0, 2180, "9.03", "243.3", err=42, exp="x", note="P_meas = 2222 W.")])])

case("NT-08", "near_tolerance_violation", "documented", {"nameplate_w": "2500"},
     "The B-F2-1 pattern, far beyond the tolerance: idle readings after the silent change (PWR in watts, still read as % of 2500 W). "
     "42 W becomes 1050 W against ~43 VA.",
     [Frm("f1", 0, "7C41D9", 196, 20000, "auto", [
         Smp(48, 42, "0.18", "239.2", kind="watts", rs="0", exp="x"), Smp(24, 40, "0.17", "239.4", kind="watts", rs="0", exp="x"),
         Smp(0, 38, "0.16", "239.5", kind="watts", rs="0", exp="x")])])

case("NT-09", "near_tolerance_violation", "watts", None,
     "Upward change in the watts world: PWR silently becomes 0.1 W per count. Idle 41 W reads as 410 W (CONTRADICTED); running "
     "1880 W reads as 18800, which the kernel already stores invalid (out of range) -> UNEVALUABLE input_invalid.",
     [Frm("f1", 0, "7C41D9", 197, 20000, "auto", [
         Smp(24, 1880, "9.20", "239.0", kind="dw", exp="u", reasons=["input_invalid"],
             why="PWR 18800 W > power_w hi 6375 W: the subject is stored invalid (value_out_of_range)."),
         Smp(0, 41, "0.18", "239.4", kind="dw", rs="0", exp="x")])])

# --------------------------------------------------------------------------- 4. missing
case("MS-01", "missing", "documented", {"nameplate_w": "2500"},
     "Single-sample frame whose sample carries PWR and VL but no IC (and no other IC anywhere near its time).",
     [Frm("f1", 0, "7C41D9", 200, 20000, "auto", [
         Smp(0, 1875, "9.18", "238.5", omit=["IC"], exp="u", reasons=["input_missing"],
             why="No current_a observation of this resource overlaps the sample's instant (the frame has no IC at all).")])])

case("MS-02", "missing", "watts", None,
     "Watts world: a whole batch without VL (voltage sense item absent from every sample).",
     [Frm("f1", 0, "7C41D9", 201, 20000, "auto", [
         Smp(48, 1880, "9.20", "239.0", omit=["VL"], exp="u", reasons=["input_missing"], why="No line_voltage_v in this payload or overlapping in time."),
         Smp(24, 1868, "9.15", "239.1", omit=["VL"], exp="u", reasons=["input_missing"], why="As above."),
         Smp(0, 1891, "9.24", "238.9", omit=["VL"], exp="u", reasons=["input_missing"], why="As above.")])])

case("MS-03", "missing", "documented", {"nameplate_w": "2500"},
     "Firmware 1.x on 2E90B4: the middle sample lacks IC while its neighbours in the same frame have it. The neighbours' IC share "
     "the payload but are other samples, so the middle sample is input_not_co_sampled (not missing, not paired).",
     [Frm("f1", 0, "2E90B4", 660, 10401, "auto", [
         Smp(48, 2150, "9.85", "240.6", exp="c"),
         Smp(24, 2160, "9.89", "240.5", omit=["IC"], exp="u", reasons=["input_not_co_sampled"],
             why="current_a observations share the payload (ages 48 and 0) but none is this sample."),
         Smp(0, 2148, "9.84", "240.7", exp="c")])])

case("MS-04", "missing", "documented", {"nameplate_w": "2500"},
     "Minimal sample: only RS and PWR (no IC, VL, TD, TS).",
     [Frm("f1", 0, "7C41D9", 202, 20000, "auto", [
         Smp(0, 41, "0.18", "239.4", rs="0", omit=["IC", "VL", "TD", "TS"], exp="u", reasons=["input_missing"],
             why="Neither current_a nor line_voltage_v exists for this payload or overlapping time.")])])

# --------------------------------------------------------------------------- 5. stale
case("ST-01", "stale", "documented", {"nameplate_w": "2500"},
     "Frame f1 has full samples; frame f2, four minutes later, carries PWR without IC/VL. f2 must not borrow f1's older IC/VL.",
     [Frm("f1", 0, "7C41D9", 210, 20000, "auto", [Smp(24, 1870, "9.16", "238.4", exp="c"), Smp(0, 1877, "9.19", "238.3", exp="c")]),
      Frm("f2", 240, "7C41D9", 211, 20000, "auto", [
          Smp(24, 1883, "9.21", "238.2", omit=["IC", "VL"], exp="u", reasons=["input_missing"],
              why="Only older current_a/line_voltage_v exist (f1, instants T0-122 s and T0-2 s); none overlaps T0+118 s."),
          Smp(0, 1879, "9.20", "238.3", omit=["IC", "VL"], exp="u", reasons=["input_missing"], why="As above, instant T0+238 s.")])])

case("ST-02", "stale", "watts", None,
     "Watts world: full batch, then a single-sample frame two minutes later with PWR only.",
     [Frm("f1", 0, "7C41D9", 212, 20000, "auto", [Smp(48, 1880, "9.20", "239.0", exp="c"), Smp(24, 1885, "9.22", "238.9", exp="c"),
                                                   Smp(0, 44, "0.19", "239.6", exp="c")]),
      Frm("f2", 120, "7C41D9", 213, 20000, "auto", [
          Smp(0, 42, "0.18", "239.7", rs="0", omit=["IC", "VL"], exp="u", reasons=["input_missing"],
              why="Latest IC/VL are 120 s older (f1 age 0); nothing overlaps T0+118 s.")])])

case("ST-03", "stale", "documented", {"nameplate_w": "2500"},
     "2E90B4 loses its clock between frames. f2 (no TB) has receipt-bounded windows [r-5*age-120 s, r-5*age] that CONTAIN f1's older "
     "sample instants, but f2's own samples carry no IC/VL: the older, overlapping values must not be paired -> input_not_co_sampled.",
     [Frm("f1", 0, "2E90B4", 670, 10401, "auto", [Smp(24, 2150, "9.85", "240.6", exp="c"), Smp(0, 2160, "9.88", "240.5", exp="c")]),
      Frm("f2", 100, "2E90B4", 1, 10401, "omit", [
          Smp(24, 2155, "9.86", "240.5", omit=["IC", "VL"], exp="u", reasons=["input_not_co_sampled"],
              why="Window [T0-140 s, T0-20 s] contains f1 age 24 (T0-122 s): overlapping IC/VL from another payload."),
          Smp(0, 2162, "9.89", "240.4", omit=["IC", "VL"], exp="u", reasons=["input_not_co_sampled"],
              why="Window [T0-20 s, T0+100 s] contains f1 age 0 (T0-2 s): overlapping IC/VL from another payload.")])])

case("ST-04", "stale", "documented", {"nameplate_w": "2500"},
     "A silent-change sample (PWR now watts, read as %) arrives WITHOUT IC/VL after a frame that had them. Pairing it with the older "
     "IC/VL would 'detect' the change; the contract forbids that pairing, so it is UNEVALUABLE and the change is not identifiable here.",
     [Frm("f1", 0, "7C41D9", 214, 20000, "auto", [Smp(24, 41, "0.18", "239.4", rs="0", exp="c"), Smp(0, 40, "0.17", "239.5", rs="0", exp="c")]),
      Frm("f2", 120, "7C41D9", 215, 20000, "auto", [
          Smp(0, 42, "0.18", "239.3", kind="watts", rs="0", omit=["IC", "VL"], exp="u", reasons=["input_missing"],
              why="No IC/VL overlaps T0+118 s; f1's are older.")])])

case("ST-05", "stale", "documented", {"nameplate_w": "2500"},
     "A complete frame delivered two hours after assembly (TB = receipt - 7200 s). The assessment is about the sample, not about "
     "now: its age does not make it unevaluable.",
     [Frm("f1", 0, "2E90B4", 680, 10401, "auto-7200", [Smp(24, 2150, "9.85", "240.6", exp="c"), Smp(0, 57, "0.24", "242.6", rs="0", exp="c")])])

# --------------------------------------------------------------------------- 6. delayed
case("DL-01", "delayed", "documented", {"nameplate_w": "2500"},
     "No device clock (TB omitted); the frame was assembled 75 s before receipt. Event times are receipt-bounded intervals, but "
     "PWR, IC and VL of each sample share the identical interval and payload, so they are co-sampled and evaluable.",
     [Frm("f1", 0, "7C41D9", 3, 20000, "omit", [
         Smp(48, 1872, "9.17", "238.2", exp="c"), Smp(24, 1866, "9.14", "238.3", exp="c"), Smp(0, 1880, "9.20", "238.1", exp="c")])])

case("DL-02", "delayed", "watts", None,
     "Retransmission: the identical frame (same bytes, SQ and TB) arrives three times, 30 s apart (no ACK). Each raw payload gets its "
     "own assessments, each paired only within its own payload and interpretation (6 assessments, all CONSISTENT).",
     [Frm("f1", 0, "7C41D9", 300, 20000, tb_at(0, -2), [Smp(24, 1878, "9.19", "238.9", exp="c"), Smp(0, 1884, "9.21", "238.8", exp="c")]),
      Frm("f1r1", 30, "7C41D9", 300, 20000, tb_at(0, -2), [Smp(24, 1878, "9.19", "238.9", exp="c"), Smp(0, 1884, "9.21", "238.8", exp="c")]),
      Frm("f1r2", 60, "7C41D9", 300, 20000, tb_at(0, -2), [Smp(24, 1878, "9.19", "238.9", exp="c"), Smp(0, 1884, "9.21", "238.8", exp="c")])])

case("DL-03", "delayed", "documented", {"nameplate_w": "2500"},
     "IC/VL delivered only in a separate, later frame: f1 carries RS and PWR; f2 (45 s later, same TB, next SQ) carries IC/VL/TD/TS "
     "for the very same sample instants. Identical event times, but another payload -> input_not_co_sampled. f2 has no PWR -> no "
     "assessment.",
     [Frm("f1", 0, "2E90B4", 690, 10401, tb_at(0, -2), [
         Smp(24, 2150, "9.85", "240.6", omit=["IC", "VL", "TD", "TS"], exp="u", reasons=["input_not_co_sampled"],
             why="current_a/line_voltage_v at the identical instant exist only in f2 (another payload)."),
         Smp(0, 2158, "9.87", "240.5", omit=["IC", "VL", "TD", "TS"], exp="u", reasons=["input_not_co_sampled"], why="As above.")]),
      Frm("f2", 45, "2E90B4", 691, 10401, tb_at(0, -2), [
          Smp(24, 2150, "9.85", "240.6", omit=["PWR"]), Smp(0, 2158, "9.87", "240.5", omit=["PWR"])])])

case("DL-04", "delayed", "watts", None,
     "Two clockless frames received at the same instant: f1 has PWR only, f2 has IC/VL only, with identical ages, hence IDENTICAL "
     "receipt-bounded intervals. Still another payload -> input_not_co_sampled.",
     [Frm("f1", 0, "7C41D9", 4, 20000, "omit", [
         Smp(24, 1880, "9.20", "239.0", omit=["IC", "VL", "TD", "TS"], exp="u", reasons=["input_not_co_sampled"],
             why="f2's IC/VL have the identical interval but another payload."),
         Smp(0, 1885, "9.22", "238.9", omit=["IC", "VL", "TD", "TS"], exp="u", reasons=["input_not_co_sampled"], why="As above.")]),
      Frm("f2", 0, "7C41D9", 5, 20000, "omit", [Smp(24, 1880, "9.20", "239.0", omit=["PWR"]), Smp(0, 1885, "9.22", "238.9", omit=["PWR"])])])

case("DL-05", "delayed", "documented", {"nameplate_w": "2500"},
     "A clockless frame and its identical retransmission 30 s later. The copies' receipt-bounded windows overlap each other; each "
     "copy's PWR is paired only with its own IC/VL -> 4 assessments, all CONSISTENT, none ambiguous.",
     [Frm("f1", 0, "7C41D9", 6, 20000, "omit", [Smp(24, 1868, "9.15", "238.4", exp="c"), Smp(0, 1874, "9.18", "238.3", exp="c")]),
      Frm("f1r1", 30, "7C41D9", 6, 20000, "omit", [Smp(24, 1868, "9.15", "238.4", exp="c"), Smp(0, 1874, "9.18", "238.3", exp="c")])])

case("DL-06", "delayed", "watts", None,
     "Device clock present, frame delivered 110 s after assembly (TB = receipt - 110 s).",
     [Frm("f1", 0, "7C41D9", 301, 20000, "auto-110", [Smp(24, 1881, "9.20", "238.9", exp="c"), Smp(0, 43, "0.19", "239.5", rs="0", exp="c")])])

# --------------------------------------------------------------------------- 7. invalid
case("IV-01", "invalid", "documented", {"nameplate_w": "2500"},
     "Valid PWR with a co-sampled input the kernel stores invalid: VL non-numeric, IC above 100 A, VL above 300 V, IC negative.",
     [Frm("f1", 0, "7C41D9", 220, 20000, "auto", [
         Smp(72, 1870, "9.16", "238.4", text={"VL": "23A5"}, exp="u", reasons=["input_invalid"], why="line_voltage_v stored invalid (value_type_mismatch).",
             other_ok=False, note="VL corrupted on the wire."),
         Smp(48, 1875, "9.18", "238.3", text={"IC": "10001"}, exp="u", reasons=["input_invalid"], why="current_a stored invalid (value_out_of_range, > 100 A).",
             other_ok=False, note="IC corrupted on the wire."),
         Smp(24, 1868, "9.15", "238.5", text={"VL": "3001"}, exp="u", reasons=["input_invalid"], why="line_voltage_v stored invalid (value_out_of_range, > 300 V).",
             other_ok=False, note="VL corrupted on the wire."),
         Smp(0, 1880, "9.20", "238.2", text={"IC": "-5"}, exp="u", reasons=["input_invalid"], why="current_a stored invalid (value_type_mismatch).",
             other_ok=False, note="IC corrupted on the wire.")])])

case("IV-02", "invalid", "watts", None,
     "Invalid subject: PWR non-numeric, and PWR above the power_w range (6400 W > 6375 W).",
     [Frm("f1", 0, "7C41D9", 221, 20000, "auto", [
         Smp(24, 1880, "9.20", "239.0", kind="garbled", text={"PWR": "1B79"}, exp="u", reasons=["input_invalid"], why="Subject stored invalid (value_type_mismatch)."),
         Smp(0, 1885, "9.22", "238.9", kind="garbled", text={"PWR": "6400"}, exp="u", reasons=["input_invalid"], why="Subject stored invalid (value_out_of_range).")])])

case("IV-03", "invalid", "documented", {"nameplate_w": "2500"},
     "Device clock 600 s ahead of receipt: every sample time is more than 300 s in the future, so the kernel stores every claim of "
     "the frame invalid (timestamp_ahead_of_receipt). The values themselves are correct.",
     [Frm("f1", 0, "7C41D9", 222, 20000, tb_at(0, 600), [
         Smp(48, 1872, "9.17", "238.2", exp="u", reasons=["input_invalid"], why="Sample time receipt+360 s: subject and inputs invalid."),
         Smp(24, 1866, "9.14", "238.3", exp="u", reasons=["input_invalid"], why="Sample time receipt+480 s."),
         Smp(0, 1880, "9.20", "238.1", exp="u", reasons=["input_invalid"], why="Sample time receipt+600 s.")])])

case("IV-04", "invalid", "watts", None,
     "Device clock 400 s ahead: the age-24 sample lands at receipt+280 s (inside the kernel's 300 s skew allowance, stored valid, "
     "evaluable) while the age-0 sample lands at receipt+400 s (stored invalid).",
     [Frm("f1", 0, "7C41D9", 223, 20000, tb_at(0, 400), [
         Smp(24, 1876, "9.18", "238.9", exp="c"),
         Smp(0, 1881, "9.20", "238.8", exp="u", reasons=["input_invalid"], why="Sample time receipt+400 s > 300 s skew: all claims invalid.")])])

case("IV-05", "invalid", "watts", None,
     "PWR from a device the mapping does not authorise: 2E90B4 reporting firmware 2.x (only 7C41D9 is approved for 2.x). Its PWR, "
     "IC and VL are stored invalid (target_not_authorized) even though they happen to be correct watts.",
     [Frm("f1", 0, "2E90B4", 1, 20000, "auto", [
         Smp(24, 2150, "9.85", "240.6", kind="watts", exp="u", reasons=["input_invalid"], why="Subject stored invalid (target_not_authorized).",
             pwr_ok=True, note="Device runs the watts firmware; the world simply has no mapping for it."),
         Smp(0, 61, "0.26", "242.4", kind="watts", rs="0", exp="u", reasons=["input_invalid"], why="As above.", pwr_ok=True)])])

case("IV-06", "invalid", "documented", {"nameplate_w": "2500"},
     "PWR from a device nobody onboarded (ABCDEF, firmware 1.x): the resource is not registered and the mapping's allow-list "
     "omits it, so every claim is stored invalid (target_not_authorized). See AUTHORING.md: whether an assessment is produced for an "
     "unregistered resource is an open point.",
     [Frm("f1", 0, "ABCDEF", 15, 10401, "auto", [
         Smp(0, 1650, "7.40", "239.2", kind="25w", exp="u", reasons=["input_invalid"], why="Subject stored invalid (target_not_authorized).", pwr_ok=True)])])

case("IV-07", "invalid", "documented", {"nameplate_w": "2500"},
     "Frame with a bad CRC: quarantined by the kernel (adapter_error), no observations -> no assessment.",
     [Frm("f1", 0, "7C41D9", 224, 20000, "auto", [
         Smp(24, 1870, "9.16", "238.4", exp="n", why="Frame quarantined (CRC mismatch): no observations."),
         Smp(0, 1876, "9.18", "238.3", exp="n", why="As above.")], crc="bad")])

case("IV-08", "invalid", "watts", None,
     "Frame from an undefined firmware generation (FV 3.0.0): quarantined (schema_version_unknown) -> no assessment.",
     [Frm("f1", 0, "7C41D9", 225, 30000, "auto", [
         Smp(24, 1880, "9.20", "239.0", kind="watts", exp="n", why="Frame quarantined: no mapping for firmware 3.x.", pwr_ok=True),
         Smp(0, 43, "0.19", "239.6", kind="watts", rs="0", exp="n", why="As above.", pwr_ok=True)])])

case("IV-09", "invalid", "documented", {"nameplate_w": "2500"},
     "Saturated PWR (255) during a locked-rotor start: the adapter withholds it (a lower bound, not a reading), so there is no PWR "
     "observation and no assessment for that sample. The next sample is normal.",
     [Frm("f1", 0, "2E90B4", 700, 10401, "auto", [
         Smp(24, 6600, "31.50", "231.0", rs="1", text={"PWR": "255"}, exp="n", why="PWR=255 is saturated: no power_w observation exists.",
             within=False, note="Locked-rotor start; PWR saturated at 255 (a lower bound, not a reading), outside every declared assumption."),
         Smp(0, 2240, "10.25", "239.6", exp="c")])])

case("IV-10", "invalid", "documented", {"nameplate_w": "2500"},
     "Malformed batch: two sample items with the SAME age (24) and different values, plus a normal age-0 item. The kernel stores all "
     "of them valid with identical instants. For each age-24 PWR there are two co-sampled IC and VL candidates -> input_ambiguous.",
     [Frm("f1", 0, "7C41D9", 226, 20000, "auto", [
         Smp(24, 1870, "9.16", "238.4", exp="u", reasons=["input_ambiguous"], why="Two current_a and two line_voltage_v with the identical instant in this payload."),
         Smp(24, 1876, "9.18", "238.3", exp="u", reasons=["input_ambiguous"], why="As above."),
         Smp(0, 1880, "9.20", "238.2", exp="c")])])

case("IV-11", "invalid", "watts", None,
     "Two IDENTICAL sample items with the same age in one frame (a device-side duplication bug). Two co-sampled candidates per input, "
     "even though their values agree -> input_ambiguous by the contract's definition (see AUTHORING.md).",
     [Frm("f1", 0, "7C41D9", 227, 20000, "auto", [
         Smp(0, 1880, "9.20", "239.0", exp="u", reasons=["input_ambiguous"], why="Two identical co-sampled IC/VL candidates."),
         Smp(0, 1880, "9.20", "239.0", exp="u", reasons=["input_ambiguous"], why="As above.")])])

case("IV-12", "invalid", "watts", None,
     "Same-age duplicate where the second item carries IC/VL only (no PWR): one PWR at age 24 with two co-sampled IC and VL "
     "candidates -> input_ambiguous. The age-0 item is normal.",
     [Frm("f1", 0, "7C41D9", 228, 20000, "auto", [
         Smp(24, 1878, "9.19", "238.9", exp="u", reasons=["input_ambiguous"], why="Second age-24 item adds another IC and VL at the identical instant."),
         Smp(24, 1878, "9.21", "238.8", omit=["PWR"]),
         Smp(0, 1884, "9.21", "238.8", exp="c")])])

case("IV-13", "invalid", "documented", {"nameplate_w": "2500"},
     "Silent change at running load (PWR in watts, read as %): 1880 is outside 0-255 %, so the kernel already stores it invalid; the "
     "relation is UNEVALUABLE (input_invalid), not CONTRADICTED.",
     [Frm("f1", 0, "7C41D9", 229, 20000, "auto", [
         Smp(24, 1880, "9.20", "239.0", kind="watts", exp="u", reasons=["input_invalid"], why="Subject stored invalid (value_out_of_range > 255 %)."),
         Smp(0, 1885, "9.22", "238.9", kind="watts", exp="u", reasons=["input_invalid"], why="As above.")])])

# --------------------------------------------------------------------------- 8. non_overlapping
case("NO-01", "non_overlapping", "documented", {"nameplate_w": "2500"},
     "One frame: PWR at ages 48 and 0, IC/VL only at age 24. Same payload, different (non-overlapping) instants -> input_not_co_sampled.",
     [Frm("f1", 0, "7C41D9", 230, 20000, "auto", [
         Smp(48, 1870, "9.16", "238.4", omit=["IC", "VL"], exp="u", reasons=["input_not_co_sampled"], why="IC/VL in this payload only at age 24."),
         Smp(24, 1875, "9.18", "238.3", omit=["PWR"]),
         Smp(0, 1880, "9.20", "238.2", omit=["IC", "VL"], exp="u", reasons=["input_not_co_sampled"], why="As above.")])])

case("NO-02", "non_overlapping", "watts", None,
     "Two frames: f1 has PWR only; f2 (5 min later) has IC/VL only, at instants that do not overlap f1's -> input_missing.",
     [Frm("f1", 0, "7C41D9", 231, 20000, "auto", [
         Smp(24, 1880, "9.20", "239.0", omit=["IC", "VL"], exp="u", reasons=["input_missing"], why="Only f2 has IC/VL, at T0+178 s and T0+298 s."),
         Smp(0, 1885, "9.22", "238.9", omit=["IC", "VL"], exp="u", reasons=["input_missing"], why="As above.")]),
      Frm("f2", 300, "7C41D9", 232, 20000, "auto", [Smp(24, 1890, "9.24", "238.8", omit=["PWR"]), Smp(0, 1887, "9.23", "238.9", omit=["PWR"])])])

case("NO-03", "non_overlapping", "documented", {"nameplate_w": "2500"},
     "Nearly simultaneous is not co-sampled: f1's PWR sample at T0-2 s, f2's IC/VL sample at T0+3 s (5 s apart, separate frames) -> input_missing.",
     [Frm("f1", 0, "2E90B4", 710, 10401, tb_at(0, -2), [
         Smp(0, 2150, "9.85", "240.6", omit=["IC", "VL"], exp="u", reasons=["input_missing"], why="The only IC/VL instant (T0+3 s) differs from T0-2 s.")]),
      Frm("f2", 10, "2E90B4", 711, 10401, tb_at(0, 3), [Smp(0, 2152, "9.86", "240.6", omit=["PWR"])])])

case("NO-04", "non_overlapping", "documented", {"nameplate_w": "2500"},
     "Firmware 1.x, one frame: PWR at age 36, IC/VL only at age 12 -> input_not_co_sampled.",
     [Frm("f1", 0, "2E90B4", 712, 10401, "auto", [
         Smp(36, 2150, "9.85", "240.6", omit=["IC", "VL"], exp="u", reasons=["input_not_co_sampled"], why="IC/VL in this payload only at age 12."),
         Smp(12, 2155, "9.86", "240.5", omit=["PWR"])])])

case("NO-05", "non_overlapping", "documented", {"nameplate_w": "2500"},
     "Two clockless frames 5 min apart: f1 has PWR only (window [T0-120 s, T0]); f2 has IC/VL only (window [T0+180 s, T0+300 s]). "
     "The windows do not overlap -> input_missing.",
     [Frm("f1", 0, "7C41D9", 7, 20000, "omit", [
         Smp(0, 1872, "9.17", "238.2", omit=["IC", "VL"], exp="u", reasons=["input_missing"], why="f2's window does not overlap f1's.")]),
      Frm("f2", 300, "7C41D9", 8, 20000, "omit", [Smp(0, 1875, "9.18", "238.3", omit=["PWR"])])])

# --------------------------------------------------------------------------- 9. correlated_same_device
case("CX-01", "correlated_same_device", "documented", {"nameplate_w": "2500"},
     "Current-sensor (CT) ratio error: the clamp reads 0.80 of the true current, and the device computes PWR from that sensed "
     "current, so IC and PWR are both 20 % low. The ratio P/(V x I) is unchanged: intrinsically unidentifiable by this relation.",
     [Frm("f1", 0, "7C41D9", 240, 20000, "auto", [
         Smp(24, 1870, "9.15", "238.6", ct="0.80", exp="c"), Smp(0, 41, "0.18", "239.4", ct="0.80", rs="0", exp="c")])])

case("CX-02", "correlated_same_device", "watts", None,
     "CT ratio error upwards (x1.25): IC and PWR both 25 % high. Still unidentifiable (both sides scale together).",
     [Frm("f1", 0, "7C41D9", 241, 20000, "auto", [
         Smp(24, 1880, "9.20", "239.0", ct="1.25", exp="c"), Smp(0, 44, "0.19", "239.6", ct="1.25", exp="c")])])

case("CX-03", "correlated_same_device", "documented", {"nameplate_w": "2500"},
     "IC meaning change alone (firmware variant reports IC in 20 mA counts), PWR correct. At running load the bound is violated "
     "although PWR is right (the assessment must implicate every input, not PWR); at idle the halved current still leaves room "
     "within the tolerance, so it passes (not identifiable at that point).",
     [Frm("f1", 0, "2E90B4", 720, 10401, "auto", [
         Smp(24, 2150, "9.86", "240.6", ic_lsb=F(2, 100), exp="x"), Smp(0, 61, "0.26", "242.4", ic_lsb=F(2, 100), rs="0", exp="c")])])

case("CX-04", "correlated_same_device", "documented", {"nameplate_w": "2500"},
     "IC and PWR meanings change together (IC in 20 mA counts, PWR in 50 W counts): both halve, the relation still holds -> "
     "CONSISTENT, unidentifiable.",
     [Frm("f1", 0, "2E90B4", 721, 10401, "auto", [
         Smp(24, 2150, "9.86", "240.6", kind="50w", ic_lsb=F(2, 100), exp="c"),
         Smp(0, 61, "0.26", "242.4", kind="50w", ic_lsb=F(2, 100), rs="0", exp="c")])])

case("CX-05", "correlated_same_device", "documented", {"nameplate_w": "2500"},
     "Nameplate re-programmed LOWER on the device (NP 1500 W, vendor section 5, no in-band signal) while the declared context still "
     "says 2500: % readings are inflated by 5/3 -> CONTRADICTED at running and idle load. PWR's encoding is as documented; the "
     "wrong input is the context.",
     [Frm("f1", 0, "7C41D9", 242, 20000, "auto", [
         Smp(24, 1880, "9.20", "239.0", np_dev=1500, exp="x"), Smp(0, 41, "0.18", "239.4", np_dev=1500, rs="0", exp="x")])])

case("CX-06", "correlated_same_device", "documented", {"nameplate_w": "2500"},
     "Nameplate re-programmed HIGHER on the device (NP 3500 W) while the context says 2500: % readings are deflated -> CONSISTENT, "
     "unidentifiable by an upper bound.",
     [Frm("f1", 0, "7C41D9", 243, 20000, "auto", [
         Smp(24, 1880, "9.20", "239.0", np_dev=3500, exp="c"), Smp(0, 41, "0.18", "239.4", np_dev=3500, rs="0", exp="c")])])

case("CX-07", "correlated_same_device", "documented", {"nameplate_w": "2500"},
     "The silent change (PWR in watts, read as %) MASKED by a simultaneous IC meaning change (IC in 0.1 mA counts, read as 10 mA): "
     "idle 41 W reads as 1025 W but the current reads as 18 A, so V x I = 4309 VA and the bound holds -> CONSISTENT, unidentifiable.",
     [Frm("f1", 0, "7C41D9", 244, 20000, "auto", [
         Smp(24, 40, "0.17", "239.5", kind="watts", ic_lsb=F(1, 10000), rs="0", exp="c"),
         Smp(0, 41, "0.18", "239.4", kind="watts", ic_lsb=F(1, 10000), rs="0", exp="c")])])

# --------------------------------------------------------------------------- 10. downward_drift
case("DD-01", "downward_drift", "watts", None,
     "B-F2-2: in the watts world the device silently switches PWR to kilowatts (1880 W -> 2, idle 41 W -> 0). An upper bound "
     "cannot see a downward change: every sample is CONSISTENT and the change is not identifiable by this expectation.",
     [Frm("f1", 0, "7C41D9", 250, 20000, "auto", [
         Smp(96, 1880, "9.20", "239.0", kind="kw", exp="c"), Smp(72, 1895, "9.26", "238.8", kind="kw", exp="c"),
         Smp(48, 1902, "9.30", "238.6", kind="kw", exp="c"), Smp(24, 41, "0.18", "239.4", kind="kw", rs="0", exp="c"),
         Smp(0, 39, "0.17", "239.6", kind="kw", rs="0", exp="c")])])

case("DD-02", "downward_drift", "watts", None,
     "Gradual downward calibration drift of PWR (-2 % to -12 % across the batch), watts world. All CONSISTENT; not identifiable.",
     [Frm("f1", 0, "7C41D9", 251, 20000, "auto", [
         Smp(96, 1880, "9.20", "239.0", gain="0.98", pwr_ok=False, exp="c"), Smp(72, 1884, "9.21", "238.9", gain="0.96", pwr_ok=False, exp="c"),
         Smp(48, 1879, "9.19", "239.0", gain="0.94", pwr_ok=False, exp="c"), Smp(24, 1886, "9.22", "238.8", gain="0.91", pwr_ok=False, exp="c"),
         Smp(0, 1882, "9.20", "238.9", gain="0.88", pwr_ok=False, exp="c")])])

case("DD-03", "downward_drift", "documented", {"nameplate_w": "2500"},
     "A % reading that is far too low: the device silently reports kilowatts, read as % of 2500 W (2 kW -> 2 % = 50 W). CONSISTENT, "
     "not identifiable.",
     [Frm("f1", 0, "7C41D9", 252, 20000, "auto", [
         Smp(24, 1880, "9.20", "239.0", kind="kw", exp="c"), Smp(0, 41, "0.18", "239.4", kind="kw", rs="0", exp="c")])])

case("DD-04", "downward_drift", "documented", {"nameplate_w": "2500"},
     "Firmware 1.x on 2E90B4, PWR calibration drifted 10 % and 15 % low. CONSISTENT, not identifiable.",
     [Frm("f1", 0, "2E90B4", 730, 10401, "auto", [
         Smp(24, 2150, "9.85", "240.6", gain="0.90", pwr_ok=False, exp="c"), Smp(0, 2160, "9.89", "240.5", gain="0.85", pwr_ok=False, exp="c")])])

# --------------------------------------------------------------------------- 11. context
case("CN-01", "context", "documented", None,
     "% binding without a nameplate context: every % sample is UNEVALUABLE (context_missing), never a pass.",
     [Frm("f1", 0, "7C41D9", 260, 20000, "auto", [
         Smp(48, 1872, "9.17", "238.2", exp="u", reasons=["context_missing"], why="No nameplate_w context declared."),
         Smp(24, 1866, "9.14", "238.3", exp="u", reasons=["context_missing"], why="As above."),
         Smp(0, 41, "0.18", "239.4", rs="0", exp="u", reasons=["context_missing"], why="As above.")])])

case("CN-02", "context", "documented", None,
     "No nameplate context, two devices: the power_w binding (2E90B4, firmware 1.x) needs no context and is evaluated; the % "
     "binding (7C41D9, firmware 2.x) is UNEVALUABLE (context_missing).",
     [Frm("f1", 0, "2E90B4", 740, 10401, "auto", [Smp(24, 2150, "9.85", "240.6", exp="c"), Smp(0, 61, "0.26", "242.4", rs="0", exp="c")]),
      Frm("f2", 60, "7C41D9", 261, 20000, "auto", [
          Smp(24, 1880, "9.20", "239.0", exp="u", reasons=["context_missing"], why="No nameplate_w context declared."),
          Smp(0, 1875, "9.18", "239.1", exp="u", reasons=["context_missing"], why="As above.")])])

case("CN-03", "context", "documented", None,
     "No nameplate context, and the sample is a silent-change idle reading (PWR in watts, read as %). With a context it would be "
     "CONTRADICTED; without one it is UNEVALUABLE (context_missing): no pass, and no detection.",
     [Frm("f1", 0, "7C41D9", 262, 20000, "auto", [
         Smp(0, 42, "0.18", "239.2", kind="watts", rs="0", exp="u", reasons=["context_missing"], why="No nameplate_w context declared.")])])

case("CN-04", "context", "documented", {"nameplate_w": "2000"},
     "The declared context is used, not a constant: a 2000 W nameplate (device NP 2000) gives 94 % = 1880 W, CONSISTENT. With "
     "2500 W wrongly assumed it would read 2350 W > 2223.8 W (a false alarm).",
     [Frm("f1", 0, "7C41D9", 263, 20000, "auto", [
         Smp(24, 1880, "9.20", "239.0", np_dev=2000, exp="c"), Smp(0, 41, "0.18", "239.4", np_dev=2000, rs="0", exp="c")])])

case("CN-05", "context", "documented", {"nameplate_w": "2430"},
     "Non-round context (2430 W, so 24.3 W per %), exact boundary: 80 % -> 1944 W = 1919 + 25 (CONSISTENT by equality) and, one IC "
     "count lower, 1944 > 1941.625 (CONTRADICTED). The device's NP is actually 2390 W, so the declared context is 40 W too high.",
     [Frm("f1", 0, "7C41D9", 264, 20000, "auto", [
         Smp(24, 1912, "8.08", "237.5", np_dev=2390, exp="c", note="80 % of the device's 2390 W = 1912 W; PF 0.9964."),
         Smp(0, 1912, "8.07", "237.5", np_dev=2390, exp="x", note="Same, one IC count lower.")])])


# --------------------------------------------------------------------------- build

def wire_counts(world, major, s: Smp):
    kind = s.kind or MAPPED_KIND[(world, major)]
    p_meas = (s.P * s.gain + s.err) * s.ct
    i_sense = s.I * s.ct
    ic = rhu(i_sense / s.ic_lsb)
    vl = rhu(s.V * 10)
    if kind == "pct":
        pwr = rhu(p_meas * 100 / s.np_dev)
    elif kind == "va":
        pwr = rhu(s.V * i_sense)
    elif kind == "garbled":
        pwr = None
    else:
        pwr = rhu(p_meas / UNIT_W[kind])
    if kind in ("25w", "pct", "50w") and pwr is not None and pwr >= 255:
        pwr = 255
    return kind, p_meas, pwr, ic, vl


def items_for(world, major, s: Smp, kind, pwr, ic, vl):
    rs = s.rs or ("2" if s.P > 500 else "0")
    td, ts = ("182", "68") if rs in ("1", "2") else ("150", "80")
    fields = {"RS": rs, "PWR": None if pwr is None else str(pwr), "IC": str(ic), "VL": str(vl), "TD": td, "TS": ts}
    fields.update(s.text)
    return [[k, fields[k]] for k in ("RS", "PWR", "IC", "VL", "TD", "TS") if k not in s.omit]


def build():
    out_cases, per_cat = [], {}
    for cdef in CASES:
        world, ctx = cdef["world"], cdef["context"]
        frames, truth, expected = [], [], []
        for fr in cdef["frames"]:
            major = int(fr.fv) // 10000
            header = [["ID", fr.dev], ["SQ", fr.sq], ["FV", fr.fv]]
            header.append(["TB", fr.tb])                      # "auto", "auto-N", "omit" or 8 literal hex digits (harness resolves)
            if fr.cy:
                header.append(["CY", str(CY[fr.dev])])
            samples = []
            for idx, s in enumerate(fr.samples):
                kind, p_meas, pwr, ic, vl = wire_counts(world, major, s)
                items = items_for(world, major, s, kind, pwr, ic, vl)
                samples.append([s.age, items])
                if "PWR" in s.omit:
                    assert s.exp is None
                    continue
                mapped = MAPPED_KIND.get((world, major))
                binding = BINDING[mapped] if mapped else None
                pwr_text = dict(items)["PWR"]
                ic_text, vl_text = dict(items).get("IC"), dict(items).get("VL")
                # ---- truth flags
                default_pwr_ok = (kind == mapped) and s.ct == 1
                pwr_ok = default_pwr_ok if s.pwr_ok is None else s.pwr_ok
                np_ok = binding != "power_pct_of_nameplate" or ctx is None or F(ctx["nameplate_w"]) == s.np_dev
                default_other_ok = s.ct == 1 and s.ic_lsb == F(1, 100) and np_ok
                other_ok = default_other_ok if s.other_ok is None else s.other_ok
                assumption_fail = (s.ct != 1 or s.ic_lsb != F(1, 100) or not np_ok)        # approved_scalings / nameplate_context
                vi_true = s.V * s.I
                budget = None
                if pwr_ok and other_ok and mapped and pwr is not None and pwr_text.isdigit():
                    per = F(ctx["nameplate_w"]) / 100 if (mapped == "pct" and ctx) else (s.np_dev / 100 if mapped == "pct" else UNIT_W[mapped])
                    budget = abs(int(pwr_text) * per - s.P) + abs(vi_true - F(ic) * F(vl) / 1000)
                within = (not assumption_fail) and (budget is None or budget <= TOL)
                if s.within is not None:
                    within = s.within
                assert s.P <= vi_true, f"{cdef['id']} {fr.label}@{s.age}: true P exceeds true V x I"
                # ---- expected, by hand (s.exp) and checked against the declared arithmetic
                exp = {"frame": fr.label, "age": s.age, "item": idx, "binding": binding}
                hand = s.why
                if s.exp in ("c", "x"):
                    assert pwr_text.isdigit() and ic_text.isdigit() and vl_text.isdigit()
                    count, icn, vln = int(pwr_text), int(ic_text), int(vl_text)
                    if binding == "power_pct_of_nameplate":
                        npw = F(ctx["nameplate_w"])
                        lhs = count * npw / 100
                        lhs_txt = f"PWR {count} % x nameplate {dec(npw)} W / 100 = {dec(lhs)} W"
                    elif mapped == "25w":
                        lhs = F(count * 25)
                        lhs_txt = f"PWR {count} counts x 25 W = {dec(lhs)} W"
                    else:
                        lhs = F(count)
                        lhs_txt = f"PWR {count} counts x 1 W = {dec(lhs)} W"
                    v, i = F(vln, 10), F(icn, 100)
                    rhs = v * i
                    outcome = "contradicted" if lhs > rhs + TOL else "consistent"
                    assert {"consistent": "c", "contradicted": "x"}[outcome] == s.exp, f"{cdef['id']} {fr.label}@{s.age}: hand {s.exp} but arithmetic {outcome} ({lhs} vs {rhs})"
                    rel = "<=" if outcome == "consistent" else ">"
                    hand = (f"lhs = {lhs_txt}; rhs = VL {vln} x 0.1 V x IC {icn} x 0.01 A = {dec(v)} V x {dec(i)} A = {dec(rhs)} W; "
                            f"{dec(lhs)} {rel} {dec(rhs)} + 25 = {dec(rhs + TOL)} -> {outcome} (rhs + 25 - lhs = {dec(rhs + TOL - lhs)} W)")
                    exp.update(outcome=outcome, unevaluable_reasons=[], lhs_w=dec(lhs), rhs_w=dec(rhs))
                elif s.exp == "u":
                    assert s.reasons, cdef["id"]
                    exp.update(outcome="unevaluable", unevaluable_reasons=s.reasons, lhs_w=None, rhs_w=None)
                elif s.exp == "n":
                    exp.update(outcome="no_assessment", unevaluable_reasons=[], lhs_w=None, rhs_w=None)
                else:
                    raise AssertionError(f"{cdef['id']}: no expectation for a PWR-bearing sample")
                correct = pwr_ok and other_ok
                exp["identifiable"] = True if correct else (exp["outcome"] == "contradicted")
                exp["hand_calculation"] = hand
                expected.append(exp)
                meaning = MEANING[kind]
                note = s.note
                if kind == "pct":
                    note = (note + " " if note else "") + f"Device NP {dec(s.np_dev)} W."
                if s.ct != 1:
                    note = (note + " " if note else "") + f"CT ratio x{dec(s.ct)}: sensed current {dec(s.I * s.ct)} A, device-computed P {dec(p_meas)} W."
                if s.ic_lsb != F(1, 100):
                    note = (note + " " if note else "") + f"IC sent as {dec(s.ic_lsb * 1000)} mA per count."
                if s.gain != 1 or s.err != 0:
                    note = (note + " " if note else "") + f"Device power measurement {dec(p_meas)} W vs true {dec(s.P)} W."
                if budget is not None:
                    note = (note + " " if note else "") + f"Error vs truth (|lhs - P| + |VI - rhs|) = {dec(budget)} W."
                truth.append({"frame": fr.label, "age": s.age, "item": idx, "true_power_w": dec(s.P), "true_current_a": dec(s.I),
                              "true_voltage_v": dec(s.V), "pwr_meaning_on_wire": meaning, "pwr_interpretation_correct": pwr_ok,
                              "other_inputs_correct": other_ok, "within_applicability": within, "note": note.strip()})
                per_cat.setdefault(cdef["category"], 0)
                per_cat[cdef["category"]] += 1
            frames.append({"label": fr.label, "received_offset_s": fr.offset, "ftype": "R", "header": header, "samples": samples, "crc": fr.crc})
        offsets = [f["received_offset_s"] for f in frames]
        assert offsets == sorted(offsets), cdef["id"]
        entry = {"id": cdef["id"], "category": cdef["category"], "description": cdef["description"], "world": cdef["world"]}
        if ctx is not None:
            entry["context"] = ctx
        entry.update(frames=frames, truth=truth, expected=expected)
        out_cases.append(entry)
    ids = [c["id"] for c in out_cases]
    assert len(ids) == len(set(ids))
    return out_cases, per_cat


def pretty(obj, level=0) -> str:
    """Deterministic JSON: objects one key per line; arrays without objects inline when short (frames stay readable)."""
    pad, inner = " " * level, " " * (level + 1)
    if isinstance(obj, dict):
        if not obj:
            return "{}"
        return "{\n" + ",\n".join(f"{inner}{json.dumps(k)}: {pretty(v, level + 1)}" for k, v in obj.items()) + "\n" + pad + "}"
    if isinstance(obj, list):
        flat = json.dumps(obj, ensure_ascii=True, separators=(", ", ": "))
        if "{" not in flat and len(flat) <= 140:
            return flat
        return "[\n" + ",\n".join(inner + pretty(v, level + 1) for v in obj) + "\n" + pad + "]"
    return json.dumps(obj, ensure_ascii=True)


def main():
    cases, per_cat = build()
    doc = {
        "_about": "Withheld synthetic validation cases for Experiment 02 (B-F2-1/B-F2-2 expectation). Authored blind to the implementation.",
        "format_version": 1,
        "T0": "2026-10-01T22:37:54Z",
        "_notes": [
            "expected[].item and truth[].item are the 0-based position of the sample item within its frame (needed where one frame "
            "carries two items with the same age, cases IV-10..IV-12).",
            "expected lists every PWR-bearing sample item. A sample item without PWR must produce no assessment and is not listed. "
            "outcome no_assessment: the PWR item yields no observation (quarantined frame, or PWR=255 saturated).",
            "unevaluable_reasons is the set of distinct reason codes, sorted; the hand_calculation text names the input each concerns.",
            "Outcomes assume evaluation after every frame of the case has been delivered (knowledge time = end of the case).",
            "binding is null where no binding applies (firmware generation without a mapping).",
        ],
        "cases": cases,
    }
    text = pretty(doc) + "\n"
    assert json.loads(text) == doc
    (HERE / "cases.json").write_text(text)
    total = sum(per_cat.values())
    print(f"{len(cases)} cases, {total} PWR-bearing samples")
    for cat, n in per_cat.items():
        print(f"  {cat:28s} cases={sum(1 for c in cases if c['category'] == cat):2d}  pwr_samples={n}")


if __name__ == "__main__":
    main()
