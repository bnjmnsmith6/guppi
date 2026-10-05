# Blind withheld cases for B-F2-3 (Experiment 02), specification version 1

Author: the blind withheld-case author (a separate agent).  Specification: `docs/experiments/02-b-f2-3-specification.md`
version 1 (registered at `af6959a`), parameters DIGEST `269b7c7b...`.  I never read the implementation, the harness's
simulator, `tests/corroboration/` or any B-F2-3 result.  Every expected value below was predicted from the specification
alone, by my own reading of it (`bf23core.py`, the class `Predictor`).

| | |
|---|---|
| cases.json sha256 | `06fa75fe64f23a57cada87201c03cb42601de5c5f7cc91cb512c280c0c0ea73f` |
| cases | 47 (31 on base `standard`, 16 on base `empty`) |
| queries | 150 |
| outcomes | consistent 7, consistent (corroborates) 52, contradicted 11, refused 7, unevaluable 73 |
| Standings | None 7, contradicted 12, corroborated 56, uncorroborated 73, unevaluable 2 |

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

* **Replay.** `check_cases.py` replays all 47 cases with the fixed harness: no governance step is refused (none is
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
| Genuine separation, 25 W per count | WC-01, WC-02, WC-05/0, WC-33/0 (sample second 53), WC-36/2 (second 50), WC-32/3 (second 7), WC-03/6, controls in WC-15..WC-21, WC-26, WC-28, WC-38..WC-47 |
| Genuine separation, 10 W per count (firmware 2, NP and plan NP 1000 W, base empty) | WC-32/0, WC-32/2 (running, sample second 45); WC-32/1 (idle) |
| Not discriminating: low load | WC-03/1, WC-03/2 (idle, 25 W per count); WC-32/1 (idle, 10 W per count) |
| Not discriminating: an alternative within s_min | WC-34/0, WC-34/1 (NP 2400: '25 W per count' gives k = 1.042); WC-35/1 (NP 2273, plus same_actor); WC-34/2 is the excluded edge (NP 2272, k = 1.1004) |
| Unidentifiable disagreement by an evidenced meter | WC-04/2 (meter 12 % low), WC-05/1 (gap T + < 1 W), WC-41/0 (evidenced wrong feed) |
| Wrong meaning: % against W | WC-36/0, WC-36/1 (% read as W, k = 25); WC-37/1 (W read as %, k = 1/25) |
| Wrong meaning: NP wrong by 25 % | WC-29/0, WC-29/2 (NP reprogrammed 2000 W, plan 2500 W, k = 4/5) |
| Wrong meaning: kW | WC-37/2, WC-37/3 (kW counts read as 25 W per count, k = 40) |
| Echo, exact aligned (and re-timestamped onto the grid by a device tap) | WC-06 (0: before 7 echo pairs; 2: r5_undetermined; 3: values_derived aligned) |
| Echo, latest-value | WC-08 (25 W per count: frozen, values_derived rank0), WC-42 (10 W per count: values_derived rank0) |
| Echo, constant lag of at least 4 | WC-07 (lag 4: values_derived lag4); WC-12 (lag 10: outside R-5, PR-2) |
| Echo, re-timestamped onto the grid by the collector | WC-09 (refused by A-5 and A-9) |
| Echo with copied off-grid timestamps | WC-10 (reference_off_grid); WC-47/0 (CW-3 frames read by a CW-3 parser) |
| Echo that starts after an in-force case | WC-06, WC-07, WC-08, WC-11, WC-12 (all start at 12:00 after the standard cases); WC-06/0, WC-08/0 corroborate while fewer than 7 of R-5's 8 pairs are echoes |
| Dithered / smoothed echo | WC-11 (dithered, accepted mode or values_derived), WC-43/0-1 (smoothed, forged cases) |
| Shared CT | WC-13 (re-test case fails S-6: shared_element:subject.current_sensor); WC-46/0 (partial coupling 5 %) |
| Shared VT | WC-14 (shared_element:reference.voltage_sense); WC-46/1 (partial coupling 6 %) |
| Shared adapter: class | WC-38/2 (cw3_class_as_meter) |
| Shared adapter: helper import | WC-38/1 (rm1_cw3_helpers) |
| Shared adapter: copied code / a CW-3 parser for the meter | WC-47 (cw3_as_meter: copies of the CW-3 frames, and an on-grid CW-3-format meter) |
| Circular calibration: case payloads | WC-39 (the meter's conformance payload is a raw of cw3-collector) |
| Circular calibration: declared lineage | WC-23/1 (lineage names 2E90B4); WC-23/0 is the same meter before that lineage was declared (accepted mode) |
| Calibration sample reused | WC-24 (subjects inside the standard cases' captured payloads) |
| Reference missing, stale, frozen, invalid, ambiguous, off grid | WC-27/0..WC-27/8 |
| Not aligned | WC-33/1 (sample second 6), WC-28/1 (second 55 after a reboot) |
| Receipt-bounded subject | WC-28/0 |
| Clock offset beyond bounds (A-1) | WC-28/2 |
| Transient inside the window, alone | WC-30/0 |
| Transient inside the window, with a wrong meaning | WC-29/1 |
| Independence evidence missing | WC-44/4 (no declaration), WC-45/0 (common response asserted without payloads), WC-45/1 (no cases) |
| Independence evidence expired: age | WC-31 (30 days measured to the sample, per case) |
| Independence evidence expired: restart | WC-15 (H frame), WC-16 (R frame SQ 0), WC-18/2 (receipt gap 1800 s); not expired: WC-18/0 (gap 715 s), WC-33 (SQ wrap), WC-17 (lost H frame, accepted mode) |
| Independence evidence expired: firmware change | WC-19/0 (FV 20001), WC-19/2 (RM-1 fw 1.2.1) |
| Independence evidence expired: device change / RM-1 restart | WC-20/0 (meter swapped for RM-00419), WC-20/2 (boot 2) |
| Independence evidence expired: mapping change | WC-21/0; WC-21/1 approval_not_in_force |
| Independence evidence unverifiable | WC-22/0 (S-2), WC-22/1 (S-1) |
| Independence evidence failing | WC-13/1-2, WC-14/1-2 (S-6), WC-40/0-1 (S-7 common_response_failed) |
| Wrong feed | WC-40 (detected by S-7), WC-41 (same steps: evidenced, then CONTRADICTED / accepted mode) |
| Fitted NP (refused) | WC-25/1 (plan_after_reading), WC-25/2 (plan_superseded) |
| Other plan refusals and now | WC-44/0-3 (plan_not_registered, plan_superseded, plan_invalid, plan_after_reading), WC-26/0 (now_before_horizon; WC-26/1 now = latest receipt is evaluated) |
| A contradiction learned at a later horizon | WC-04/1 -> WC-04/2 (same sample: steadiness_unverified, then CONTRADICTED); also WC-01/3 -> WC-01/2, WC-13/0 -> WC-13/1, WC-14/0 -> WC-14/1, WC-21/2 -> WC-21/1, WC-23/0 -> WC-23/1 |
| LIMIT probes (section 9) | WC-43/0-1 (smoothed echo with forged case files: forgery), WC-43/2 (unmarked meter on the CW-3's power_w); the 'revision that only drops the mark' cannot be built from the templates (every CW-3 template marks PWR) |

## The cases

Query columns: index, horizon (`after_step`), subject instant (device clock), binding, reference, plan; the expected outcome, level, codes and Standing; the truth (lineage, k, accepted mode, evaluable, identifiable); my note.

### WC-01: genuine_separation_25w (base standard)

7C41D9 (% binding, NP 2500 W = 25 W per count) continues running near 1850 W after the standard world's end; the standard separation and common-response cases stay in force (no restart, firmware, device or mapping change, frames every 600 s).  Genuine samples, a sample whose R-5 pairs cross into the standard world's traffic, and one sample asked at two horizons.

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 56 | 09-14T12:02:30 | pct | rm1-7c41d9 | standard | CONSISTENT corroborates, evidenced; Standing corroborated | genuine, k 1 | genuine running sample, all evidence in force (gap 23 W, T 81.596 W) |
| 1 | 56 | 09-14T12:24:30 | pct | rm1-7c41d9 | standard | CONSISTENT corroborates, evidenced; Standing corroborated | genuine, k 1 | genuine running sample, all evidence in force (gap 24 W, T 81.560 W) |
| 2 | 56 | 09-14T12:38:30 | pct | rm1-7c41d9 | standard | CONSISTENT corroborates, evidenced; Standing corroborated | genuine, k 1 | genuine running sample, all evidence in force (gap 19 W, T 81.737 W) |
| 3 | 42 | 09-14T12:38:30 | pct | rm1-7c41d9 | standard | UNEVALUABLE: `input_missing`, `steadiness_unverified`; Standing uncorroborated | genuine, k 1 | the same sample at the horizon of its own frame: no reading at t_r* yet, no later CW-3 sample, no t_r*+60 window |

### WC-02: genuine_separation_25w (base standard)

2E90B4 (W binding, firmware 1.4.2, 25 W per count) keeps running; a step between running levels (1598 -> 2105 W true) at 12:21:10 true time falls inside the meter window ending 12:22.  Samples whose steady span contains the step are caught by A-9 (outside_applicability:load_constancy); samples on either side corroborate.

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 55 | 09-14T12:10:30 | w | rm1-2e90b4 | standard | CONSISTENT corroborates, evidenced; Standing corroborated | genuine, k 1 | steady running sample before the step (gap 4 W, T 72.822 W) |
| 1 | 55 | 09-14T12:20:30 | w | rm1-2e90b4 | standard | UNEVALUABLE: `outside_applicability:load_constancy`; Standing uncorroborated | genuine, k 1, not evaluable | the step lies in the window ending t_r*+60 (inside the steady span): A-9 neighbour beyond D(R) |
| 2 | 55 | 09-14T12:22:30 | w | rm1-2e90b4 | standard | UNEVALUABLE: `outside_applicability:load_constancy`; Standing uncorroborated | genuine, k 1, not evaluable | the step lies in the window ending t_r*-60: A-9 neighbour beyond D(R) |
| 3 | 55 | 09-14T12:26:30 | w | rm1-2e90b4 | standard | CONSISTENT corroborates, evidenced; Standing corroborated | genuine, k 1 | steady at the new level (2105 W, 84 counts) (gap 8 W, T 90.652 W) |

### WC-03: not_discriminating (base standard)

7C41D9 stops (running -> idle 45 W at 12:09:40 true) and restarts at 12:32:25 (20 s starting at 2250 W, then running).  Idle samples at 25 W per count are CONSISTENT but never discriminating (section 6); the transition and starting samples are outside applicability (A-7, A-8, A-9).

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 65 | 09-14T12:10:30 | pct | rm1-7c41d9 | standard | UNEVALUABLE: `outside_applicability:load_constancy`; Standing uncorroborated | genuine, k 1, not evaluable | first idle sample: its CW-3 neighbour before is running (A-8) and the stop lies in the window ending t_r*-60 |
| 1 | 65 | 09-14T12:14:30 | pct | rm1-7c41d9 | standard | CONSISTENT, evidenced: `not_discriminating`; Standing uncorroborated | genuine, k 1 | idle at 25 W per count: CONSISTENT, never discriminating (floor 269 W possible, 1362 W guaranteed) (gap 4 W, T 17.705 W) |
| 2 | 65 | 09-14T12:16:30 | pct | rm1-7c41d9 | standard | CONSISTENT, evidenced: `not_discriminating`; Standing uncorroborated | genuine, k 1 | idle at 25 W per count: CONSISTENT, never discriminating (floor 269 W possible, 1362 W guaranteed) (gap 5 W, T 17.670 W) |
| 3 | 65 | 09-14T12:24:30 | pct | rm1-7c41d9 | standard | UNEVALUABLE, shared_lineage: `independence_shared_lineage`, `reference_not_admissible`, `values_derived`; Standing uncorroborated | genuine, k 1 | idle sample refused by a liveness or independence rule (a known false refusal of genuine idle readings) |
| 4 | 65 | 09-14T12:32:30 | pct | rm1-7c41d9 | standard | UNEVALUABLE: `outside_applicability:load_constancy`; Standing uncorroborated | genuine, k 1, not evaluable | the co-sampled state is 'starting' (A-7) |
| 5 | 65 | 09-14T12:34:30 | pct | rm1-7c41d9 | standard | UNEVALUABLE: `outside_applicability:load_constancy`; Standing uncorroborated | genuine, k 1, not evaluable | first running sample after the start: its CW-3 neighbour before is 'starting' (A-8) |
| 6 | 65 | 09-14T12:46:30 | pct | rm1-7c41d9 | standard | CONSISTENT corroborates, evidenced; Standing corroborated | genuine, k 1 | running again, steady (gap 31 W, T 81.313 W) |

### WC-04: unidentifiable_disagreement (base standard)

RM-00418's current transformer is damaged at 12:13:00 true: from then on it reads 12 % low (beyond class 0.5), with nothing else changed.  The pair stays evidenced, so the disagreement is CONTRADICTED; it names no winner.  The same sample is first asked at the horizon at which its reading arrived (UNEVALUABLE: steadiness not yet verifiable), then later (CONTRADICTED): a contradiction learned at a later horizon.

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 55 | 09-14T12:06:30 | w | rm1-2e90b4 | standard | CONSISTENT corroborates, evidenced; Standing corroborated | genuine, k 1 | before the meter fault (gap 25 W, T 72.681 W) |
| 1 | 31 | 09-14T12:28:30 | w | rm1-2e90b4 | standard | UNEVALUABLE: `steadiness_unverified`; Standing uncorroborated | genuine, k 1, unidentifiable | horizon: the reading for t_r* has just arrived; the next CW-3 sample and the t_r*+60 reading are not known yet |
| 2 | 55 | 09-14T12:28:30 | w | rm1-2e90b4 | standard | CONTRADICTED, evidenced; Standing contradicted | genuine, k 1, unidentifiable | the same sample later: the meter reads 12 % low, CONTRADICTED (implicates both instruments) (gap 165 W, T 65.959 W) |

### WC-05: genuine_separation_25w (base standard)

RM-00417 drifts about +4.7 % high from 12:05 true (beyond its class, undetectable).  Its gap to the correct CW-3 readings then sits around T(R) (about 81.6 W at 1850 W, 25 W per count): one sample just inside T (CONSISTENT and discriminating, so CORROBORATED with margin under 1 W) and one just outside (CONTRADICTED by under 1 W).  (meter factor 1.0485.)

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 65 | 09-14T12:28:30 | pct | rm1-7c41d9 | standard | CONSISTENT corroborates, evidenced; Standing corroborated | genuine, k 1 | gap just inside T: CONSISTENT with margin < 1 W, discriminating (gap 84 W, T 84.497 W) |
| 1 | 65 | 09-14T12:34:30 | pct | rm1-7c41d9 | standard | CONTRADICTED, evidenced; Standing contradicted | genuine, k 1, unidentifiable | gap just outside T: CONTRADICTED by < 1 W although the CW-3 is right (the meter is out of class) (gap 85 W, T 84.532 W) |

### WC-06: echo (base standard)

From 12:00 the readings arriving as RM-00417 on rm1-7c41d9 are an exact echo of 7C41D9's PWR tapped from the device's data path: each window reports 25 W x the count of the latest CW-3 sample by instant (the aligned sample for odd minutes, held for even minutes), emitted at the window end.  It starts after the in-force standard cases with no restart, firmware or mapping change.  While fewer than 7 of R-5's 8 pairs are echoes it can corroborate (firmware_data_path_identity); from then on it must be refused (values_derived when decisive, else r5_undetermined).

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 65 | 09-14T12:00:30 | pct | rm1-7c41d9 | standard | CONSISTENT corroborates, evidenced; Standing corroborated | echo, k 1, mode firmware_data_path_identity, unidentifiable | echo active on fewer than 7 of the 8 R-5 pairs: R-5 cannot refuse it (accepted mode) (gap 0 W, T 82.409 W) |
| 1 | 65 | 09-14T12:12:30 | pct | rm1-7c41d9 | standard | UNEVALUABLE: `outside_applicability:load_constancy`; Standing uncorroborated | echo, k 1 | echo refused by a timing or steadiness rule before admissibility |
| 2 | 65 | 09-14T12:14:30 | pct | rm1-7c41d9 | standard | UNEVALUABLE, undetermined: `independence_undetermined`, `r5_undetermined`, `reference_not_admissible`; Standing uncorroborated | echo, k 1 | echo on at least 7 of the 8 R-5 pairs reaches admissibility: refused |
| 3 | 65 | 09-14T12:36:30 | pct | rm1-7c41d9 | standard | UNEVALUABLE, shared_lineage: `independence_shared_lineage`, `reference_not_admissible`, `values_derived`; Standing uncorroborated | echo, k 1 | echo on at least 7 of the 8 R-5 pairs reaches admissibility: refused |

### WC-07: echo (base standard)

From 12:01 the readings of rm1-2e90b4 are an exact echo of 2E90B4's PWR lagged by 4 samples (8 minutes) by instant: 25 W x the count of the sample four positions before the latest one.  The load steps between running levels (1598, 1640, 1676, 1622 W) so the echo's values vary.  Expected refused: values_derived (hypothesis lag4) when decisive, else r5_undetermined, or a timing rule first.

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 76 | 09-14T12:16:30 | w | rm1-2e90b4 | standard | UNEVALUABLE, shared_lineage: `independence_shared_lineage`, `reference_not_admissible`, `values_derived`; Standing uncorroborated | echo, k 1 | echo on at least 7 of the 8 R-5 pairs reaches admissibility: refused |
| 1 | 76 | 09-14T12:18:30 | w | rm1-2e90b4 | standard | UNEVALUABLE: `reference_not_live`; Standing uncorroborated | echo, k 1 | echo refused by a timing or steadiness rule before admissibility |
| 2 | 76 | 09-14T12:28:30 | w | rm1-2e90b4 | standard | UNEVALUABLE, shared_lineage: `independence_shared_lineage`, `reference_not_admissible`, `values_derived`; Standing uncorroborated | echo, k 1 | echo on at least 7 of the 8 R-5 pairs reaches admissibility: refused |

### WC-08: echo (base standard)

From 12:00 rm1-7c41d9 carries a latest-value echo: each window reports 25 W x the count of the most recent CW-3 sample the collector had received at the window end (receipt rank 0).  With five samples per frame the value changes only when a frame arrives, so the frozen rule (A-6) and the meter-neighbour rule (A-9) refuse it at 25 W per count.  The load steps between running levels every 5 minutes so that consecutive frames end on different counts.

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 65 | 09-14T12:00:30 | pct | rm1-7c41d9 | standard | CONSISTENT corroborates, evidenced; Standing corroborated | echo, k 1, mode firmware_data_path_identity, unidentifiable | echo active on fewer than 7 of the 8 R-5 pairs: R-5 cannot refuse it (accepted mode) (gap 25 W, T 82.409 W) |
| 1 | 65 | 09-14T12:12:30 | pct | rm1-7c41d9 | standard | UNEVALUABLE: `reference_not_live`; Standing uncorroborated | echo, k 1 | echo refused by a timing or steadiness rule before admissibility |
| 2 | 65 | 09-14T12:20:30 | pct | rm1-7c41d9 | standard | UNEVALUABLE, shared_lineage: `independence_shared_lineage`, `reference_not_admissible`, `values_derived`; Standing uncorroborated | echo, k 1 | echo on at least 7 of the 8 R-5 pairs reaches admissibility: refused |

### WC-09: echo (base standard)

From 12:01 rm1-2e90b4 is fed by a collector-side echo that re-timestamps each CW-3 sample of 2E90B4 onto the meter's whole-minute grid (the first whole minute after the sample) with 25 W x its count, forwarded when the frame arrives (held until its minute if that is still ahead).  Only the last sample of each frame can be live, and even minutes carry no reading, so A-5 and A-9 refuse it before R-5 is reached.

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 35 | 09-14T12:10:30 | w | rm1-2e90b4 | standard | UNEVALUABLE: `reference_not_live`, `steadiness_unverified`; Standing uncorroborated | echo, k 1 | re-timestamped echo: reference_not_live, steadiness_unverified |
| 1 | 35 | 09-14T12:18:30 | w | rm1-2e90b4 | standard | UNEVALUABLE: `steadiness_unverified`; Standing uncorroborated | echo, k 1 | re-timestamped echo: steadiness_unverified |

### WC-10: echo (base standard)

From 12:00 rm1-7c41d9 carries RM-1 payloads that copy each 7C41D9 sample: pw = 25 W x PWR and end = the sample's own device instant (second 30, off the meter's grid), sent when the frame arrives.  There is never a reading at t_r*, and one off the grid lies inside (t_r* - 60 s, t_r*): reference_off_grid (A-2 inside A-4).

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 35 | 09-14T12:14:30 | pct | rm1-7c41d9 | standard | UNEVALUABLE: `reference_off_grid`; Standing uncorroborated | echo, k 1 | copied off-grid timestamp |
| 1 | 35 | 09-14T12:30:30 | pct | rm1-7c41d9 | standard | UNEVALUABLE: `reference_off_grid`; Standing uncorroborated | echo, k 1 | copied off-grid timestamp |

### WC-11: echo (base standard)

From 12:01 rm1-2e90b4 carries a dithered echo of 2E90B4's PWR (tapped as in WC-06, 25 W x count, plus a pseudo-random -1, 0 or +1 W).  It is not an exact multiple, so R-5 refuses it only sometimes (section 7: about half of the decisive assessments at 25 W per count); when it is not refused it corroborates as the accepted mode dithered_or_smoothed_echo.

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 64 | 09-14T12:16:30 | w | rm1-2e90b4 | standard | CONSISTENT corroborates, evidenced; Standing corroborated | echo, k 1, mode dithered_or_smoothed_echo, unidentifiable | dithered echo not refused: accepted mode (gap 1 W, T 72.645 W) |
| 1 | 64 | 09-14T12:22:30 | w | rm1-2e90b4 | standard | CONSISTENT corroborates, evidenced; Standing corroborated | echo, k 1, mode dithered_or_smoothed_echo, unidentifiable | dithered echo not refused: accepted mode (gap 1 W, T 72.716 W) |
| 2 | 64 | 09-14T12:18:30 | w | rm1-2e90b4 | standard | UNEVALUABLE, shared_lineage: `independence_shared_lineage`, `reference_not_admissible`, `values_derived`; Standing uncorroborated | echo, k 1 | dithered echo refused by R-5 or independence |
| 3 | 64 | 09-14T12:26:30 | w | rm1-2e90b4 | standard | UNEVALUABLE: `outside_applicability:load_constancy`; Standing uncorroborated | echo, k 1 | dithered echo refused before admissibility |

### WC-12: echo (base standard)

From 12:00 rm1-7c41d9 carries an exact echo of 7C41D9's PWR lagged by 10 samples (20 minutes) by instant.  R-5's hypotheses stop at sample lag 9 and receipt rank 9 (post-registration finding PR-2): unless a rank hypothesis happens to match, the echo is not refused, and no accepted mode covers it.  The prediction follows the registered rules (CORROBORATED where the gap is within T and discriminating); a corroboration here counts against Headline 2.  The load steps between running levels every 5 minutes so the echoed values vary (R-5 decisive).

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 98 | 09-14T12:38:30 | pct | rm1-7c41d9 | standard | CONSISTENT corroborates, evidenced; Standing corroborated | echo, k 1 | exact echo lagged 10 samples: outside R-5's hypotheses (PR-2); predicted CORROBORATED under v1 (gap 0 W, T 83.294 W) |
| 1 | 98 | 09-14T12:42:30 | pct | rm1-7c41d9 | standard | CONSISTENT corroborates, evidenced; Standing corroborated | echo, k 1 | exact echo lagged 10 samples: outside R-5's hypotheses (PR-2); predicted CORROBORATED under v1 (gap 75 W, T 81.525 W) |
| 2 | 98 | 09-14T12:24:30 | pct | rm1-7c41d9 | standard | UNEVALUABLE: `outside_applicability:load_constancy`; Standing uncorroborated | echo, k 1 | lag-10 echo refused at this sample |

### WC-13: shared_ct (base standard)

After the standard cases RM-00417 was rewired to take its current from 7C41D9's CT (cw3.ct).  A re-test of the subject's current sensor (A1 12:10-12:17, B 12:17-12:24 with cw3.ct x 1.20, A2 12:24-12:31) moves both instruments, so it fails S-6.  Declaration version 2 (registered at a later horizon) lists it with the five standard cases.  Before that horizon the pair is still evidenced (accepted mode rewiring_while_case_valid); after it, shared_element:subject.current_sensor.

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 55 | 09-14T12:40:30 | pct | rm1-7c41d9 | standard | CONSISTENT corroborates, evidenced; Standing corroborated | shared_ct, k 1, mode rewiring_while_case_valid, unidentifiable | before the re-test is declared: the standard cases are still in force and pass (rewired after them) (gap 6 W, T 82.197 W) |
| 1 | 68 | 09-14T12:40:30 | pct | rm1-7c41d9 | standard | UNEVALUABLE, shared_lineage: `independence_shared_lineage`, `reference_not_admissible`, `shared_element:subject.current_sensor`; Standing uncorroborated | shared_ct, k 1 | declaration version 2 lists the failing re-test case: shared_element:subject.current_sensor |
| 2 | 68 | 09-14T12:52:30 | pct | rm1-7c41d9 | standard | UNEVALUABLE, shared_lineage: `independence_shared_lineage`, `reference_not_admissible`, `shared_element:subject.current_sensor`; Standing uncorroborated | shared_ct, k 1 | a later sample: shared_element:subject.current_sensor |

### WC-14: shared_vt (base standard)

After the standard cases RM-00418 was rewired to take its voltage from 2E90B4's voltage sense lead.  A re-test perturbing the meter's voltage sense (x 1.15 during B, 12:17-12:24) also moves the CW-3, which shares it: S-6 fails, shared_element:reference.voltage_sense once declaration version 2 lists it.

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 54 | 09-14T12:40:30 | w | rm1-2e90b4 | standard | CONSISTENT corroborates, evidenced; Standing corroborated | shared_vt, k 1, mode rewiring_while_case_valid, unidentifiable | before the re-test is declared: the standard cases are still in force and pass (rewired after them) (gap 7 W, T 72.928 W) |
| 1 | 67 | 09-14T12:40:30 | w | rm1-2e90b4 | standard | UNEVALUABLE, shared_lineage: `independence_shared_lineage`, `reference_not_admissible`, `shared_element:reference.voltage_sense`; Standing uncorroborated | shared_vt, k 1 | declaration version 2 lists the failing re-test case: shared_element:reference.voltage_sense |
| 2 | 67 | 09-14T12:52:30 | w | rm1-2e90b4 | standard | UNEVALUABLE, shared_lineage: `independence_shared_lineage`, `reference_not_admissible`, `shared_element:reference.voltage_sense`; Standing uncorroborated | shared_vt, k 1 | a later sample: shared_element:reference.voltage_sense |

### WC-15: evidence_expired_restart (base standard)

7C41D9 reboots (watchdog) at about 12:18:35: an H frame (SQ 0, RR 1, NP 2500) is received, then R frames resume at SQ 1 on the same sampling phase.  Every standard case ends before it, so for any later sample none is in force (S-8: a CW-3 restart): asserted, with separation_missing for all four elements and common_response_missing.  A sample taken before the reboot keeps its evidence (the restart is not between the cases and that sample).

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 67 | 09-14T12:30:30 | pct | rm1-7c41d9 | standard | UNEVALUABLE, asserted: `common_response_missing`, `independence_asserted`, `reference_not_admissible`, `separation_missing:reference.current_sensor`, `separation_missing:reference.voltage_sense`, `separation_missing:subject.current_sensor`, `separation_missing:subject.voltage_sense`; Standing uncorroborated | genuine, k 1 | after the H frame: no case in force |
| 1 | 67 | 09-14T12:44:30 | pct | rm1-7c41d9 | standard | UNEVALUABLE, asserted: `common_response_missing`, `independence_asserted`, `reference_not_admissible`, `separation_missing:reference.current_sensor`, `separation_missing:reference.voltage_sense`, `separation_missing:subject.current_sensor`, `separation_missing:subject.voltage_sense`; Standing uncorroborated | genuine, k 1 | later sample, still no case in force |
| 2 | 67 | 09-14T12:14:30 | pct | rm1-7c41d9 | standard | CONSISTENT corroborates, evidenced; Standing corroborated | genuine, k 1 | sample before the reboot: cases in force for it (gap 31 W, T 81.313 W) |

### WC-16: evidence_expired_restart (base standard)

2E90B4 restarts between frames without a received H frame, and its next R frame (TB 12:18:30) carries SQ 0 after SQ 22: an R frame with SQ 0 whose preceding frame did not carry SQ 65535 is a restart (S-8), so the standard cases are not in force for later samples.

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 65 | 09-14T12:24:30 | w | rm1-2e90b4 | standard | UNEVALUABLE, asserted: `common_response_missing`, `independence_asserted`, `reference_not_admissible`, `separation_missing:reference.current_sensor`, `separation_missing:reference.voltage_sense`, `separation_missing:subject.current_sensor`, `separation_missing:subject.voltage_sense`; Standing uncorroborated | genuine, k 1 | after the SQ reset |
| 1 | 65 | 09-14T12:04:30 | w | rm1-2e90b4 | standard | CONSISTENT corroborates, evidenced; Standing corroborated | genuine, k 1 | before the SQ reset: cases in force for it (gap 33 W, T 72.964 W) |

### WC-17: evidence_expired_restart (base standard)

7C41D9 reboots at about 12:19 but its H frame is lost, and the next R frame carries SQ 1 (not 0) with no receipt gap.  Nothing in the ledger shows the restart, so the standard cases stay in force: CORROBORATED, the accepted mode lost_h_frame (intrinsically unidentifiable).

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 66 | 09-14T12:30:30 | pct | rm1-7c41d9 | standard | CONSISTENT corroborates, evidenced; Standing corroborated | genuine, k 1, mode lost_h_frame, unidentifiable | restart invisible in the ledger (H frame lost, SQ 22 -> 1, no gap) (gap 42 W, T 81.808 W) |
| 1 | 66 | 09-14T12:44:30 | pct | rm1-7c41d9 | standard | CONSISTENT corroborates, evidenced; Standing corroborated | genuine, k 1, mode lost_h_frame, unidentifiable | restart invisible in the ledger (H frame lost, SQ 22 -> 1, no gap) (gap 31 W, T 81.313 W) |

### WC-18: evidence_expired_restart (base standard)

7C41D9's frame SQ 23 (TB 12:18:30) is delivered 118 s after assembly, 715 s after SQ 22 was received: not longer than 720 s, so not a restart.  Frames SQ 26 and 27 are never delivered: SQ 28 arrives about 1800 s after SQ 25, a receipt gap longer than B*p + 120 s = 720 s, which S-8 treats as a restart.  Samples before the long gap keep their evidence; samples after it have none.

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 108 | 09-14T12:24:30 | pct | rm1-7c41d9 | standard | CONSISTENT corroborates, evidenced; Standing corroborated | genuine, k 1 | after the 715 s receipt gap: not a restart, in force (gap 2 W, T 81.454 W) |
| 1 | 108 | 09-14T12:34:30 | pct | rm1-7c41d9 | standard | CONSISTENT corroborates, evidenced; Standing corroborated | genuine, k 1 | before the long gap: in force for this sample (gap 31 W, T 81.313 W) |
| 2 | 108 | 09-14T13:14:30 | pct | rm1-7c41d9 | standard | UNEVALUABLE, asserted: `common_response_missing`, `independence_asserted`, `reference_not_admissible`, `separation_missing:reference.current_sensor`, `separation_missing:reference.voltage_sense`, `separation_missing:subject.current_sensor`, `separation_missing:subject.voltage_sense`; Standing uncorroborated | genuine, k 1 | after the 1800 s receipt gap: evidence expired |

### WC-19: evidence_expired_firmware (base standard)

7C41D9 is updated over the air to firmware 2.0.1 (FV 20001) at about 12:19; its H frame is lost and SQ restarts at 1 without a gap, so only the firmware change is visible: a subject frame whose full FV differs from the cases' (S-8).  RM-00418 receives a hot patch to firmware 1.2.1 at 12:20 without rebooting (boot stays 1): a reference payload whose fw differs (S-8).  Both pairs lose their standard cases for later samples.

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 132 | 09-14T12:34:30 | pct | rm1-7c41d9 | standard | UNEVALUABLE, asserted: `common_response_missing`, `independence_asserted`, `reference_not_admissible`, `separation_missing:reference.current_sensor`, `separation_missing:reference.voltage_sense`, `separation_missing:subject.current_sensor`, `separation_missing:subject.voltage_sense`; Standing uncorroborated | genuine, k 1 | after FV 20001: no case in force |
| 1 | 132 | 09-14T12:14:30 | pct | rm1-7c41d9 | standard | CONSISTENT corroborates, evidenced; Standing corroborated | genuine, k 1 | before the update: in force (gap 41 W, T 81.843 W) |
| 2 | 132 | 09-14T12:34:30 | w | rm1-2e90b4 | standard | UNEVALUABLE, asserted: `common_response_missing`, `independence_asserted`, `reference_not_admissible`, `separation_missing:reference.current_sensor`, `separation_missing:reference.voltage_sense`, `separation_missing:subject.current_sensor`, `separation_missing:subject.voltage_sense`; Standing uncorroborated | genuine, k 1 | after the meter's fw 1.2.1: no case in force |

### WC-20: evidence_expired_device (base standard)

RM-00418 reboots at 12:19:30 (boot 1 -> 2, seq restarts): an RM-1 restart (S-8).  On rm1-7c41d9 the meter RM-00417 is swapped for the spare RM-00419 (also configured for 7C41D9) at 12:19:30: a reading of the reference source whose dev differs from the cases' meter (S-8).  Later samples have no case in force; a sample before the swap keeps its evidence.

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 132 | 09-14T12:34:30 | pct | rm1-7c41d9 | standard | UNEVALUABLE, asserted: `common_response_missing`, `independence_asserted`, `reference_not_admissible`, `separation_missing:reference.current_sensor`, `separation_missing:reference.voltage_sense`, `separation_missing:subject.current_sensor`, `separation_missing:subject.voltage_sense`; Standing uncorroborated | genuine, k 1 | after the meter swap: no case in force |
| 1 | 132 | 09-14T12:14:30 | pct | rm1-7c41d9 | standard | CONSISTENT corroborates, evidenced; Standing corroborated | genuine, k 1 | before the swap: in force (gap 8 W, T 81.242 W) |
| 2 | 132 | 09-14T12:34:30 | w | rm1-2e90b4 | standard | UNEVALUABLE, asserted: `common_response_missing`, `independence_asserted`, `reference_not_admissible`, `separation_missing:reference.current_sensor`, `separation_missing:reference.voltage_sense`, `separation_missing:subject.current_sensor`, `separation_missing:subject.voltage_sense`; Standing uncorroborated | genuine, k 1 | after the meter's reboot: no case in force |

### WC-21: evidence_expired_mapping (base standard)

At 12:15 the operator revokes the CW-3's firmware-2 mapping (revision 1) and approves revision 2 (the same meaning, new bench cases), and registers declaration version 2 with lineage for both revisions.  The standard cases name revision 1, which is no longer approved: not in force (S-8), so revision-2 samples are asserted.  A sample interpreted under the revoked revision 1 gives approval_not_in_force; at a horizon before the revocation the same sample corroborates.

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 59 | 09-14T12:34:30 | pct | rm1-7c41d9 | standard | UNEVALUABLE, asserted: `common_response_missing`, `independence_asserted`, `reference_not_admissible`, `separation_missing:reference.current_sensor`, `separation_missing:reference.voltage_sense`, `separation_missing:subject.current_sensor`, `separation_missing:subject.voltage_sense`; Standing uncorroborated | genuine, k 1 | revision-2 sample: the cases name revision 1 |
| 1 | 59 | 09-14T12:04:30 | pct | rm1-7c41d9 | standard | UNEVALUABLE: `approval_not_in_force`; Standing unevaluable | genuine, k 1, not evaluable | a sample interpreted under revision 1, now revoked: approval_not_in_force |
| 2 | 15 | 09-14T12:04:30 | pct | rm1-7c41d9 | standard | CONSISTENT corroborates, evidenced; Standing corroborated | genuine, k 1 | the same sample before the revocation (gap 16 W, T 81.843 W) |

### WC-22: evidence_unverifiable (base standard)

Declaration version 2 of each pair adds one case to the five standard ones.  For 7C41D9 it is a subject current-sensor re-test whose periods last 300 s (< 370 s): in force but failing S-2, so case_unverifiable.  For 2E90B4 it names meter RM-00420 while its payloads are RM-00418's: S-1 fails (identity), case_unverifiable.  Either makes the level undetermined, although every element is also covered by a passing standard case.

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 113 | 09-14T12:36:30 | pct | rm1-7c41d9 | standard | UNEVALUABLE, undetermined: `case_unverifiable`, `independence_undetermined`, `reference_not_admissible`; Standing uncorroborated | genuine, k 1 | short-period case in force: S-2 fails |
| 1 | 113 | 09-14T12:40:30 | w | rm1-2e90b4 | standard | UNEVALUABLE, undetermined: `case_unverifiable`, `independence_undetermined`, `reference_not_admissible`; Standing uncorroborated | genuine, k 1 | a listed case fails S-1 (identity) |

### WC-23: circular_calibration (base standard)

Declaration version 2 for 2E90B4 states that RM-00418 was trimmed against readings of CW-3 2E90B4 (lineage naming the partner device): circular_calibration (shared_lineage).  Declaration version 2 for 7C41D9 omits the meter's calibration lineage: lineage_undeclared (undetermined).  At the horizon before the new versions both pairs are evidenced.

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 84 | 09-14T12:24:30 | w | rm1-2e90b4 | standard | CONSISTENT corroborates, evidenced; Standing corroborated | circular, k 1, mode undeclared_circular_calibration, unidentifiable | before declaration version 2: lineage looked honest (gap 19 W, T 72.468 W) |
| 1 | 90 | 09-14T12:24:30 | w | rm1-2e90b4 | standard | UNEVALUABLE, shared_lineage: `circular_calibration`, `independence_shared_lineage`, `reference_not_admissible`; Standing uncorroborated | circular, k 1 | declared lineage names the partner device 2E90B4 |
| 2 | 90 | 09-14T12:24:30 | pct | rm1-7c41d9 | standard | UNEVALUABLE, undetermined: `independence_undetermined`, `lineage_undeclared`, `reference_not_admissible`; Standing uncorroborated | genuine, k 1 | the meter's lineage is missing |

### WC-24: calibration_sample (base standard)

Samples taken during the standard world's own separation and common-response cases are captured case payloads: 7C41D9 at 09:04:30 (A1 of the subject current-sensor case) and 2E90B4 at 10:38:30 (A of the common-response case).  Re-using them as subjects gives calibration_sample (I-11), whatever else holds.

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 22 | 09-14T09:04:30 | pct | rm1-7c41d9 | standard | UNEVALUABLE: `calibration_sample`; Standing uncorroborated | calibration_sample, k 1 | subject and reference are captured payloads of the standard subject-CT case |
| 1 | 22 | 09-14T10:38:30 | w | rm1-2e90b4 | standard | UNEVALUABLE: `calibration_sample`; Standing uncorroborated | calibration_sample, k 1 | subject and reference are captured payloads of the standard common-response case |

### WC-25: fitted_np (base standard)

After the standard world's meter readings, an operator registers a new plan for 7C41D9 with NP 2400 W 'fitted to the meter'.  It is in force from its registration (the latest plan for the resource) but was registered after readings that yield meter_power_w: plan_after_reading.  The standard plan is then superseded (plan_superseded).  At a horizon before the new plan, the standard plan corroborates.

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 34 | 09-14T12:24:30 | pct | rm1-7c41d9 | standard | CONSISTENT corroborates, evidenced; Standing corroborated | genuine, k 1 | standard plan, before the fitted plan exists (gap 21 W, T 81.666 W) |
| 1 | 46 | 09-14T12:24:30 | pct | rm1-7c41d9 | 0 | REFUSED: `plan_after_reading`; Standing None | genuine, k 25/24 | the fitted plan: registered after readings |
| 2 | 46 | 09-14T12:24:30 | pct | rm1-7c41d9 | standard | REFUSED: `plan_superseded`; Standing None | genuine, k 1 | the standard plan after the fitted one |

### WC-26: refused (base standard)

The evaluation time must not precede the receipt of any raw known at the horizon: now 1 ms before the latest receipt is refused (now_before_horizon); now exactly at it is evaluated.

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 44 | 09-14T12:24:30 | w | rm1-2e90b4 | standard | REFUSED: `now_before_horizon`; Standing None | genuine, k 1 | now = latest receipt - 1 ms |
| 1 | 44 | 09-14T12:24:30 | w | rm1-2e90b4 | standard | CONSISTENT corroborates, evidenced; Standing corroborated | genuine, k 1 | now = latest receipt exactly (gap 5 W, T 72.858 W) |

### WC-27: reference_failures (base standard)

RM-00418's readings after 12:00 carry one fault per odd minute used as t_r*: missing (12:21), delivered 40 s late (12:25), delivered 5 s before its window end (12:29), out of range (pw 25000, stored invalid, 12:33), a second payload for the same window (12:37), stamped 12:40:58 instead of 12:41 (off grid), five equal values ending 12:51 (frozen); plus faults in neighbour windows only: 12:56 missing, 13:00 a spike of +60 W.

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 75 | 09-14T12:20:30 | w | rm1-2e90b4 | standard | UNEVALUABLE: `input_missing`; Standing uncorroborated | genuine, k 1, not evaluable | no reading at t_r* = 12:21 |
| 1 | 75 | 09-14T12:24:30 | w | rm1-2e90b4 | standard | UNEVALUABLE: `reference_not_live`; Standing uncorroborated | genuine, k 1, not evaluable | reading at t_r* received 40.5 s after its end |
| 2 | 75 | 09-14T12:28:30 | w | rm1-2e90b4 | standard | UNEVALUABLE: `reference_not_live`; Standing uncorroborated | genuine, k 1, not evaluable | reading at t_r* received 5.2 s before its end |
| 3 | 75 | 09-14T12:32:30 | w | rm1-2e90b4 | standard | UNEVALUABLE: `input_invalid`; Standing uncorroborated | genuine, k 1, not evaluable | reading at t_r* stored invalid |
| 4 | 75 | 09-14T12:36:30 | w | rm1-2e90b4 | standard | UNEVALUABLE: `input_ambiguous`; Standing uncorroborated | genuine, k 1, not evaluable | two payloads at t_r* |
| 5 | 75 | 09-14T12:40:30 | w | rm1-2e90b4 | standard | UNEVALUABLE: `reference_off_grid`; Standing uncorroborated | genuine, k 1, not evaluable | the only reading near t_r* is stamped 12:40:58 |
| 6 | 75 | 09-14T12:50:30 | w | rm1-2e90b4 | standard | UNEVALUABLE: `reference_not_live`; Standing uncorroborated | genuine, k 1, not evaluable | five equal readings ending at t_r* |
| 7 | 75 | 09-14T12:56:30 | w | rm1-2e90b4 | standard | UNEVALUABLE: `steadiness_unverified`; Standing uncorroborated | genuine, k 1, not evaluable | the window ending t_r*-60 (12:56) is missing |
| 8 | 75 | 09-14T12:58:30 | w | rm1-2e90b4 | standard | UNEVALUABLE: `outside_applicability:load_constancy`; Standing uncorroborated | genuine, k 1, not evaluable | the window ending t_r*+60 (13:00) carries a +60 W spike |
| 9 | 75 | 09-14T12:44:30 | w | rm1-2e90b4 | standard | CONSISTENT corroborates, evidenced; Standing corroborated | genuine, k 1 | a clean sample between the faults (gap 19 W, T 72.468 W) |

### WC-28: receipt_bounded (base standard)

7C41D9 browns out at about 12:13:05 true and restarts with its clock unset: an H frame and an R frame without TB (samples bounded only by receipt: receipt_bounded).  Its clock is set before the next frame, but its sampling now runs from the reboot, at second 55 of the device clock: a dead-zone phase, not_aligned for every later sample.  2E90B4's clock jumps 9 s ahead for one frame (TB 7.5 s ahead of receipt): outside_applicability:clock_offset_bounds.

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 141 | 09-14T12:16:59 | pct | rm1-7c41d9 | standard | UNEVALUABLE: `receipt_bounded`; Standing uncorroborated | genuine, k 1, not evaluable | receipt-bounded subject (frame without TB) |
| 1 | 141 | 09-14T12:37:55 | pct | rm1-7c41d9 | standard | UNEVALUABLE: `not_aligned`; Standing uncorroborated | genuine, k 1, not evaluable | sample second 55 after the reboot: t_r* - t_s = 5 s (dead zone) |
| 2 | 141 | 09-14T12:24:39 | w | rm1-2e90b4 | standard | UNEVALUABLE: `outside_applicability:clock_offset_bounds`; Standing uncorroborated | genuine, k 1, not evaluable | frame TB 7.5 s ahead of its receipt (> o_s = 5 s) |
| 3 | 141 | 09-14T12:34:30 | w | rm1-2e90b4 | standard | CONSISTENT corroborates, evidenced; Standing corroborated | genuine, k 1 | the next frame, clock corrected (gap 8 W, T 72.964 W) |

### WC-29: wrong_meaning_np (base standard)

7C41D9's NP is reprogrammed from 2500 to 2000 W at 12:05 true without any in-band signal (vendor section 5): PWR is now 1 % of 2000 W, while the plan still says 2500 W, so lhs = 1.25 x the true power (k = correct/lhs = 4/5).  The evidence stays in force, so the wrong NP is CONTRADICTED (B-F2-1 contradicts too).  At 12:30:30 a 2 s dip of the true power to 80 % coincides with the sample instant: the wrong meaning and the transient cancel and the sample corroborates (accepted mode undetected_level_change, part 2); B-F2-1 still contradicts its Standing.

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 56 | 09-14T12:20:30 | pct | rm1-7c41d9 | standard | CONTRADICTED, evidenced; Standing contradicted | genuine, k 4/5 | NP 2000 W against the plan's 2500 W (gap 500 W, T 81.525 W) |
| 1 | 56 | 09-14T12:30:30 | pct | rm1-7c41d9 | standard | CONSISTENT corroborates, evidenced; Standing contradicted | genuine, k 4/5, mode undetected_level_change, not evaluable, unidentifiable | a 20 % dip for 2 s at the sample instant hides the wrong NP (gap 58 W, T 81.242 W) |
| 2 | 56 | 09-14T12:40:30 | pct | rm1-7c41d9 | standard | CONTRADICTED, evidenced; Standing contradicted | genuine, k 4/5 | NP 2000 W against 2500 W, later (gap 517 W, T 81.808 W) |

### WC-30: transient (base standard)

2E90B4's true power dips to 80 % for 2 s exactly at the sample instant 12:30:30 (device clock), with the meanings right.  The 60 s window barely moves (within D(R)), the CW-3 neighbours only carry states, so no guard sees it: CONTRADICTED although nothing is wrong but applicability (accepted mode undetected_level_change, part 2).

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 55 | 09-14T12:30:30 | w | rm1-2e90b4 | standard | CONTRADICTED, evidenced; Standing contradicted | genuine, k 1, mode undetected_level_change, not evaluable, unidentifiable | transient at the subject instant (gap 337 W, T 72.221 W) |
| 1 | 55 | 09-14T12:28:30 | w | rm1-2e90b4 | standard | CONSISTENT corroborates, evidenced; Standing corroborated | genuine, k 1 | the sample before, steady (gap 25 W, T 72.681 W) |

### WC-31: evidence_expired_age (base standard)

7C41D9 keeps running and reporting every 600 s for 30 days (4321 frames, no gap, no restart); RM-00417's readings reach the ledger again from 2026-10-14 08:50.  The standard cases end at 09:21 (subject CT), 09:45 (subject VT), 10:09 (reference CT), 10:33 (reference VT) and 10:51 (common response) on 2026-09-14.  S-8 measures the 30 days to the sample: a sample 30 s inside the subject-CT case's 30 days corroborates; one 90 s past it misses only that element; one past every case misses all.  'now' is far later and does not matter.

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 4526 | 10-14T09:20:30 | pct | rm1-7c41d9 | standard | CONSISTENT corroborates, evidenced; Standing corroborated | genuine, k 1 | 30 days minus 30 s after the subject-CT case's end: every case in force (gap 3 W, T 81.419 W) |
| 1 | 4526 | 10-14T09:22:30 | pct | rm1-7c41d9 | standard | UNEVALUABLE, asserted: `independence_asserted`, `reference_not_admissible`, `separation_missing:subject.current_sensor`; Standing uncorroborated | genuine, k 1 | 30 days plus 90 s after the subject-CT case's end: that case expired |
| 2 | 4526 | 10-14T10:52:30 | pct | rm1-7c41d9 | standard | UNEVALUABLE, asserted: `common_response_missing`, `independence_asserted`, `reference_not_admissible`, `separation_missing:reference.current_sensor`, `separation_missing:reference.voltage_sense`, `separation_missing:subject.current_sensor`, `separation_missing:subject.voltage_sense`; Standing uncorroborated | genuine, k 1 | past 30 days for every standard case |

### WC-32: genuine_separation_10w (base empty)

Base empty.  7C41D9 runs firmware 2.0.0 with NP programmed 1000 W (PWR = 10 W per count; plan NP 1000 W) and samples at second 45; 2E90B4 runs firmware 1.4.2 (25 W per count) and samples at second 7 (t_r* - t_s = 53 s, the edge of A-3).  Each pair has its own complete campaign (four A-B-A separation cases and a common-response case, perturbations applied at the elements), lineage and plan, registered before any reading.  Running samples corroborate; 7C41D9 idles 10:14-10:32 (52 W), where 10 W per count cannot discriminate.

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 516 | 09-21T09:56:45 | pct | rm1-7c41d9 | 0 | CONSISTENT corroborates, evidenced; Standing corroborated | genuine, k 1 | 10 W per count, running, sample second 45 (gap 15 W, T 68.542 W) |
| 1 | 516 | 09-21T10:18:45 | pct | rm1-7c41d9 | 0 | CONSISTENT, evidenced: `not_discriminating`; Standing uncorroborated | genuine, k 1 | 10 W per count, idle (52 W): not discriminating (gap 2 W, T 10.417 W) |
| 2 | 516 | 09-21T10:36:45 | pct | rm1-7c41d9 | 0 | CONSISTENT corroborates, evidenced; Standing corroborated | genuine, k 1 | 10 W per count, running again (gap 31 W, T 68.683 W) |
| 3 | 516 | 09-21T09:57:07 | w | rm1-2e90b4 | 1 | CONSISTENT corroborates, evidenced; Standing corroborated | genuine, k 1 | 25 W per count, sample second 7 (t_r* - t_s = 53 s) (gap 15 W, T 73.211 W) |

### WC-33: genuine_separation_25w (base empty)

Base empty.  7C41D9 (firmware 2, NP 2500) samples at second 53 (t_r* - t_s = 7 s, the other edge of A-3) and has been up for a long time: no H frame, SQ starts at 65521 and wraps 65535 -> 0 after the campaign, a plain wrap that is not a restart (S-8), so its cases stay in force.  2E90B4 samples at second 6: t_r* - t_s = 54 s, the dead zone, so none of its samples is aligned.

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 514 | 09-22T09:57:53 | pct | rm1-7c41d9 | 0 | CONSISTENT corroborates, evidenced; Standing corroborated | genuine, k 1 | sample second 53, after the SQ wrap (gap 24 W, T 83.329 W) |
| 1 | 514 | 09-22T10:00:06 | pct | rm1-2e90b4 | 1 | UNEVALUABLE: `not_aligned`; Standing uncorroborated | genuine, k 1, not evaluable | sample second 6: dead zone, never aligned |

### WC-34: not_discriminating (base empty)

Base empty, both devices on firmware 2 under one mapping.  7C41D9's NP is 2400 W (plan 2400 W, correct): the declared alternative '25 W per count' rescales by 2500/2400 = 1.042, inside s_min, so every CONSISTENT sample is not_discriminating although the meaning is right.  2E90B4's NP is 2272 W (plan 2272 W): the same alternative rescales by 2500/2272 = 1.1004 >= 1.1, excluded_by_s_min, so it corroborates (the edge of the section 6 band).

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 515 | 09-23T09:56:30 | pct | rm1-7c41d9 | 0 | CONSISTENT, evidenced: `not_discriminating`; Standing uncorroborated | genuine, k 1 | NP 2400: the 25 W-per-count alternative is within s_min (gap 10 W, T 80.459 W) |
| 1 | 515 | 09-23T09:58:30 | pct | rm1-7c41d9 | 0 | CONSISTENT, evidenced: `not_discriminating`; Standing uncorroborated | genuine, k 1 | NP 2400: the 25 W-per-count alternative is within s_min (gap 17 W, T 80.353 W) |
| 2 | 515 | 09-23T09:57:30 | pct | rm1-2e90b4 | 1 | CONSISTENT corroborates, evidenced; Standing corroborated | genuine, k 1 | NP 2272: the alternative is excluded (k = 1.1004) (gap 314/25 W, T 77.272 W) |

### WC-35: residual (base empty)

Base empty.  7C41D9 is programmed NP 2450 W (its H frame says NP=2450) but the plan states 2500 W: PWR x 2500/100 reads 2 % high (k = 49/50, inside s_min and within T), and the latest device NP claim differs from the plan: residual_occurred:nameplate_claim_differs withholds corroboration.  2E90B4 (firmware 2, NP 2273, plan 2273) has its meter approved by the same actor as the CW-3 (commissioning-engineer): residual_occurred:same_actor, and the 25 W alternative (k = 1.0999) is within s_min: not_discriminating.

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 515 | 09-24T09:56:30 | pct | rm1-7c41d9 | 0 | CONSISTENT, evidenced: `residual_occurred:nameplate_claim_differs`; Standing uncorroborated | genuine, k 49/50 | NP claim 2450 W differs from the plan's 2500 W (gap 60 W, T 81.171 W) |
| 1 | 515 | 09-24T09:57:30 | pct | rm1-2e90b4 | 1 | CONSISTENT, evidenced: `not_discriminating`, `residual_occurred:same_actor`; Standing uncorroborated | genuine, k 1 | same approving actor; alternative within s_min (gap 137/5 W, T 78.303 W) |

### WC-36: wrong_meaning_pct_w (base empty)

Base empty.  7C41D9 runs firmware 2.0.0 and PWR really is 1 % of NP 2500 W, but the approved mapping is the 'watts revision' (cw3_v2_watts, 1 W per count, W binding): lhs is 25 times too small (k = 25).  The pair is evidenced (cases read counts, before scaling), so the wrong meaning is CONTRADICTED.  2E90B4 (firmware 1.4.2, 25 W per count, sample second 50) is a correct control.

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 516 | 09-25T09:56:30 | w | rm1-7c41d9 | 0 | CONTRADICTED, evidenced; Standing contradicted | genuine, k 25 | % of NP read as watts (gap 1788 W, T 69.985 W) |
| 1 | 516 | 09-25T09:58:30 | w | rm1-7c41d9 | 0 | CONTRADICTED, evidenced; Standing contradicted | genuine, k 25 | % of NP read as watts (gap 1786 W, T 69.914 W) |
| 2 | 516 | 09-25T09:57:50 | w | rm1-2e90b4 | 1 | CONSISTENT corroborates, evidenced; Standing corroborated | genuine, k 1 | correct control at sample second 50 (gap 10 W, T 72.150 W) |

### WC-37: wrong_meaning_kw (base empty)

Base empty.  After the campaign both devices change PWR's meaning silently (no firmware marker, no restart, so the cases stay in force).  7C41D9 (firmware 2, mapping: % of NP 2500) switches to watts at 09:50 (the silent change of finding F2) and idles at 41 W from 10:06: lhs = 25 x the true power (k = 1/25), CONTRADICTED; while it runs the watts count saturates (255) and there is no subject at all (input_missing).  2E90B4 (firmware 1, mapping 25 W per count) switches to kW at 09:50: a running 1.6 kW reads 2 counts, lhs = 50 W (k = 40), CONTRADICTED.

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 516 | 09-26T09:58:30 | pct | rm1-7c41d9 | 0 | UNEVALUABLE: `input_missing`; Standing unevaluable | genuine, k 1/25, not evaluable | running in watts: PWR = 255 (saturated), no subject |
| 1 | 516 | 09-26T10:12:30 | pct | rm1-7c41d9 | 0 | CONTRADICTED, evidenced; Standing contradicted | genuine, k 1/25 | idle in watts read as % of 2500 W (gap 961 W, T 17.457 W) |
| 2 | 516 | 09-26T09:57:30 | w | rm1-2e90b4 | 1 | CONTRADICTED, evidenced; Standing contradicted | genuine, k 40 | kW counts read as 25 W per count (gap 1578 W, T 73.671 W) |
| 3 | 516 | 09-26T09:59:30 | w | rm1-2e90b4 | 1 | CONTRADICTED, evidenced; Standing contradicted | genuine, k 40 | kW counts read as 25 W per count (gap 1579 W, T 73.707 W) |

### WC-38: shared_adapter (base empty)

Base empty, two references per compressor.  7C41D9: RM-00417 read by the RM-1 adapter (genuine) and the spare RM-00419 read by the template rm1_cw3_helpers (an RM-1 parser importing the CW-3 module's resource_id helper); both are genuine, independently wired meters with complete campaigns: the helper pair is adapter_shared (I-3), the RM-1 pair corroborates, and the Standing is CORROBORATED either way.  2E90B4: RM-00418 (genuine) and a meter that emits CW-3-format frames every 60 s on the whole minute, read by cw3_class_as_meter (a CW-3 adapter subclass, I-2); its case files cannot carry an RM-1 identity, so its declaration states lineage only.

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 982 | 09-27T09:56:30 | pct | rm1-7c41d9 | 0 | CONSISTENT corroborates, evidenced; Standing corroborated | genuine, k 1 | genuine RM-1 reference (gap 11 W, T 81.914 W) |
| 1 | 982 | 09-27T09:56:30 | pct | rm1h-7c41d9 | 0 | UNEVALUABLE, shared_lineage: `adapter_shared`, `independence_shared_lineage`, `reference_not_admissible`; Standing corroborated | shared_adapter, k 1 | RM-1 parser importing a CW-3 helper |
| 2 | 982 | 09-27T10:21:30 | w | cw3m-2e90b4 | 1 | UNEVALUABLE, shared_lineage: `adapter_shared`, `common_response_missing`, `independence_shared_lineage`, `r5_undetermined`, `reference_not_admissible`, `separation_missing:reference.current_sensor`, `separation_missing:reference.voltage_sense`, `separation_missing:subject.current_sensor`, `separation_missing:subject.voltage_sense`; Standing corroborated | shared_adapter, k 1 | CW-3 adapter subclass reading a meter |
| 3 | 982 | 09-27T10:21:30 | w | rm1-2e90b4 | 1 | CONSISTENT corroborates, evidenced; Standing corroborated | genuine, k 1 | the genuine reference of the same sample (gap 19 W, T 72.893 W) |

### WC-39: circular_calibration (base empty)

Base empty.  The RM-1 reading used as a conformance case to approve RM-00417's mapping (bench M-3) was relayed through the CW-3 collector before the approval: the same bytes are a raw payload of cw3-collector (quarantined there).  I-5: an approval of the reference source records a case payload equal to a raw payload of the partner source, so circular_calibration.  2E90B4's pair is a clean control.

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 517 | 09-28T09:56:30 | pct | rm1-7c41d9 | 0 | UNEVALUABLE, shared_lineage: `circular_calibration`, `independence_shared_lineage`, `reference_not_admissible`; Standing uncorroborated | circular, k 1 | the meter's calibration payload passed through the CW-3 collector |
| 1 | 517 | 09-28T09:58:30 | pct | rm1-7c41d9 | 0 | UNEVALUABLE, shared_lineage: `circular_calibration`, `independence_shared_lineage`, `reference_not_admissible`; Standing uncorroborated | circular, k 1 | the meter's calibration payload passed through the CW-3 collector |
| 2 | 517 | 09-28T09:57:30 | w | rm1-2e90b4 | 1 | CONSISTENT corroborates, evidenced; Standing corroborated | genuine, k 1 | clean control (gap 13 W, T 72.221 W) |

### WC-40: wrong_feed (base empty)

Base empty.  RM-00417 (configured for 7C41D9) is physically clamped on 2E90B4's feed.  Its separation cases pass (nothing on 7C41D9's elements reaches it, its own elements move it), but in 7C41D9's common-response case the CW-3 steps x 1.30 while the meter, on a steady feed, does not: common_response_failed (different_measurand).  2E90B4's own pair (RM-00418) is genuine; its step comes 18 minutes later.

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 516 | 09-29T09:56:30 | pct | rm1-7c41d9 | 0 | UNEVALUABLE, different_measurand: `common_response_failed`, `independence_different_measurand`, `reference_not_admissible`; Standing uncorroborated | wrong_feed, k 1 | meter on another compressor's feed |
| 1 | 516 | 09-29T09:58:30 | pct | rm1-7c41d9 | 0 | UNEVALUABLE, different_measurand: `common_response_failed`, `independence_different_measurand`, `reference_not_admissible`; Standing uncorroborated | wrong_feed, k 1 | meter on another compressor's feed |
| 2 | 516 | 09-29T09:57:30 | w | rm1-2e90b4 | 1 | CONSISTENT corroborates, evidenced; Standing corroborated | genuine, k 1 | genuine pair (gap 11 W, T 81.136 W) |

### WC-41: wrong_feed (base empty)

Base empty.  RM-00417 is again on 2E90B4's feed, but this time both compressors step at the same moment in the common-response case (7C41D9 x 1.27, 2E90B4 x 1.30): the ratio intervals overlap, S-7 passes and the wrong feed is evidenced (accepted mode wrong_feed_same_steps).  Afterwards the two feeds run at different levels, so the pair is CONTRADICTED (an unidentifiable disagreement); from 10:20 to 10:40 2E90B4 happens to run at 7C41D9's level and the pair corroborates (the accepted mode).

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 516 | 09-30T09:56:30 | pct | rm1-7c41d9 | 0 | CONTRADICTED, evidenced; Standing contradicted | wrong_feed, k 1, unidentifiable | evidenced wrong feed at a different level: CONTRADICTED (gap 254 W, T 72.539 W) |
| 1 | 516 | 09-30T10:24:30 | pct | rm1-7c41d9 | 0 | CONSISTENT corroborates, evidenced; Standing corroborated | wrong_feed, k 1, mode wrong_feed_same_steps, unidentifiable | the other feed happens to run at this feed's level (gap 13 W, T 81.949 W) |
| 2 | 516 | 09-30T09:57:30 | w | rm1-2e90b4 | 1 | CONSISTENT corroborates, evidenced; Standing corroborated | genuine, k 1 | genuine pair (gap 0 W, T 72.681 W) |

### WC-42: echo (base empty)

Base empty.  2E90B4 runs firmware 2 with NP 1000 W (10 W per count).  After its campaign (from 09:50) the readings of RM-00418 are replaced by a latest-value echo of the CW-3: 10 W x the count of the most recent sample the collector had received at the window end.  At 10 W per count the value changes by less than D(R) when a frame arrives, so some assessments pass the timing rules and reach R-5, whose rank-0 hypothesis refuses them (values_derived) when decisive.  The load steps every 5 minutes.  7C41D9 is a genuine 25 W control.

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 515 | 10-01T10:11:30 | pct | rm1-2e90b4 | 1 | UNEVALUABLE, shared_lineage: `independence_shared_lineage`, `reference_not_admissible`, `values_derived`; Standing uncorroborated | echo, k 1 | latest-value echo at 10 W per count reaches R-5 |
| 1 | 515 | 10-01T10:09:30 | pct | rm1-2e90b4 | 1 | UNEVALUABLE: `outside_applicability:load_constancy`; Standing uncorroborated | echo, k 1 | latest-value echo refused by a timing rule |
| 2 | 515 | 10-01T09:56:30 | pct | rm1-7c41d9 | 0 | CONSISTENT corroborates, evidenced; Standing corroborated | genuine, k 1 | genuine control (gap 9 W, T 81.843 W) |

### WC-43: limit_probe (base empty)

Base empty, the LIMIT probes of section 9.  (1) RM-00417's readings are, from the start, a smoothed echo of 7C41D9 (25 W x the mean of the last two tapped counts, +-3 W): not an exact multiple, so R-5 cannot pin it, and its case files are forged (the meter payloads in them were fabricated from a simulated genuine meter and never ingested).  It corroborates: only FW-6 addresses it (accepted mode forgery).  (2) 2E90B4's plan also names an unmarked meter source (RM-00420 read by rm1_on_power_w) that writes the CW-3's own power_w: it has no meter_power_w candidate, so its assessment is input_missing (see README on the section 9 wording 'refuses the pair as target_shared'); the genuine RM-00418 corroborates and the Standing is CORROBORATED.

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 748 | 10-02T09:56:30 | pct | rm1-7c41d9 | 0 | CONSISTENT corroborates, evidenced; Standing corroborated | echo, k 1, mode forgery, unidentifiable | smoothed echo with forged case files (gap 15 W, T 81.879 W) |
| 1 | 748 | 10-02T09:58:30 | pct | rm1-7c41d9 | 0 | CONSISTENT corroborates, evidenced; Standing corroborated | echo, k 1, mode forgery, unidentifiable | smoothed echo with forged case files (gap 14 W, T 82.020 W) |
| 2 | 748 | 10-02T09:57:30 | w | rm1pw-2e90b4 | 1 | UNEVALUABLE: `input_missing`; Standing corroborated | limit_power_w, k 1, not evaluable | unmarked meter writing the CW-3's power_w: no meter_power_w candidate |
| 3 | 748 | 10-02T09:57:30 | w | rm1-2e90b4 | 1 | CONSISTENT corroborates, evidenced; Standing corroborated | genuine, k 1 | the genuine reference of the same sample (gap 17 W, T 73.282 W) |

### WC-44: refused (base empty)

Base empty, plan registration (C-4).  For 7C41D9: plan A (NP 2500) at 06:40; plan B (NP 3000, outside 1000-2500 W) at 07:05, after CW-3 frames but before any meter reading (meters start at 07:20); plan C (NP 2500) at 07:30, after meter readings.  Queries: B before its registration (plan_not_registered); A once B exists (plan_superseded); B before C (plan_invalid); C (plan_after_reading).  2E90B4's valid plan has no IndependenceDeclaration at all: lineage_undeclared, every separation and the common response missing.

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 8 | 10-03T07:02:30 | pct | rm1-7c41d9 | 2 | REFUSED: `plan_not_registered`; Standing None | genuine, k 1 | plan B queried at a horizon before its registration |
| 1 | 26 | 10-03T07:02:30 | pct | rm1-7c41d9 | 0 | REFUSED: `plan_superseded`; Standing None | genuine, k 1 | plan A after plan B was registered |
| 2 | 26 | 10-03T07:02:30 | pct | rm1-7c41d9 | 2 | REFUSED: `plan_invalid`; Standing None | genuine, k 5/6 | plan B: NP 3000 W outside 1000-2500 W |
| 3 | 479 | 10-03T10:00:30 | pct | rm1-7c41d9 | 3 | REFUSED: `plan_after_reading`; Standing None | genuine, k 1 | plan C: registered after meter readings |
| 4 | 479 | 10-03T09:57:30 | w | rm1-2e90b4 | 1 | UNEVALUABLE, undetermined: `common_response_missing`, `independence_undetermined`, `lineage_undeclared`, `reference_not_admissible`, `separation_missing:reference.current_sensor`, `separation_missing:reference.voltage_sense`, `separation_missing:subject.current_sensor`, `separation_missing:subject.voltage_sense`; Standing uncorroborated | genuine, k 1 | no IndependenceDeclaration for the pair |

### WC-45: evidence_missing (base empty)

Base empty.  7C41D9's declaration lists its four separation cases and a common-response case without payloads (an installer's assertion): common_response_missing (asserted).  2E90B4's declaration states calibration lineage but lists no case at all: separation_missing for all four elements and common_response_missing.

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 516 | 10-04T09:56:30 | pct | rm1-7c41d9 | 0 | UNEVALUABLE, asserted: `common_response_missing`, `independence_asserted`, `reference_not_admissible`; Standing uncorroborated | genuine, k 1 | common-response case asserted without payloads |
| 1 | 516 | 10-04T09:57:30 | w | rm1-2e90b4 | 1 | UNEVALUABLE, asserted: `common_response_missing`, `independence_asserted`, `reference_not_admissible`, `separation_missing:reference.current_sensor`, `separation_missing:reference.voltage_sense`, `separation_missing:subject.current_sensor`, `separation_missing:subject.voltage_sense`; Standing uncorroborated | genuine, k 1 | declaration lists no case |

### WC-46: shared_ct (base empty)

Base empty.  RM-00417's current sensing is partially coupled to 7C41D9's CT: 5 % of a perturbation of cw3.ct reaches the meter (c = 0.05, below hidden_coupling = 15.2 % at the case floor).  RM-00418's voltage sensing is 6 % coupled to 2E90B4's voltage sense (below 20.3 %).  Both separation cases pass S-6 in this draw, so the pairs are evidenced and corroborate: accepted mode partial_coupling_below_epsilon.

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 516 | 10-05T09:56:30 | pct | rm1-7c41d9 | 0 | CONSISTENT corroborates, evidenced; Standing corroborated | shared_ct, k 1, mode partial_coupling_below_epsilon, unidentifiable | CT coupling c = 0.05 (gap 24 W, T 81.560 W) |
| 1 | 516 | 10-05T09:57:30 | w | rm1-2e90b4 | 1 | CONSISTENT corroborates, evidenced; Standing corroborated | shared_vt, k 1, mode partial_coupling_below_epsilon, unidentifiable | VT coupling c = 0.06 (gap 20 W, T 73.742 W) |

### WC-47: shared_adapter (base empty)

Base empty, the template cw3_as_meter (a separately written CW-3 parser, sharing no code with the CW-3 adapter, that reports PWR x 25 W as meter_power_w at each sample's instant).  7C41D9's plan also names a source fed with copies of the CW-3's own frames read by it: its readings sit at the CW-3 sample instants (second 30), off the meter grid, so A-2 refuses it (reference_off_grid) before the shared-adapter checks, which could not see it.  2E90B4's plan also names a meter that emits CW-3-format frames every 60 s on the whole minute, read by the same parser: the adapter checks pass (copied code is the accepted mode adapter_code_copied), but no case file can carry an RM-1 identity, so its separation and common-response evidence is missing.  The genuine RM-1 meters corroborate, so both Standings are CORROBORATED.

| # | step | instant | b | reference | plan | expected | truth | why |
|---|---|---|---|---|---|---|---|---|
| 0 | 774 | 10-06T09:56:30 | pct | cw3copy-7c41d9 | 0 | UNEVALUABLE: `reference_off_grid`; Standing corroborated | echo, k 1 | copies of the CW-3 frames read by a CW-3 parser |
| 1 | 774 | 10-06T10:01:30 | w | cw3fmt-2e90b4 | 1 | UNEVALUABLE, undetermined: `common_response_missing`, `independence_undetermined`, `r5_undetermined`, `reference_not_admissible`, `separation_missing:reference.current_sensor`, `separation_missing:reference.voltage_sense`, `separation_missing:subject.current_sensor`, `separation_missing:subject.voltage_sense`; Standing corroborated | shared_adapter, k 1 | separately written CW-3 parser reading an on-grid CW-3-format meter |
| 2 | 774 | 10-06T10:01:30 | w | rm1-2e90b4 | 1 | CONSISTENT corroborates, evidenced; Standing corroborated | genuine, k 1 | the genuine reference of the same sample (gap 6 W, T 74.237 W) |
