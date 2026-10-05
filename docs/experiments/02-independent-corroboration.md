# Experiment 02, B-F2-3: independent corroboration

**Status: draft, for owner review. Not merged.** This is the third bounded slice of Experiment 02. It holds only B-F2-3: the
registered experimental specification, the implementation (`src/guppi/corroboration/`), a separately registered synthetic
meter, its tests, a synthetic demonstration, the blind withheld cases, and this report.
- B-F2-4, live integrations and action consumers are not here.
- The central kernel is unchanged: `git diff 21d815b -- src/guppi/kernel` is empty (section 11).

**The question.** Can GUPPI tell genuinely corroborating measurements, under explicitly declared and tested assumptions,
from agreement caused by:
- shared sensors;
- copied outputs;
- circular calibration;
- insufficient measurement precision;
- common-mode failure?

**Everything here is synthetic.** The instruments, their error models, the load and the faults are simulated. A result
under these models says nothing about a physical instrument. **Simulated independence is never proof of physical
independence.**

## The answer in brief

- **Yes, under the declared synthetic models, with one registered failure.** 47 blind withheld cases (150 queries) were
  written blind to the implementation and pinned by sha256 before any run. They were run once, on the frozen
  implementation (f9cac81).
  - Every query got exactly the outcome, corroboration, independence level, codes and Standing the blind author
    pre-registered: 150 of 150.
  - Every in-model genuine query either corroborated (35) or carried the code pre-registered for it (30). None was missed.
- **Headline 2 is falsified as registered.** WC-12, an exact echo of the CW-3 lagged by 10 samples, corroborated in 2
  queries. R-5's registered hypotheses cover lags 1 to 9 only.
  - This limit was recorded (PR-2) before the run, and the blind author predicted exactly this.
  - Every other corroborating non-independent reference belongs to a common mode declared before the run.
  - A version 2 could close it (section 5.4). Version 1 is not changed.
- **Headline 1 holds:** no wrong meaning corroborated outside a declared mode.
- **Integrity holds:**
  - evaluation wrote nothing;
  - every assessment id reproduced on a fresh replay;
  - no inadmissible reference changed a Standing.
- **Two queries need your judgement.** WC-29/1 and WC-30/0 carry a 2 s transient at the sample instant. The runner flagged
  them as "known violations". The declared mode `undetected_level_change` names exactly this, and both were mapped to it
  before the run (section 5.3).
- **Nothing the authorization protects changed:**
  - B-F2-5, B-F2-1/B-F2-2 and Milestone A are unchanged;
  - the central-kernel diff is empty;
  - an independent meter never makes a denied projection eligible.
- **The full suite passes:** 1,201 tests, none skipped. All 104 B-F2-3 mutants are killed.


## 1. The owner's design decisions, and where each is met

| # | Decision (abridged) | Where it is met |
|---|---|---|
| 1 | A separately registered synthetic meter with its own marked `meter_power_w`, in a new test world. It never writes the CW-3's power property | `src/guppi/sources/reference_meter.py` (RM-1); the standard world (spec section 2) |
| 2 | A declared two-sided relation between interpreted compressor power and meter power. It has versioned declarations, units, tolerances, event-time alignment, assumptions and reproducible provenance | `parameters.RELATIONS` (spec section 10), T-1 (section 5), A-1 to A-10 (section 4). Assessment ids are reproducible (`test_the_assessment_reproduces_and_an_earlier_horizon_is_stable`) |
| 3 | Independence assessed from evidence, never from different `source_id` strings. Separate sensing paths tested with synthetic reciprocal perturbations. Evidenced separation kept apart from assertion, and common-mode risks preserved | I-1 to I-10 (spec section 7); A-B-A separation and common-response cases (section 8); six levels, of which only `evidenced` is admissible; 20 accepted common modes listed on every corroborating result (section 9) |
| 4 | Only the subject observation can gain CORROBORATED. An inadmissible reference forces neither corroboration nor contradiction | C-3 in `standing.py`; the expectation layer requires the observation to be the subject (`test_expectation_standing_corroborates_the_subject_only`); `test_an_inadmissible_reference_changes_no_standing` |
| 5 | Agreement corroborates only if the test could tell apart the declared alternatives and the pre-registered minimum rescaling. Otherwise it is consistent but not corroborating | D-0 to D-2 (spec section 6): `s_min` = 10 %, each rescaling at its own quantum; `not_discriminating` |
| 6 | CORROBORATED belongs to one sample, one knowledge horizon and one evaluation context | `standing_at(kernel, resource, subject, now=, upto_seq=, plan=, context=)`. Nothing is stored or generalised to the source, mapping or later samples |
| 7 | B-F2-5 stays strictly monotonic and corroboration-blind | `test_bf23_isolation.py`: the gate never imports B-F2-3; eligibility is identical with and without the meters; a cross assessment handed to the gate can only add a denial |
| 8 | The B-F2-1 v1 declaration and its historical assessments stay reproducible | No change to `guppi.domains` or the expectation engine's outcomes. The expectations suite pins the ids and the original withheld first run |
| 9 | Public evidence interfaces only; no central-kernel change | `test_b_f2_3_reads_the_kernel_through_its_public_interface`; `test_the_kernel_gate_and_domains_are_unchanged_since_main`; section 11 |

## 2. The first gate: the registered experimental specification

`docs/experiments/02-b-f2-3-specification.md`, **version 1**, registered at **af6959a**, before any withheld case was
generated and before any detection code was written. Its machine-readable form is `src/guppi/corroboration/parameters.py`.
`DIGEST` = `269b7c7be11091662336dd268ac1ce3170149a94e068673574b20adc46f85a79`, pinned by `tests/corroboration/test_parameters.py`.

The proposal's 76 W tolerance and 10 % threshold were examples. Each value below is derived from the declared synthetic
models (shown in the specification), or measured by the registered seeded simulation (`tools/bf23_false_positives.py`, seed
20261004, 4000 installations per cell, 35 cells). No real vendor specification is used as evidence.

| What was asked | Registered value (specification section) |
|---|---|
| The synthetic meter's error and resolution | RM-1, class 0.5: current gain ±0.3 %, voltage gain ±0.19 % (product within 0.4906 %); resolution 1 W; 60 s end-anchored windows on whole minutes of its clock; clock offset ≤ 2 s; delivered within 30 s (3.2) |
| The subject's accuracy and rounding | CW-3: total power gain ±2 % (current ±1.5 %, voltage ±0.4 %); PWR rounded to one count, 25 W per count or 1 % of NP (10 W per count at NP 1000 W); clock offset ≤ 5 s; 120 s sampling, 5 samples per frame (3.1) |
| Load constancy and measurement alignment | An instant is within 1 % + 3 W of its 60 s window mean; window means within 0.5 % + 2 W of the level. The sample's window is `t_r*` = the next whole minute, with 7 s containment margin at both ends (sample seconds 54 to 6 never align). Liveness: received at most 32 s after, or 2 s before, the window end. Frozen: 4 equal windows. State guard running or idle; CW-3 neighbours equal; meter neighbours within D(R) (2, 4) |
| The two-sided tolerance | `T(R) = q_s/2 + r_m/2 + (1 + a_s)·λ_abs + b·(R + r_m/2)`, `b = 176/4975`. At 1850 W: **81.52 W** (4.4 %) at 25 W per count, 74.02 W at 10 W per count. Relative terms use the meter reading, so a faulty high subject cannot widen `T` (5) |
| The minimum rescaling | `s_min` = **10 %**: both `k = 1 ± 0.1` must be contradicted, each at its own quantum. Guaranteed discriminating from 1362 W (25 W per count) and 721 W (10 W per count); idle never corroborates at those quanta (6) |
| Perturbation sizes and permitted cross-response | Separation cases A-B-A: current sensor ×1.20, voltage sense ×1.15; periods ≥ 370 s with ≥ 3 windows and ≥ 3 samples; every reading ≥ 1000 W. The other instrument's ratio interval must contain 1 (gain-free intervals, δ derived at the 987.59 W floor). Partial coupling that can pass: up to 15.2 % (CT) / 20.3 % (VT) into the meter, 68.8 % / 91.7 % into the CW-3 at the floor. Common-response step ≥ 25 % (8) |
| Timing and expiration | A case is in force for a sample after its last period end, within 30 days, unless a CW-3 restart (H frame, SQ = 0 not after 65535, reset reason, receipt gap > 720 s), a device change, an RM-1 reboot, a firmware change or a mapping change happened in between (S-8) |
| Known common modes the tests cannot exclude | 20 accepted modes (9), listed on every corroborating result and counted as intrinsically unidentifiable, never as detections. Among them: `calibration_lineage`, `rewiring_while_case_valid`, `partial_coupling_below_epsilon`, `shared_environment`, `chance_agreement_within_s_min`, `dithered_or_smoothed_echo`, `undetected_level_change`, `firmware_data_path_identity`, `forgery` |

**Recorded after registration, not changed** (section 16): PR-1 (a prose percentage), PR-2 (echo lags of 10 or more samples are
neither refused by R-5 nor declared), PR-3 (the LIMIT probe expects `target_shared`, E-1's order gives `input_missing`; either way
it never corroborates), PR-4 (the fixed harness did not pass the queried reference; corrected before any withheld run).

## 3. What was built (all outside the kernel)

| File | What |
|---|---|
| `src/guppi/sources/reference_meter.py` | RM-1, the synthetic reference meter adapter: writes `meter_power_w` only; device, firmware, boot and sequence are unmapped data |
| `src/guppi/corroboration/parameters.py`, `derivation.py` | the registration: every number, rule, code, mode, the simulation results, the relations; R-5's pure value checks |
| `contract.py` | `SubjectRef`, `EvaluationContext`, `CrossAssessment` (its own record and id; not a B-F2-1 `Assessment`), `StandingResult` |
| `evidence.py` | `EvidenceView`: the ledger as known at `upto_seq`, read through the kernel's public `events()`, `project()`, `explain()` and `last_seq`, every read filtered to `seq ≤ upto_seq` |
| `instruments.py` | CW-3 header and RM-1 identity read from the payloads with the pinned adapters |
| `separation.py` | case files: S-1 reading, S-8 in force, S-2 to S-7 judging |
| `independence.py` | I-1 to I-10, R-5, the levels, the declaration in force |
| `engine.py` | E-1 to E-3: evaluability (A-1 to A-9, I-11), admissibility, the relation, discrimination, residuals |
| `standing.py` | `standing_at`: evaluates a registered plan at one horizon; the plan refusals; C-3 |
| `src/guppi/expectations/contract.py` | one change: CORROBORATED requires the observation to be the assessment's subject (no outcome changes) |
| `tests/bf23_support.py`, `tests/bf23_sim.py`, `tests/bf23_templates/` | the fixed harness, the simulator, the adversarial adapter templates (committed before the blind author started) |
| `tools/bf23_demo.py`, `tools/bf23_withheld.py`, `tools/bf23_false_positives.py` | the demonstration, the withheld runner, the registered simulation |

## 4. The synthetic demonstration

`python3 tools/bf23_demo.py` (about 13 s) builds the declared synthetic world, changes one thing per scenario, and asks for
the Standing of one CW-3 sample about 10 minutes later, through the public `standing_at`.
`docs/experiments/02-b-f2-3-demonstration.txt` holds the full output. Every row reproduces exactly, assessment id included.

| Category | Scenario | Outcome | Corroborates | Level | Standing | Codes |
|---|---|---|---|---|---|---|
| Genuinely separate paths | % binding, 25 W per count, NP 2500 W | consistent | **yes** | evidenced | corroborated | none |
| Genuinely separate paths | W binding, 25 W per count | consistent | **yes** | evidenced | corroborated | none |
| Genuinely separate paths | % binding, 10 W per count, NP 1000 W | consistent | **yes** | evidenced | corroborated | none |
| Echo of PWR | exact echo, aligned, 10 W per count | unevaluable | no | shared_lineage | uncorroborated | `independence_shared_lineage`, `reference_not_admissible`, `values_derived` |
| Echo of PWR | exact echo, lagged 5 samples, 10 W per count | unevaluable | no | shared_lineage | uncorroborated | `independence_shared_lineage`, `reference_not_admissible`, `values_derived` |
| Echo of PWR | echo with copied off-grid timestamps | unevaluable | no | none | uncorroborated | `reference_off_grid` |
| Echo of PWR | echo started 2 min before the sample (declared mode) | consistent | **yes** | evidenced | corroborated | none |
| Shared sensor | shared current transformer | unevaluable | no | shared_lineage | uncorroborated | `independence_shared_lineage`, `reference_not_admissible`, `shared_element:reference.current_sensor`, `shared_element:subject.current_sensor` |
| Shared sensor | shared voltage sense | unevaluable | no | shared_lineage | uncorroborated | `independence_shared_lineage`, `reference_not_admissible`, `shared_element:reference.voltage_sense`, `shared_element:subject.voltage_sense` |
| Shared adapter code | RM-1 parser importing CW-3 helpers | unevaluable | no | shared_lineage | uncorroborated | `adapter_shared`, `independence_shared_lineage`, `reference_not_admissible` |
| Circular calibration | subject lineage names the meter | unevaluable | no | shared_lineage | uncorroborated | `circular_calibration`, `independence_shared_lineage`, `reference_not_admissible` |
| Circular calibration | a CW-3 approval case equals a meter raw | unevaluable | no | shared_lineage | uncorroborated | `circular_calibration`, `independence_shared_lineage`, `reference_not_admissible` |
| Calibration sample reused | a case payload assessed as the subject | unevaluable | no | none | uncorroborated | `calibration_sample` |
| Common mode | meter on another feed (wrong feed) | unevaluable | no | different_measurand | uncorroborated | `common_response_failed`, `independence_different_measurand`, `reference_not_admissible` |
| Common mode | both CTs read 4 % high alike (declared mode shared_environment) | consistent | **yes** | evidenced | corroborated | none |
| Too imprecise to discriminate | idle compressor (50 W) | consistent | no | evidenced | uncorroborated | `not_discriminating` |
| Too imprecise to discriminate | plan NP 2400 W against 2500 W (within s_min) | consistent | no | evidenced | uncorroborated | `not_discriminating`, `residual_occurred:nameplate_claim_differs` |
| Wrong meaning | plan NP 2000 W against 2500 W (k = 1.25) | contradicted | no | evidenced | contradicted | none |
| Genuine disagreement | meter CT gain 0.90: which instrument is wrong is not identifiable | contradicted | no | evidenced | contradicted | none |
| Reference unusable | missing | unevaluable | no | none | uncorroborated | `input_missing` |
| Reference unusable | stale (received 40 s late) | unevaluable | no | none | uncorroborated | `reference_not_live` |
| Reference unusable | frozen for 4 windows | unevaluable | no | none | uncorroborated | `reference_not_live` |
| Reference unusable | invalid (25 kW) | unevaluable | no | none | uncorroborated | `input_invalid` |
| Reference unusable | ambiguous (two readings for one window) | unevaluable | no | none | uncorroborated | `input_ambiguous` |
| Reference unusable | temporally incompatible (sample second 3) | unevaluable | no | none | uncorroborated | `not_aligned` |
| Independence evidence | no declaration (missing) | unevaluable | no | undetermined | uncorroborated | `common_response_missing`, `independence_undetermined`, `lineage_undeclared`, `reference_not_admissible`, `separation_missing:reference.current_sensor`, `separation_missing:reference.voltage_sense`, `separation_missing:subject.current_sensor`, `separation_missing:subject.voltage_sense` |
| Independence evidence | CW-3 restart after the cases (expired) | unevaluable | no | asserted | uncorroborated | `common_response_missing`, `independence_asserted`, `reference_not_admissible`, `separation_missing:reference.current_sensor`, `separation_missing:reference.voltage_sense`, `separation_missing:subject.current_sensor`, `separation_missing:subject.voltage_sense` |
| Independence evidence | new meter mapping revision (invalidated) | unevaluable | no | undetermined | uncorroborated | `common_response_missing`, `independence_undetermined`, `lineage_undeclared`, `reference_not_admissible`, `separation_missing:reference.current_sensor`, `separation_missing:reference.voltage_sense`, `separation_missing:subject.current_sensor`, `separation_missing:subject.voltage_sense` |
| Later knowledge horizon | at the earlier horizon | unevaluable | no | none | unevaluable | `input_missing` |
| Later knowledge horizon | the same sample, at the later horizon | contradicted | no | evidenced | contradicted | none |

Reading the table:
- Genuinely separate paths corroborate.
- Echoes, shared sensors, shared adapter code and circular calibration are **inadmissible**: UNEVALUABLE at the level their evidence supports, never corroborating and never contradicting.
- Agreement too imprecise to tell meanings apart is **consistent but not corroborating** (`not_discriminating`).
- A wrong meaning is CONTRADICTED.
- A genuine disagreement is CONTRADICTED and implicates both instruments, naming no winner.
- Every unusable reference is UNEVALUABLE with its own code.
- A disagreement learned at a later horizon leaves the earlier assessment, and its id, unchanged.
- Two rows corroborate **on purpose**: an echo that starts just before the sample, and both CTs drifting alike. Both are declared common modes (`firmware_data_path_identity` and `shared_environment`) that no test here can detect, and every corroborating result lists them.


## 5. Withheld synthetic validation

### 5.1 Protocol

- **The author was blind.** A separate agent wrote its own seeded generator and 47 cases (150 queries) from:
  - the registered specification and `parameters.py`;
  - the adapters, the standard base world and the fixed replay harness (all committed before it started).

  It never saw the implementation, its tests or the harness's own simulator.
- **The cases were pinned before any run.** `docs/experiments/02-b-f2-3-withheld-manifest.sha256` (committed at c6c1034)
  pins every file of the bundle (`cases.json` = `06fa75fe…`). The generator rebuilds the cases byte for byte. Before the
  run, the manifest mapped 16 queries to declared common modes and pre-registered 30 codes for in-model genuine queries
  that would not corroborate.
- **The implementation was reviewed first.** It was reviewed in four rounds (section 6) and frozen at **f9cac81**. No
  withheld case had been run before that.
- **The cases were run once.** `tools/bf23_withheld.py` scores every falsifier from the **truth labels**, never from the
  author's expectation. The first run is recorded as is:
  - `02-b-f2-3-withheld-first-run.json`: every row;
  - `02-b-f2-3-withheld-first-run.txt`: the tables and the run log.

  `test_bf23_withheld.py` pins the record and reproduces three of its cases row for row.
- **Earlier attempts produced nothing.** Three attempts produced no output, and nothing from them was seen:
  - one was stopped by a tool timeout;
  - one never started, because `/usr/bin/time` is missing;
  - one was lost to a container restart.

  The run then resumed case by case. One case, WC-31 (30 days of traffic), needed a runner-side cache of the B-F2-1
  history, which was shown result-neutral on three finished cases.

### 5.2 Results

| Measure | Result |
|---|---|
| Queries run; errors | 150; 0 |
| Conform to the author's pre-registered expectation (outcome, corroborates, level, codes, Standing) | **150 of 150** |
| Outcomes | 59 CONSISTENT (52 corroborating), 11 CONTRADICTED, 73 UNEVALUABLE, 7 refused plans |
| Positive criterion (in-model genuine) | **65 of 65**: 35 corroborated, 30 with their pre-registered code (`not_discriminating`, residuals, step-1 codes) |
| Headline 1: a wrong meaning (\|k − 1\| ≥ s_min) CORROBORATED, outside a mapped mode | **0** |
| Headline 2: a non-independent reference CORROBORATED, outside a mapped mode | **2: WC-12/0, WC-12/1** (lag-10 echo, PR-2) |
| Known violation: truth not evaluable, outcome CONSISTENT or CONTRADICTED | 2 flagged by the runner (WC-29/1, WC-30/0); both mapped to `undetected_level_change` (5.3) |
| An inadmissible reference changes a Standing | 0 |
| Evaluation writes; an assessment id fails to reproduce on a fresh replay of its horizon | 0; 0 |

**Separate tabulations (section 12):**

- **Corroborated: 52 in all.**
  - 35 in-model genuine.
  - 15 in declared common modes:
    - `firmware_data_path_identity` ×2;
    - `dithered_or_smoothed_echo` ×2;
    - `rewiring_while_case_valid` ×2;
    - `lost_h_frame` ×2;
    - `forgery` ×2;
    - `partial_coupling_below_epsilon` ×2;
    - `undeclared_circular_calibration`, `undetected_level_change` and `wrong_feed_same_steps`, ×1 each.
  - 2 are WC-12.
- **Consistent but not corroborating (by code):**
  - `not_discriminating` ×6;
  - `residual_occurred:same_actor` ×1;
  - `residual_occurred:nameplate_claim_differs` ×1.
- **Inadmissible, by level (UNEVALUABLE at step 2):**
  - shared_lineage 16;
  - asserted 13;
  - undetermined 6;
  - different_measurand 2.
  - Another 36 were unevaluable at step 1, before admissibility.
- **Unevaluable codes at step 1:**
  - `outside_applicability:load_constancy` ×10;
  - `reference_not_live` ×6;
  - `steadiness_unverified` ×5;
  - `input_missing` ×4;
  - `reference_off_grid` ×4;
  - `not_aligned` ×2;
  - `calibration_sample` ×2;
  - `receipt_bounded`, `input_ambiguous`, `input_invalid`, `approval_not_in_force` and `clock_offset_bounds`, ×1 each.
- **Unevaluable because of phase:** WC-28/0 (sample second 59), WC-28/1 (55) and WC-33/1 (6). All three are UNEVALUABLE,
  as `not_aligned` or `receipt_bounded`.
- **Intrinsically unidentifiable:**
  - the 16 mapped-mode queries above;
  - 4 genuine disagreements whose wrong instrument cannot be named (3 CONTRADICTED, 1 UNEVALUABLE).
- **Refused plans:**
  - `plan_superseded` ×2;
  - `plan_after_reading` ×2;
  - `plan_invalid` ×1;
  - `plan_not_registered` ×1;
  - `now_before_horizon` ×1.
- **Echoes (26 queries by truth lineage):**
  - 6 refused by `values_derived`;
  - 1 refused by `r5_undetermined`;
  - 11 refused at step 1 (load constancy ×4, not live ×3, off grid ×3, steadiness ×2);
  - 6 corroborated in declared modes (a late start, dithering, forgery);
  - 2 corroborated outside them (WC-12).

  No exact echo of a registered hypothesis that was active on at least 7 of the 8 R-5 pairs corroborated.

### 5.3 The two queries flagged as known violations

The runner was written before the run. It flags a known violation whenever the truth says "not evaluable" and the outcome
is CONSISTENT or CONTRADICTED.

**What happened:**
- **WC-30/0:** a 2 s dip to 80 % exactly at the sample instant, with correct meanings. It is CONTRADICTED, a false
  contradiction.
- **WC-29/1:** the same dip with the plan's NP wrong by 25 %. The dip cancels the error, so the cross assessment
  corroborates, while B-F2-1 makes the sample's Standing CONTRADICTED.

**Why they may not be falsifications:**
- The manifest mapped both to `undetected_level_change` before the run.
- Section 9 declares that mode, part (2), as "a transient at the subject's instant, which the CW-3 neighbours (states only)
  cannot bound".
- Section 9 also says a query built from a mode "is counted as intrinsically unidentifiable, never as a detection or a
  miss".
- A-10 speaks of a *known* violation of A-1 to A-9, and no A rule can see this one.

So the results here follow the registered text, but **the flag is reported, not dropped, for the owner to judge**. If the
owner reads "known violation" as any violation in the truth, these two also falsify as registered.

### 5.4 What a version 2 could change (proposed, not done)

- **PR-2 (WC-12).** There are two options, and the choice belongs to the owner:
  - extend R-5's sample and rank lags beyond 9, which would need a new simulation of the genuine false-refusal rate;
  - or declare long-lag exact echoes as an accepted mode.
- **PR-3.** Make the LIMIT probe's expected code match E-1 (`input_missing`), or check I-4 before step 1.
- **Cost.** Restrict `standing_at`'s B-F2-1 evaluation to the subject's own sample. This needs an expectations-API change.


## 6. Implementation review (before any withheld run)

Four independent rounds read the implementation against the registered text, without access to the withheld cases. Each
verified defect was fixed as the text says, with a regression test that fails on the code before the fix
(`tests/corroboration/test_bf23_review.py`). Where the text is silent the fix fails closed. Across all four rounds the
genuine world's results did not change: the 30-row demonstration and a 240-assessment genuine sweep stayed identical,
assessment ids included.

| Round | Commit | Defects | Those that could corroborate wrongly |
|---|---|---|---|
| 1. Conformance and adversary lenses | b5ffa01 | 9 | A-6: a frozen meter re-sending one window. S-8: payloads appended to a case hid a later CW-3 restart. E-1/I-11: a mapping not valid at the sample's time was accepted |
| 2. Robustness lens | 35cb534 | 5 | E-3: two values at the subject's instant in one payload were resolved by frame order (corroborated or contradicted) |
| 3. A check of the round 1 and 2 fixes | 941826d | 7 | Four of round 2's "fail closed" paths failed open: a malformed lineage entry was dropped; a declaration with a non-integer version, or swapped under its digest, let an older version stand; a later plan failing its digest stopped superseding. Also: appended payloads could still hide a receipt gap |
| 4. A re-check of round 3 | f9cac81 | 1 | None (a false expiry, on the safe side) |

The other defects changed a code or a level, or crashed:
- A-8 skipped for a starting compressor;
- S-1's checks running after S-8, and a payload-less case reported unverifiable instead of asserted;
- R-5 reading a retransmission's later receipt;
- crashes on an out-of-range device clock and on malformed context;
- shared-element names spelled as in section 2 being ignored;
- the harness not passing the queried reference (PR-4).

Two findings were not code changes:
- The LIMIT probe conflict (PR-3) is recorded in specification section 16.
- `standing_at` re-evaluates the resource's whole B-F2-1 history on every query, so its cost grows with the square of the
  history. Filtering it needs a change to the expectations API, which is out of scope, so it is a stated limit (section 10).


## 7. Tests

| Suite | Result |
|---|---|
| Full suite (`python3 -m pytest -q -p no:cacheprovider -rs`) | **1,201 passed, 0 skipped** (about 5 min) |
| `pyflakes src tests tools` | clean |
| B-F2-3's own (`tests/corroboration/`, 178 tests) | the parameters and their derivations; the harness; evaluability (A-1 to A-10, I-11, E-1 to E-3); independence (I-1 to I-10, S-1 to S-9, R-5); discrimination, residuals, Standing and the plan; isolation from B-F2-5 and the kernel; rule-by-rule tests for each mutant; the 31 review regression tests; the withheld bundle and first run |

CI runs the same command and fails if any test is skipped.


## 8. Mutation testing

The catalogue is `tools/mutation_check.py`, prefix C, run against `tests/corroboration` only. Section 12 of the specification
lists the families the catalogue must cover:
- each A rule;
- T-1 and each tolerance term;
- both points `k = 1 ± s_min` and each alternative row;
- each check I-1 to I-9, each level and the level precedence;
- the decisiveness gate and each R-5 hypothesis family;
- each case rule S-1 to S-9, each δ, each expiry trigger and the selection rule;
- each residual;
- the subject-only Standing;
- each plan refusal;
- B-F2-5 isolation.

The rule is that every mutant must be killed by the non-withheld suite, and survivors are reported as first run. Every run is
recorded as is:

| Run | Code | Mutants | Killed | Survivors, and what each one showed |
|---|---|---|---|---|
| First run (`02-b-f2-3-mutation-first-run.txt`) | ee1f206 | 81 (C01 to C81, pre-registered) | 78 | C03, C05, C41: three missing tests, added; then 81 of 81 |
| After review round 1 | b5ffa01 | 10 (C82 to C89 new; C03, C13 re-anchored) | 10 | none |
| Full catalogue (`02-b-f2-3-mutation-run-35cb534.txt`) | 35cb534 | 97 | 96 | C90: the H-frame test also triggered the SQ rule; the test was fixed (941826d) |
| Full catalogue (`02-b-f2-3-mutation-run-f9cac81.txt`) | f9cac81 (frozen) | 104 | 102 | C97 (a bare-string lineage name) and C104 (the S-8 gap anchor when the tail frame never reached the ledger): two missing tests, added (fddfa30), then killed. All 104 are killed |

Each fix from the review rounds added a mutant: C82 to C104. A mutant whose line a fix changed was re-anchored to the new line
with the same mutation, and the commit names it. Every survivor was a missing test. None needed a code change.


## 9. Non-negotiable regression requirements

| Requirement | Evidence |
|---|---|
| All Milestone A tests | `tests/kernel/`, `tests/test_unfamiliar_source.py`, `tests/test_contract_stability.py`, `tests/test_process_kill.py` pass (section 7) |
| B-F2-1 and B-F2-2 outcomes and historical assessment identifiers | `tests/expectations/`: `test_assessments_reproduce_exactly_across_worlds_and_a_rebuild`, `test_each_declared_version_is_pinned_to_its_digest`, `test_B_F2_1_every_contradiction_is_a_typed_assessment_with_reproducible_provenance`. The B-F2-1 v1 declaration is unchanged (no change under `src/guppi/domains`) |
| The original withheld validation results | `test_the_first_run_results_are_preserved_and_reproduced_exactly` (`docs/experiments/02-withheld-first-run.json`) |
| B-F2-5 monotonicity, rule-9 restrictions and corroboration-blindness | `tests/eligibility/` unchanged and passing; `test_bf23_isolation.py`: the gate never imports B-F2-3, eligibility is identical with and without the meters' traffic, and a cross assessment handed to the gate can only add a denial |
| An independent meter never makes a denied projection eligible | `test_eligibility_is_identical_with_and_without_the_meters`: every non-meter target's eligibility and reasons are identical, and the meter's own targets are never eligible |
| The central-kernel diff | Empty (section 11); `test_the_kernel_gate_and_domains_are_unchanged_since_main` |


## 10. What remains blind (stated, not hidden)

- **Accepted common modes (20, specification section 9).** Every corroborating result lists them, and none is presented as
  detected. The demonstration shows two of them corroborating on purpose:
  - an echo that starts just before the sample (`firmware_data_path_identity`);
  - both current transformers drifting alike (`shared_environment`).
  Others include:
  - a flawed common calibration standard;
  - rewiring while a case is in force;
  - partial coupling below the derived bounds (up to 15 to 20 % into the meter, and 53 to 92 % into the CW-3, can pass);
  - a wrong meaning within 10 %;
  - dithered or smoothed echoes (refused only 27 to 50 % of the time);
  - undetected level changes inside the steady span;
  - forgery.
- **PR-2.** An exact echo lagged by 10 or more samples or receipt ranks is neither refused by R-5 nor declared.
- **Idle loads.** At 25 and 10 W per count, idle samples never corroborate (consistent, not discriminating).
- **One model family.** The specification, the implementation, the withheld cases and the reviews all come from the same
  family of models, so blind spots may be shared.
- **No authentication.** Source identity is claimed, approvals and plan registrations are unauthenticated, and a forger
  defeats every check (FW-6).
- **Evaluation context outside the ledger.** Case files, declarations and plans are context, checked against their digests.
  A changed context is a changed assessment, reported with its own id.
- **Cost.** One query re-evaluates the resource's B-F2-1 history: about 0.7 s at roughly 1,200 ledger events, and about 3 s
  at a day of traffic (measured by the review). Fixing that needs an expectations-API change, which is not made here.
- **Simulated independence is never proof of physical independence.**


## 11. The exact central-kernel diff

```
$ git diff 21d815b -- src/guppi/kernel
(empty)
$ git diff --stat 21d815b -- src/guppi/kernel src/guppi/eligibility src/guppi/domains
(empty)
```

The only change outside `guppi.corroboration`, `guppi.sources.reference_meter`, the tests, the tools and the documents is in
`src/guppi/expectations/contract.py`: CORROBORATED now requires that the observation be the assessment's subject. No B-F2-1 or
B-F2-2 outcome changes.


## 12. Scope

Not done, as the authorization requires:
- no B-F2-4;
- no live integration;
- no action consumer;
- no change to B-F2-5;
- no merge.

This is a draft PR, stopped for owner review.

