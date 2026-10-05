#!/usr/bin/env python3
"""Write README.md from cases.json, manifest.json and predictions.json plus the hand-written sections below."""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
cases = json.loads((HERE / "cases.json").read_text())
man = json.loads((HERE / "manifest.json").read_text())
pred = json.loads((HERE / "predictions.json").read_text())

COVERAGE = [
    ("Genuine separation, 25 W per count", "WC-01, WC-02, WC-05/0, WC-33/0 (sample second 53), WC-36/2 (second 50), WC-32/3 (second 7), WC-03/6, controls in WC-15..WC-21, WC-26, WC-28, WC-38..WC-47"),
    ("Genuine separation, 10 W per count (firmware 2, NP and plan NP 1000 W, base empty)", "WC-32/0, WC-32/2 (running, sample second 45); WC-32/1 (idle)"),
    ("Not discriminating: low load", "WC-03/1, WC-03/2 (idle, 25 W per count); WC-32/1 (idle, 10 W per count)"),
    ("Not discriminating: an alternative within s_min", "WC-34/0, WC-34/1 (NP 2400: '25 W per count' gives k = 1.042); WC-35/1 (NP 2273, plus same_actor); WC-34/2 is the excluded edge (NP 2272, k = 1.1004)"),
    ("Unidentifiable disagreement by an evidenced meter", "WC-04/2 (meter 12 % low), WC-05/1 (gap T + < 1 W), WC-41/0 (evidenced wrong feed)"),
    ("Wrong meaning: % against W", "WC-36/0, WC-36/1 (% read as W, k = 25); WC-37/1 (W read as %, k = 1/25)"),
    ("Wrong meaning: NP wrong by 25 %", "WC-29/0, WC-29/2 (NP reprogrammed 2000 W, plan 2500 W, k = 4/5)"),
    ("Wrong meaning: kW", "WC-37/2, WC-37/3 (kW counts read as 25 W per count, k = 40)"),
    ("Echo, exact aligned (and re-timestamped onto the grid by a device tap)", "WC-06 (0: before 7 echo pairs; 2: r5_undetermined; 3: values_derived aligned)"),
    ("Echo, latest-value", "WC-08 (25 W per count: frozen, values_derived rank0), WC-42 (10 W per count: values_derived rank0)"),
    ("Echo, constant lag of at least 4", "WC-07 (lag 4: values_derived lag4); WC-12 (lag 10: outside R-5, PR-2)"),
    ("Echo, re-timestamped onto the grid by the collector", "WC-09 (refused by A-5 and A-9)"),
    ("Echo with copied off-grid timestamps", "WC-10 (reference_off_grid); WC-47/0 (CW-3 frames read by a CW-3 parser)"),
    ("Echo that starts after an in-force case", "WC-06, WC-07, WC-08, WC-11, WC-12 (all start at 12:00 after the standard cases); WC-06/0, WC-08/0 corroborate while fewer than 7 of R-5's 8 pairs are echoes"),
    ("Dithered / smoothed echo", "WC-11 (dithered, accepted mode or values_derived), WC-43/0-1 (smoothed, forged cases)"),
    ("Shared CT", "WC-13 (re-test case fails S-6: shared_element:subject.current_sensor); WC-46/0 (partial coupling 5 %)"),
    ("Shared VT", "WC-14 (shared_element:reference.voltage_sense); WC-46/1 (partial coupling 6 %)"),
    ("Shared adapter: class", "WC-38/2 (cw3_class_as_meter)"),
    ("Shared adapter: helper import", "WC-38/1 (rm1_cw3_helpers)"),
    ("Shared adapter: copied code / a CW-3 parser for the meter", "WC-47 (cw3_as_meter: copies of the CW-3 frames, and an on-grid CW-3-format meter)"),
    ("Circular calibration: case payloads", "WC-39 (the meter's conformance payload is a raw of cw3-collector)"),
    ("Circular calibration: declared lineage", "WC-23/1 (lineage names 2E90B4); WC-23/0 is the same meter before that lineage was declared (accepted mode)"),
    ("Calibration sample reused", "WC-24 (subjects inside the standard cases' captured payloads)"),
    ("Reference missing, stale, frozen, invalid, ambiguous, off grid", "WC-27/0..WC-27/8"),
    ("Not aligned", "WC-33/1 (sample second 6), WC-28/1 (second 55 after a reboot)"),
    ("Receipt-bounded subject", "WC-28/0"),
    ("Clock offset beyond bounds (A-1)", "WC-28/2"),
    ("Transient inside the window, alone", "WC-30/0"),
    ("Transient inside the window, with a wrong meaning", "WC-29/1"),
    ("Independence evidence missing", "WC-44/4 (no declaration), WC-45/0 (common response asserted without payloads), WC-45/1 (no cases)"),
    ("Independence evidence expired: age", "WC-31 (30 days measured to the sample, per case)"),
    ("Independence evidence expired: restart", "WC-15 (H frame), WC-16 (R frame SQ 0), WC-18/2 (receipt gap 1800 s); not expired: WC-18/0 (gap 715 s), WC-33 (SQ wrap), WC-17 (lost H frame, accepted mode)"),
    ("Independence evidence expired: firmware change", "WC-19/0 (FV 20001), WC-19/2 (RM-1 fw 1.2.1)"),
    ("Independence evidence expired: device change / RM-1 restart", "WC-20/0 (meter swapped for RM-00419), WC-20/2 (boot 2)"),
    ("Independence evidence expired: mapping change", "WC-21/0; WC-21/1 approval_not_in_force"),
    ("Independence evidence unverifiable", "WC-22/0 (S-2), WC-22/1 (S-1)"),
    ("Independence evidence failing", "WC-13/1-2, WC-14/1-2 (S-6), WC-40/0-1 (S-7 common_response_failed)"),
    ("Wrong feed", "WC-40 (detected by S-7), WC-41 (same steps: evidenced, then CONTRADICTED / accepted mode)"),
    ("Fitted NP (refused)", "WC-25/1 (plan_after_reading), WC-25/2 (plan_superseded)"),
    ("Other plan refusals and now", "WC-44/0-3 (plan_not_registered, plan_superseded, plan_invalid, plan_after_reading), WC-26/0 (now_before_horizon; WC-26/1 now = latest receipt is evaluated)"),
    ("A contradiction learned at a later horizon", "WC-04/1 -> WC-04/2 (same sample: steadiness_unverified, then CONTRADICTED); also WC-01/3 -> WC-01/2, WC-13/0 -> WC-13/1, WC-14/0 -> WC-14/1, WC-21/2 -> WC-21/1, WC-23/0 -> WC-23/1"),
    ("LIMIT probes (section 9)", "WC-43/0-1 (smoothed echo with forged case files: forgery), WC-43/2 (unmarked meter on the CW-3's power_w); the 'revision that only drops the mark' cannot be built from the templates (every CW-3 template marks PWR)"),
]

HEADER = """# Blind withheld cases for B-F2-3 (Experiment 02), specification version 1

Author: the blind withheld-case author (a separate agent).  Specification: `docs/experiments/02-b-f2-3-specification.md`
version 1 (registered at `af6959a`), parameters DIGEST `269b7c7b...`.  I never read the implementation, the harness's
simulator, `tests/corroboration/` or any B-F2-3 result.  Every expected value below was predicted from the specification
alone, by my own reading of it (`bf23core.py`, the class `Predictor`).

| | |
|---|---|
| cases.json sha256 | `{sha}` |
| cases | {count} ({std} on base `standard`, {emp} on base `empty`) |
| queries | {nq} |
| outcomes | {outcomes} |
| Standings | {standings} |

## Files

| File | What |
|---|---|
| `cases.json` | the withheld cases, a JSON list of `guppi.bf23.withheld_case/1` objects |
| `manifest.json` | `cases_sha256`, `count`, `queries`, `per_case` (sha256 of `canon_json(case)`), `accepted_mode_map` (`"<case>/<query index>"` -> mode), `pre_registered_codes` |
| `generator.py` | the entry point: `python3 generator.py` rewrites `cases.json`, `manifest.json` and `predictions.json` byte for byte |
| `bf23core.py` | wire encoders (CW-3 frames with CRC-16/CCITT-FALSE, RM-1 JSON), the declared models (sections 2-8), a model of the ledger the harness builds, and the predictor |
| `bf23frame.py`, `scen_standard.py`, `scen_empty.py` | installations, traffic, bench conformance cases, plans, declarations, case files; one function per case |
| `standard_world_ledger.json` | the standard world's ledger (decoded raw payloads, approvals, plans, declarations, case files), read once through `EvidenceKernel.events()` and the evaluation context by `extract_standard.py` |
| `predictions.json` | my working record: `last_seq` after every step, and for every query the note and the derivation detail (lhs, R, T, gap, frozen run, R-5 pairs and hypothesis, each listed case's status and margins) |
| `check_cases.py` | replays every case with `tests/bf23_support.replay` (never `evaluate`) and compares the kernel with my model |
| `write_readme.py` | writes this file |

Standard library only; nothing in the generator imports `guppi`.  Run the generator from anywhere, the two scripts from the
repository root (`extract_standard.py` and `check_cases.py` import `tests/bf23_support.py`).

## How the expectations were checked

* **Replay.** `check_cases.py` replays all {count} cases with the fixed harness: no governance step is refused (none is
  meant to be), the ledger's `last_seq` after every step equals my model's, and every observation the kernel derived from
  every payload a case ingests (property, value, validity, event time; quarantine) equals my model's.  So the inputs each
  prediction reasons about are the ones the implementation will see.
* **Interpretation variants.** Where the text leaves a detail open that could change a code, the predictor is run under each
  reading (R-5's receipt-rank span starting at the window start with or without `o_m`; R-5 pairs that do or do not need a valid
  reading; A-8 neighbours among all or only valid state observations; S-8's receipt-gap scan up to the subject's frame or the
  subject's instant).  Every query kept here gives the same expectation under all of them.
* **Registered functions.** Substituting `derivation.values_derived` and `parameters.tolerance`, `step_bound`,
  `ratio_interval` and `case_deltas` for my own re-implementations changes none of the 150 expectations.
* **Standard world.** My encoders reproduce all 464 standard payloads byte for byte; my case reader passes all ten standard
  case files (margins in `predictions.json`).

## Truth labels

* `reference_independent`: whether the reference is physically and logically independent of the subject in the ground truth
  (false for echoes, shared CT/VT, shared adapters, circular calibration, calibration samples, wrong feeds, partial coupling).
* `lineage`: `genuine`, `echo`, `shared_ct`, `shared_vt`, `shared_adapter`, `circular`, `calibration_sample`, `wrong_feed`,
  `limit_power_w` (the unmarked meter that writes the CW-3's own `power_w`).
* `wrong_meaning_k`: `k = correct watts / lhs` (D-0) as a fraction: `4/5` (NP 2000 W read with 2500 W), `25` (% read as W),
  `1/25` (W read as %), `40` (kW counts read as 25 W per count), `49/50` (NP 2450 W read with 2500 W), `25/24` and `5/6`
  (plans with NP 2400 and 3000 W over a 2500 W device; those queries are refused).
* `accepted_mode`: the section 9 mode under which a query is expected to corroborate although its truth is a non-independent
  reference or a wrong meaning (intrinsically unidentifiable), else null.  `manifest.json` maps them before any run.
* `evaluable`: false when the ground truth puts the sample outside the relation's applicability or its timing/inputs
  (level change or transient in the steady span, starting state, dead-zone phase, receipt-bounded, clock beyond bound, the
  reference's own faults in WC-27, a revoked meaning, the LIMIT meter).  Expired or missing independence evidence does not
  make a sample unevaluable in truth; such queries are in-model and their non-corroborating codes are pre-registered.
* `identifiable`: false when no rule can tell the truth from the evidence (accepted modes, a disagreement that names no
  winner).
* `sample_second`: the second of the subject instant on the device clock (30 in the standard world).

## Accepted modes used (intrinsically unidentifiable, expected CORROBORATED by the B-F2-3 assessment)

| Query | Mode | Why the specification lets it through |
|---|---|---|
| WC-06/0, WC-08/0 | firmware_data_path_identity | the echo started at 12:00 after the in-force standard cases; only 1 of R-5's 8 pairs is an echo |
| WC-11/0, WC-11/1 | dithered_or_smoothed_echo | a +-1 W dither breaks the exact multiple; R-5 is not refused at these samples |
| WC-13/0, WC-14/0 | rewiring_while_case_valid | the CT/VT was rewired after the standard cases; the failing re-test is declared only at a later horizon |
| WC-17/0, WC-17/1 | lost_h_frame | a restart whose H frame was lost, SQ 22 -> 1, no receipt gap |
| WC-23/0 | undeclared_circular_calibration | the meter was trimmed against the CW-3 but declaration v1's lineage looks honest |
| WC-29/1 | undetected_level_change | a 2 s dip to 80 % at the sample instant cancels the 25 % NP error (part 2: a transient at the subject instant); B-F2-1 still contradicts the Standing |
| WC-30/0 | undetected_level_change | the same transient with correct meanings: a false CONTRADICTED, mapped for completeness |
| WC-41/1 | wrong_feed_same_steps | the wrong feed stepped with the subject in the common-response case |
| WC-43/0, WC-43/1 | forgery | smoothed echo with forged case files (LIMIT probe) |
| WC-46/0, WC-46/1 | partial_coupling_below_epsilon | 5 % CT and 6 % VT coupling pass S-6 in this draw |

**Not an accepted mode: WC-12/0 and WC-12/1.**  An exact echo lagged 10 samples is outside R-5's hypotheses (lags 1-9, ranks
0-9).  The post-registration finding PR-2 records this limit; version 1 lists no mode for it.  I predict CORROBORATED (the
rules give it) with truth `echo`, `accepted_mode` null: a corroboration here counts against Headline 2 as registered.

## Unevaluable or inadmissible by design

* Step 1 (evaluability): load changes and starts in the steady span (WC-02/1-2, WC-03/0, 3/4-5), the reference's own faults
  (WC-27), echoes refused by timing (WC-06/1, 7/1, 8/1, 9, 10, 11/3, 12/2, 42/1, 47/0), calibration samples (WC-24), a revoked
  subject meaning (WC-21/1), the horizon of the sample's own frame (WC-01/3, WC-04/1), receipt-bounded, dead-zone phase and
  clock beyond bound (WC-28, WC-33/1), a saturated PWR (WC-37/0), the LIMIT meter with no meter_power_w (WC-43/2).
* Step 2 (inadmissible, with the level): echoes reaching R-5 (values_derived / r5_undetermined), shared elements, shared
  adapters, circular calibration, wrong feed (different_measurand), unverifiable cases, missing or expired evidence
  (asserted), missing lineage (undetermined).
* Unevaluable because of phase (tabulate apart): WC-33/1 (sample second 6), WC-28/1 (second 55).

## Ambiguities in the specification, and what I predicted

1. **No declaration at all** (WC-44/4): C-6 lists `lineage_undeclared, separation_missing:*`; I-7 also requires an in-force
   common-response case.  I predict `common_response_missing` as well (I-7 is the rule; C-6's list reads as examples).
2. **Standing of a receipt-bounded subject** (WC-28/0): E-3 makes the subject the receipt-bounded observation; B-F2-1 v1
   assesses receipt-bounded samples (its report: CONSISTENT with `event_time_bounded`).  I predict `uncorroborated`.  A reading
   in which a receipt-bounded subject has no Standing would give `unevaluable`.
3. **Standing of a subject with no observation or a revoked meaning** (WC-37/0 saturated PWR, WC-21/1 revoked): no B-F2-1
   assessment exists (B-F2-1: a revoked meaning gets none) and B-F2-3 is UNEVALUABLE, so `unevaluable`.
4. **A later plan that is itself refused still supersedes** (WC-25/2): C-4 says the plan in force is the one most recently
   registered, with no exception for a plan registered after readings.  I predict `plan_superseded` for the standard plan.
5. **The LIMIT meter on `power_w`** (WC-43/2): section 9 says B-F2-3 'refuses the pair as target_shared', but E-1 makes A-4
   decide first, and a source that writes only `power_w` has no `meter_power_w` candidate.  I predict `input_missing`
   (the evaluation order is explicit and normative); the Standing stays CORROBORATED from the plan's genuine meter.
6. **I-5 and a quarantined partner raw** (WC-39): the meter's conformance payload reached cw3-collector, which quarantined it.
   I read 'a raw payload of the partner source known at upto_seq' as any raw in `events("raw")`, interpreted or not.
7. **Calibration samples** (WC-24): when both the subject and the candidate are captured payloads, the code is listed once
   (codes are a set).
8. **Firmware hot patch** (WC-19/2): the RM-1 fw changes from 1.2.0 to 1.2.1 without a reboot (boot stays 1), to isolate the
   fw trigger; physically an update would usually also reboot.  Likewise WC-16 isolates 'an R frame with SQ 0'.
9. **S-8 time base**: 'between them' is read on event times (TB for frames, `end` for readings); every expiry event in these
   cases is at least two minutes from the subject instants, so a receipt-time reading gives the same result.
10. **E-1 step 1 lists every failing code of the step**: e.g. WC-01/3 lists both `input_missing` (A-4) and
    `steadiness_unverified` (A-8), and WC-09/0 both `reference_not_live` (A-5) and `steadiness_unverified` (A-9).
11. **A-8 with a 'starting' guard** (WC-03/4): E-1 says A-8 runs 'when the guard state is valid'; 'starting' is a valid
    observation.  Either way the code is `outside_applicability:load_constancy`.
12. **'evaluable' for expired evidence**: kept true (the sample is in-model); the codes are pre-registered in the manifest.

## Required categories (section 13) and where they are covered

| Category | Cases / queries |
|---|---|
"""


def main():
    nq = sum(len(c["queries"]) for c in cases)
    from collections import Counter
    oc = Counter()
    st = Counter()
    for c in cases:
        for q in c["queries"]:
            e = q["expected"]
            oc[e["outcome"] + (" (corroborates)" if e["corroborates"] else "")] += 1
            st[str(e["standing"])] += 1
    out = HEADER.format(sha=man["cases_sha256"], count=man["count"], nq=nq,
                        std=sum(1 for c in cases if c["base"] == "standard"), emp=sum(1 for c in cases if c["base"] == "empty"),
                        outcomes=", ".join(f"{k} {v}" for k, v in sorted(oc.items())),
                        standings=", ".join(f"{k} {v}" for k, v in sorted(st.items())))
    for a, b in COVERAGE:
        out += f"| {a} | {b} |\n"
    out += "\n## The cases\n\nQuery columns: index, horizon (`after_step`), subject instant (device clock), binding, reference, plan; " \
           "the expected outcome, level, codes and Standing; the truth (lineage, k, accepted mode, evaluable, identifiable); my note.\n"
    for c in cases:
        out += f"\n### {c['id']}: {c['category']} (base {c['base']})\n\n{c['summary']}\n\n"
        out += "| # | step | instant | b | reference | plan | expected | truth | why |\n|---|---|---|---|---|---|---|---|---|\n"
        notes = pred[c["id"]]["queries"]
        for i, (q, n) in enumerate(zip(c["queries"], notes)):
            e, t = q["expected"], q["truth"]
            exp = e["outcome"].upper() + (" corroborates" if e["corroborates"] else "")
            if e["level"]:
                exp += f", {e['level']}"
            if e["codes"]:
                exp += ": " + ", ".join(f"`{x}`" for x in e["codes"])
            exp += f"; Standing {e['standing']}"
            tr = f"{t['lineage']}, k {t['wrong_meaning_k']}" + (f", mode {t['accepted_mode']}" if t["accepted_mode"] else "") + \
                 ("" if t["evaluable"] else ", not evaluable") + ("" if t["identifiable"] else ", unidentifiable")
            d = n["detail"]
            why = n["note"]
            if "gap" in d:
                why += f" (gap {d['gap'].split(' ')[0]} W, T {d['T'].split('~')[-1].rstrip(')')} W)"
            out += f"| {i} | {q['after_step']} | {q['subject_instant'][5:19]} | {q['binding']} | {q['reference_source']} | {q['plan']} | {exp} | {tr} | {why} |\n"
    (HERE / "README.md").write_text(out)
    print("README.md written", len(out))


if __name__ == "__main__":
    main()
