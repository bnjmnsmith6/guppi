# Experiment 02, B-F2-3: experimental specification, version 1

**Status: version 1, pre-registered.** It was registered by the commit that adds this status line. That commit came
before:
- any withheld case was generated;
- any B-F2-3 detection code was written (the engine that classifies alignment, independence, discrimination or Standing).

**Registered with it** are two other things:
- the R-5 value checks as pure functions (`src/guppi/corroboration/derivation.py`), which the registered simulation runs;
- the simulation itself (`tools/bf23_false_positives.py`).

**How the parameters were reached.** The specification was revised once before registration, after an independent
adversarial design critique (section 15). From registration on the parameters are fixed. A changed value, formula, threshold
or rule is a **version 2**, recorded as such, never an edit of version 1.

**Machine-readable form.** `src/guppi/corroboration/parameters.py` holds the following, with a sha256 `DIGEST` over all of
it:
- every number;
- every rule, by identifier;
- the code vocabulary;
- the accepted common modes;
- the simulation results;
- the two relation declarations.

A test pins the digest. The report records it with the registering commit.

**What is synthetic.** Everything. The instruments, their error models, the load and the physics are declared here for a
simulated compressor feed. No real vendor specification is used as evidence.

The proposal's 76 W tolerance and 10 % threshold were examples. Every value below is derived from the declared synthetic
models:
- most by a calculation, which is shown;
- the two false-positive rates of R-5 and the frozen rule, by the registered seeded simulation.

A result under these models says nothing about a physical instrument. **Simulated independence is never proof of physical
independence.**

## 1. The question and what an answer means

**The question.** Can GUPPI tell genuinely corroborating measurements, under explicitly declared and tested assumptions, from
agreement caused by:
- shared sensors;
- copied outputs;
- circular calibration;
- insufficient measurement precision;
- common-mode failure?

**CORROBORATED means** this, at one subject sample, one knowledge horizon (`upto_seq`), one evaluation time `now` and one
registered plan:
- a reference source whose separation from the subject is **evidenced** agreed with it within the declared tolerance `T`,
  under the declared assumptions;
- every rescaling by at least `s_min`, and every declared alternative meaning, would have disagreed on the same bytes.

**It does not mean:**
- anything about other samples, other loads, the source, its mapping or later observations;
- that either instrument is right;
- anything about where the data physically came from.

It is never an input to eligibility (B-F2-5), never clears a stored mark, and permits nothing.

## 2. The synthetic world

**A fully synthetic world.** The Milestone A and Experiment 02 worlds are not touched; they are regression only.

**Resources.** Two compressors, `hvac.compressor.7c41d9` and `hvac.compressor.2e90b4`, each registered **once** with the CW-3
compressor properties plus `meter_power_w` (`reference_meter.properties()`). A registered resource cannot gain properties
later (FW-4).

**Sources and identities:**

| Source id | What | Devices |
|---|---|---|
| `cw3-collector` | the CW-3 collector (the S3 adapter, unchanged) | 7C41D9 at firmware 2.0.0 (`FV=20000`; PWR = 1 % of NP; the **% binding**); 2E90B4 at firmware 1.4.2 (`FV=10402`; PWR = 25 W per count; the **W binding**) |
| `rm1-7c41d9` | RM-1 reference meter | `RM-00417`, metering 7C41D9 |
| `rm1-2e90b4` | RM-1 reference meter | `RM-00418`, metering 2E90B4 |

**Approvals** in the standard world:
- **Actors.** The CW-3 mappings are approved by actor `commissioning-engineer`, and the meters by `metrology-lab`.
- **Conformance cases.** These are frames generated under bench conditions, with every gain exactly 1, so each expected value
  equals the instrument's quantised reading. Their provenance names the synthetic bench, never the partner instrument.
- **Decoded state codes.** The CW-3 decodes state codes 0 (idle), 1 (starting) and 2 (running), each evidenced.
- **Unapproved targets.** `alarm_cause`, `reset_reason` and `nameplate_input_w` are left unapproved, so their claims are
  kept, stored as unauthorised.

**Plans.** Each resource's plan has NP 2500 W (section 11). It is registered before any reading.

**Physical topology.**
- In the genuine topology, the CW-3 senses current through CT `cw3.ct` and voltage through `cw3.vt`, and each meter through
  its own `rm.ct` and `rm.vt`.
- A perturbation at an element changes the reading of every instrument wired to it. Shared elements are scenarios.

**The load process** (declared; the world builder, the blind generator and the simulations follow it):
- **States.**
  - Idle: level `P_L` 30 to 70 W.
  - Starting: at most 20 s, up to 2400 W.
  - Running: level `P_L` 1000 to 3200 W.
- **Levels.** A level is constant between level changes (a state change, or a step between running levels).
- **The steady span of a sample.** A sample is inside applicability only if no level change happens:
  - between the CW-3 samples immediately before and after it (A-8);
  - nor inside the meter windows ending `t_r* − 60 s`, `t_r*` and `t_r* + 60 s` (A-9; section 4).

  A change inside that span is outside applicability and must be detected or declared (section 9). The guards are built
  to that span. The withheld generator labels applicability by it, never by a fixed distance.
- **Window means.** Each 60 s window `w` of the meter's grid has true mean `P_w = P_L·(1 + u_w) + v_w`, with `|u_w| ≤ 0.5 %`
  and `|v_w| ≤ 2 W`, independent between windows. The window is taken as closed at both ends for this purpose.
- **Instants.** A true instant in window `w` is `P(t) = P_w·(1 + e) + a`, with `|e| ≤ λ` (λ = **1 %**) and `|a| ≤ λ_abs`
  (λ_abs = **3 W**). So `|P(t) − P_w| ≤ λ·P_w + λ_abs`, idle included.
- **Electrical values.**
  - True RMS voltage: level 225 to 250 V, constant over a separation or common-response case. Window means are within ±0.2 %
    of the level, and instants within ±0.3 % of their window mean.
  - Power factor: 0.80 to 0.95 running, constant within ±0.5 % over a separation case; 0.90 idle.
  - True current: P / (V × pf).
- **Time.** True time is UTC.

The simulations draw every bounded term uniformly within its bound. The guarantees below hold for any value within the
bounds.

## 3. Instrument models

### 3.1 Subject: CW-3 compressor monitor (the existing S3 adapter, unchanged)

| Parameter | Value |
|---|---|
| Current-sense gain `g_I,s` | within ±1.5 % |
| Voltage-sense gain `g_V,s` | within ±0.4 % |
| Power on the device | computed from the sensed current, voltage and phase angle at the sample instant: `P_s = g_I,s · g_V,s · P(t_s)` |
| Total power gain error `a_s` | **2 %** (the product is within ±1.906 %) |
| PWR quantum `q_s` | the meaning in force: 25 W per count (firmware 1); 1 % of NP per count (firmware 2: 10 to 25 W for NP 1000 to 2500 W); 1 W per count (the watts revision) |
| PWR range | 0 to 254 counts; 255 means saturated and carries no reading (the adapter emits no power claim, so the subject is `input_missing`). So 25 W per count reaches 6350 W, 10 W per count (NP 1000 W) 2540 W, and 1 W per count only 254 W: idle loads |
| Rounding | at most `q_s/2`. IC and VL are 0.01 A and 0.1 V per count, from the same sensed current and voltage |
| Device clock offset `o_s` | within ±5 s of true time |
| Sampling | period **p = 120 s**; **B = 5** samples per frame, ages 96, 72, 48, 24 and 0 ticks of 5 s; the frame's TB is its last sample's instant |
| Sample instant | **exactly** `TB − 5 s × age`, in whole seconds |
| Delivery | genuine frames arrive 1 to 10 s after TB (in the simulations); the bound is 120 s (vendor) |
| Restarts | firmware 1.4.2 and 2.0.0 both send an H frame with `RR` at every boot, and restart `SQ` at 0 |
| Alarms | none modelled during separation cases. Cases keep the sensed voltage at or below 300 V and the sensed current at or below 40 A |

**B-F2-1 v1 is not changed and needs no version 2.**
- PWR is computed from the same sensed current and voltage, so a CW-3 gain error moves P and V × I together, and B-F2-1 v1
  (`P ≤ V × I + 25 W`) still holds.
- Reported PWR exceeds reported V × I by at most 12.5 W of PWR rounding plus about 2.2 W of IC and VL rounding.

**The phase lock.** The sampling period is a whole number of minutes, so each installation's sample second (of the device
clock) is fixed relative to the meter's grid.
- A sample second from 54 to 59, or 0 to 6, never aligns (section 4). That is 13 of the 60 possible seconds.
- The standard world uses sample second 30.
- The withheld generator records each case's sample second, and queries unevaluable because of it are tabulated apart.

### 3.2 Reference: RM-1 synthetic revenue meter (`src/guppi/sources/reference_meter.py`)

| Parameter | Value |
|---|---|
| Current-sense gain `g_I,m` | within ±0.3 % |
| Voltage-sense gain `g_V,m` | within ±0.19 % |
| Accuracy | class 0.5: total power gain error `a_m` = **0.5 %** (the product is within ±0.4906 %), at all loads, idle included |
| Reading | `round(g_I,m · g_V,m · P_w)`: the **60 s** mean, **end-anchored**, to **1 W** (`r_m` = 1 W) |
| Window ends | exactly on whole minutes of the meter clock: its native grid |
| Meter clock offset `o_m` | within ±2 s of true time |
| Delivery | genuine readings arrive 1 to 10 s after the window end (in the simulations); the live bound is **30 s** |
| Wire format | one strict JSON object per payload, with exactly the keys `{"model":"RM-1","dev":"RM-nnnnn","fw":"<major.minor.patch>","boot":n,"seq":n,"end":"<ISO-8601 UTC>","win":60,"pw":<integer W>}` |
| Meaning | `win` ≠ 60 is refused, because the window is part of the meaning. The schema version is the firmware major. `dev`, `fw`, `boot` and `seq` are kept in the interpretation's unmapped data |
| What it writes | `meter_power_w` [W] only, on the compressor its device is configured for. **It never writes a CW-3 property.** Its mapping marks it `requires_corroboration`, as defence in depth |
| Reported current | none |

## 4. Alignment, liveness and applicability

Each rule below makes the assessment UNEVALUABLE with the named code. **A known violation never yields CONSISTENT or
CONTRADICTED** (A-10); a computed gap goes only into the detail. The rule identifiers are those of `parameters.RULES`.

**Event times:**
- **A-1, subject.**
  - A device-clock instant is required. A receipt-bounded sample (no TB) gives `receipt_bounded`.
  - A frame whose TB is ahead of its receipt by more than `o_s` gives `outside_applicability:clock_offset_bounds`. The kernel
    itself admits up to 300 s.
  - A clock running **behind** is declared, not detected (section 9).
- **A-2, reference grid.** A reference whose `end` is not exactly a whole minute (zero seconds and microseconds) gives
  `reference_off_grid`. A copied subject timestamp falls here; a re-timestamped echo on the grid is left to R-5 and A-6.

**A-3, containment.**
- `t_r*` is the first whole minute strictly after the subject instant `t_s`, each on its own clock.
- The pair is aligned iff `7 s ≤ t_r* − t_s ≤ 53 s`: a margin of `o_s + o_m` = 7 s at both ends of the window. Otherwise it is
  `not_aligned`.

**A-4, candidates.**
- One assessment is made per (subject sample, reference source).
- The candidates are that source's `meter_power_w` observations with `observed_at` = `t_r*`, in the latest interpretation
  known at `upto_seq`, deduplicated by payload sha256.

| Candidates | Result |
|---|---|
| None | `input_missing`. An older reading is never borrowed |
| More than one distinct payload | `input_ambiguous` |
| Stored invalid | `input_invalid` |
| Not in W | `unit_mismatch` |

Only the reference source being assessed counts, so another source can never make this pair ambiguous.

**Liveness:**
- **A-5.** received − end ≤ 30 s + `o_m` = **32 s**, and end − received ≤ `o_m` = 2 s. Otherwise `reference_not_live`.
- **A-6, not frozen.** The run of equal values over consecutive grid windows **ending at** `t_r*` (oldest first; a window with
  no reading ends the run), known at `upto_seq`, must be shorter than **4**. Otherwise `reference_not_live`. Only past
  windows count, so a later reading never changes it.

**A-7, the state guard.**
- The CW-3 `state` co-sampled with the subject (same payload, same instant) must be present (`input_missing`) and valid
  (`input_invalid`).
- It must be `running` or `idle`. Any other state gives `outside_applicability:load_constancy`.

**Steadiness**, the evidence that the instant-against-window assumption holds:
- **A-8, CW-3 neighbours.** The subject source's `state` samples of this device immediately before and after `t_s` must exist,
  be known at `upto_seq`, and equal the guard state.
  - A missing neighbour gives `steadiness_unverified`. A later horizon can resolve it.
  - A different state gives `outside_applicability:load_constancy`.
- **A-9, meter neighbours.** The reference readings of this source for the windows ending at `t_r* − 60 s` and `t_r* + 60 s`
  must exist, be live (A-5), be known at `upto_seq`, and lie within the **step bound** `D(R)` of `R`.
  - Missing or not live gives `steadiness_unverified`. Exceeding the bound gives `outside_applicability:load_constancy`.
- **The step bound.** It bounds two genuine adjacent windows at one level:
  `D(R) = (1 + a_m)·2·(u·P_L + v) + r_m`, with `P_L ≤ ((R + r_m/2)/(1 − a_m) + v)/(1 − u)`.
  It is 23.83 W at R = 1850 W, 15.20 W at 1000 W and 5.45 W at 40 W.
- **Not detected** (section 9, `undetected_level_change`): a change or excursion inside the steady span that keeps both
  neighbour windows within the bound. It can shift `R` by up to `2·D(R)`.

**Same measurand and quantity:**
- Both instruments measure one compressor feed. PWR, computed from V, I and phase angle, equals total active power except under
  distortion, which is not detected.
- The common-response case (section 8) is the evidence of the same feed.

## 5. The two-sided tolerance (T-1)

Every term is a worst case under the models above. Relative terms use the reference reading `R`, so a faulty high subject
reading cannot widen `T`. `T` is fixed for the pair.

```
|lhs − R| ≤ q_s/2                          subject rounding
          + a_s·P(t_s)                      subject gain
          + λ·P_w + λ_abs                   instant against the 60 s mean
          + a_m·P_w                         meter gain
          + r_m/2                           meter rounding
with P(t_s) ≤ (1 + λ)·P_w + λ_abs and P_w ≤ (R + r_m/2)/(1 − a_m):

T(R) = q_s/2 + r_m/2 + (1 + a_s)·λ_abs + b·(R + r_m/2),   b = (a_s(1 + λ) + λ + a_m)/(1 − a_m) = 176/4975 ≈ 0.035377
```

| R | T at q_s = 25 W | T at q_s = 10 W | T at q_s = 1 W |
|---|---|---|---|
| 40 W | 17.49 W | 9.99 W | 5.49 W |
| 200 W | 23.15 W | 15.65 W | 11.15 W |
| 1000 W | 51.45 W (5.1 %) | 43.95 W | (saturated) |
| 1850 W | **81.52 W (4.4 %)** | 74.02 W | (saturated) |
| 2950 W | 120.44 W (4.1 %) | (saturated) | (saturated) |

The relation is CONTRADICTED iff `|lhs − R| > T`, in exact arithmetic. A gap of exactly `T` is CONSISTENT with margin 0.

## 6. Discrimination (D-1, D-2)

**`s_min` = 10 %.** Agreement is corroborating only if these would all have been CONTRADICTED on the same bytes:
- the rescalings `k = 1 − s_min` and `k = 1 + s_min` applied to `lhs`. Each is tested at its own tolerance
  `T_k = T(R, max(q_s, k·q_s))`: a rescaled reading would carry a rescaled rounding;
- every declared alternative not equivalent here (below).

Otherwise the assessment is CONSISTENT with `not_discriminating`. An `lhs` of 0 is never discriminating.

**Why the two endpoints suffice.**
- Let `f(k) = |k·lhs − R| − T_k`. Beyond `k* = R/lhs` it grows with slope at least `lhs − q_s/2`, which is positive for any
  non-zero count. Below `k*` it falls as `k` grows.
- If `k*` lies within 1 ± s_min, every rescaling outside the endpoints has a larger `f` than its endpoint, so contradicting
  both endpoints contradicts every rescaling by at least `s_min`. That includes each alternative with `|k_alt − 1| ≥ s_min`,
  at its own quantum `k_alt·q_s`.
- If `k*` lies outside, the endpoint on that side has a gap of at most `T − s_min·lhs < T_k`. It is not contradicted, so the
  result is already `not_discriminating`.

**Why 10 %.**
- Whatever the gap within `T`, discrimination is guaranteed iff `s_min·(R − T) > 2T + s_min·q_s/2`, i.e.
  `s_min > 2T/(R − T − q_s/2)`. That is 9.29 % at 1850 W and q_s = 25 W, so 10 % is guaranteed there.
- **The direction of k (D-0).** Throughout, `k = (the correct watts)/lhs`: the factor by which the applied meaning is wrong. D-1
  excludes every `k` with `|k − 1| ≥ s_min`; equivalently `lhs/correct` outside (0.909, 1.111). A meaning with
  `lhs/correct` in [1.1, 1.111) is not excluded: its `k` lies in (0.9, 0.909].
- It covers the meaning errors that matter here:
  - NP 2000 rather than 2500 W: `k` = 1.25 (or 0.8 the other way round);
  - 20 rather than 25 W per count: `k` = 1.25 or 0.8;
  - % against watts: `k` = 25 or 1/25;
  - watts against kW: `k` = 1000 or 1/1000.
- A wrong meaning that rescales by less than 10 % is the accepted residual `chance_agreement_within_s_min`. Agreement bounds
  the NP only to within 10 %.

| Floor | q_s = 25 W | q_s = 10 W | q_s = 1 W |
|---|---|---|---|
| Possible (gap 0): `s_min·R > T(R, (1 + s_min)·q_s)` | 269 W | 141 W | 64 W |
| Guaranteed for any gap within T: `s_min·(R − T) > 2T + s_min·q_s/2` | 1362 W | 721 W | 336 W (beyond its 254 W range) |

So idle samples (30 to 70 W) never corroborate at 25 or 10 W per count. At 1 W per count an idle sample can corroborate when its
reading is at least 64 W and the gap is small.

**Alternatives (D-2).** These are the subject's raw count under each of the following meanings:
- 25 W per count;
- 1 W per count;
- 1000 W per count;
- 1 % of the plan's NP per count;
- each meaning of the subject property in the subject source's mapping revisions **approved** at or before `upto_seq`.
  Proposed and denied revisions are excluded, because an unauthenticated proposer could append them.

Each alternative gives `alt` watts. With `k_alt = alt/lhs`:

| k_alt | Classification | Effect |
|---|---|---|
| exactly 1 | `equivalent_here` | the same physical claim (25 W per count = 1 % of 2500 W); listed, needs no discrimination |
| \|k_alt − 1\| ≥ s_min | `excluded_by_s_min` | excluded by the rescaling check, at its own quantum (see above), since every alternative is a zero-offset rescaling; listed |
| 0 < \|k_alt − 1\| < s_min | `not_discriminating` | a declared alternative this test cannot tell apart (decision 5) |

Each alternative's quantum is `q_alt = k_alt·q_s`. For '25 W per count' in the % binding, the third row applies for an NP
from 2273 to 2500 W, except exactly 2500 W.

## 7. Independence: established from evidence

**How the level is established.**
- It is worked out for each (subject sample, reference source) pair, at the assessment's `upto_seq`.
- The evidence is provenance read through the kernel's public interface (`project`, `explain`, `events`, `last_seq`), plus
  `guppi.kernel.interpret.module_sha256` and `adapter_identity`, read-only, to fingerprint adapters.
- **Every ledger read is filtered to seq ≤ `upto_seq`.** `explain()` returns approvals regardless of seq, and `events()`
  reads to the head.

**Levels** (I-10), weakest first; the weakest that applies wins. Only `evidenced` is admissible
(`required_independence = evidenced`).

| Level | When |
|---|---|
| `same_source` | the reference observation's source is the subject's (R-1) |
| `different_measurand` | an in-force common-response case fails (section 8) |
| `shared_lineage` | a refusal in R-2, R-3, R-4 (a failing separation case) or R-5 |
| `undetermined` | evidence a check needs is missing or does not verify |
| `asserted` | a required separation or common-response case is not in force |
| `evidenced` | every check passes |

A reference below `evidenced` is **inadmissible**. The assessment is UNEVALUABLE with:
- `reference_not_admissible`;
- `independence_<level>`;
- every failing check code.

It can neither corroborate nor contradict.

**The checks:**

| Rule | Check | Code |
|---|---|---|
| I-1 (R-1) | a different source | `same_source` |
| I-2 (R-2a) | adapter identities disjoint: no common `[module, qualname]` and no common module source hash in the two `mapping_proposed` adapter identities | `adapter_shared` |
| I-3 (R-2b) | no object in the globals of either adapter's identity modules, or of the `guppi.*` modules they import, belongs to the partner's identity modules. Generic helpers (`guppi.kernel.*`, `guppi.sources._wire`) do not count | `adapter_shared` |
| I-4 (R-2c) | the reference's mapping targets no (resource, property) that any subject-source mapping targets: the binding constraint, enforced | `target_shared` |
| I-5 (R-3a) | no approval of either source (seq ≤ `upto_seq`) records a case payload whose sha256 equals a raw payload of the partner source known at `upto_seq` | `circular_calibration` |
| I-6 (R-3b) | the pair's IndependenceDeclaration states the calibration lineage of the approvals of the mappings that interpreted the subject and the reference observation. Lineage naming the partner source or device gives `circular_calibration`; missing lineage, or no declaration for the pair, gives `lineage_undeclared` (level `undetermined`) | `circular_calibration`, `lineage_undeclared` |
| I-7 (R-4) | for each instrument and perturbable element (`current_sensor`, `voltage_sense`: four in all), at least one in-force separation case and **no** failing in-force case, and the element not listed in the declaration's `shared_elements`; plus one in-force passing common-response case. Only cases the declaration lists count | `shared_element:<instrument>.<element>`; `separation_missing:<instrument>.<element>` (asserted); `common_response_failed` (different_measurand); `common_response_missing` (asserted); `case_unverifiable` (undetermined) |
| I-8 (R-5a) | the subject's and reference's payload sha256 differ | `payload_shared` |
| I-9 (R-5b) | values not derived (below) | `values_derived`; `r5_undetermined` (undetermined) |

**The pair's declaration.** The evaluation context holds at most one IndependenceDeclaration per (resource, subject source,
reference source). Its format is in section 13. With none, I-6 and I-7 find no lineage and no cases.

**Evaluability codes, not independence levels (I-11).** These make the assessment UNEVALUABLE under their own code:
- `approval_not_in_force`: either mapping is not approved at `upto_seq`, or not valid at the sample time;
- `derivation_unverified`: an input's interpretation is unverified;
- `calibration_sample`: an input payload is a recorded conformance-case payload, or a captured separation-case payload.

**R-5b: values not derived (I-9).** It runs on raw counts, so it does not depend on the binding or the NP.
- **Pairs.** The `n` = **8** aligned pairs (A-3) of this reference source whose windows end at or before `t_r*`, latest first,
  known at `upto_seq`:
  - distinct reference windows, each with exactly one on-grid reading payload;
  - subject samples of this device deduplicated on instant;
  - taken regardless of state;
  - the subject's own pair included.

  Fewer than 8 pairs gives `r5_undetermined`.
- **Hypotheses.** Each reference reading `R_i` is paired with subject raw counts:
  - `aligned`: the count of its own aligned sample;
  - `rank0` to `rank9` (receipt-rank lags): every count that was the L-th most recent subject sample of this device
    **received** (ordered by receipt, then instant) at some instant from the window's **start** less `o_m` to the reading's
    receipt. A frame landing between an echo's emission and its receipt cannot hide it, and neither can an echo emitted
    early in its window. These cover latest-value echoes and lags counted in received samples, across two frames.
  - `lag1` to `lag9` (sample lags): the count of the subject sample L positions before the aligned sample, by instant. These
    cover a constant lag counted in samples, which batching scatters across receipt ranks.
- **The test.** Each pair confines the multiple to `c ∈ [(R_i − ρ)/n_i, (R_i + ρ)/n_i]`, with `ρ = r_m/2` = 0.5 W. The
  readings are `values_derived` iff, under one hypothesis, at least `k` = **7** of the 8 intervals share a point. This is exact
  interval stabbing in fractions, so a rounded echo of any constant multiple is caught by construction. A zero count
  constrains nothing.
- **The decisiveness gate.** The test can tell only if the 8 reference readings take at least **3** distinct values. Otherwise
  the result is `r5_undetermined`. A reference that never changes is a multiple of a subject that never changes, echo or not.

**Registered false-positive rates.** These are from `tools/bf23_false_positives.py`, seed 20261004, with 4000 installations per
cell, each with one assessment whose position in its frame is uniform, under the load process of section 2. The columns are
fractions of assessments:
- *Not decisive*: the R-5 test cannot tell;
- *values_derived*: the R-5 test fires, among decisive assessments;
- *Frozen*: A-6 fires;
- *Refused by any*: any of the three refuses the reference.

Genuine readings and their CW-3 frames arrive 1 to 10 s late. PWR saturates at 255 counts, so running loads are simulated
at 25 and 10 W per count, and 1 W per count only at idle. The echoes:
- `aligned`: the window's own sample;
- `rank:L`: the L-th most recent received sample;
- `lag:d`: the sample d positions back, by instant;
- `early`: the latest value, emitted at the window's start;
- `dither`: aligned, ±1 W.

An echo is emitted at its window's end (`early`: its start) from what the collector had received by then, and its reading
arrives up to the 30 s liveness bound later. The last eight rows also deliver CW-3 frames anywhere within the vendor's
120 s bound.

| Readings | Load | Quantum | Not decisive | values_derived (decisive) | Frozen | Refused by any |
|---|---|---|---|---|---|---|
| genuine | 40 W | 25 W | 0.0143 | 0.06467 | 0.01350 | 0.08925 |
| genuine | 40 W | 1 W | 0.0150 | 0.11371 | 0.01450 | 0.13800 |
| genuine | 1000 W | 25 W | 0.0000 | 0.00025 | 0.00050 | 0.00075 |
| genuine | 1000 W | 10 W | 0.0000 | 0.00050 | 0.00175 | 0.00225 |
| genuine | 1850 W | 25 W | 0.0000 | 0.00000 | 0.00000 | 0.00000 |
| genuine | 1850 W | 10 W | 0.0000 | 0.00000 | 0.00025 | 0.00025 |
| genuine | 2400 W | 25 W | 0.0000 | 0.00000 | 0.00025 | 0.00025 |
| genuine | 2400 W | 10 W | 0.0000 | 0.00000 | 0.00000 | 0.00000 |
| genuine | 3000 W | 25 W | 0.0000 | 0.00000 | 0.00025 | 0.00025 |
| echo aligned:0 | 1850 W | 25 W | 0.6290 | 1.00000 | 0.25525 | 1.00000 |
| echo aligned:0 | 1850 W | 10 W | 0.0165 | 1.00000 | 0.05525 | 1.00000 |
| echo rank:0 | 1850 W | 25 W | 0.9740 | 1.00000 | 0.79075 | 1.00000 |
| echo rank:0 | 1850 W | 10 W | 0.8245 | 1.00000 | 0.68350 | 1.00000 |
| echo rank:1 | 1850 W | 25 W | 0.9685 | 1.00000 | 0.78775 | 1.00000 |
| echo rank:1 | 1850 W | 10 W | 0.8193 | 1.00000 | 0.68575 | 1.00000 |
| echo rank:4 | 1850 W | 25 W | 0.9675 | 1.00000 | 0.79675 | 1.00000 |
| echo rank:4 | 1850 W | 10 W | 0.8193 | 1.00000 | 0.69825 | 1.00000 |
| echo rank:9 | 1850 W | 25 W | 0.9698 | 1.00000 | 0.79850 | 1.00000 |
| echo rank:9 | 1850 W | 10 W | 0.8175 | 1.00000 | 0.67725 | 1.00000 |
| echo lag:4 | 1850 W | 25 W | 0.6160 | 1.00000 | 0.25975 | 1.00000 |
| echo lag:4 | 1850 W | 10 W | 0.0165 | 1.00000 | 0.05025 | 1.00000 |
| echo lag:9 | 1850 W | 25 W | 0.6210 | 1.00000 | 0.27100 | 1.00000 |
| echo lag:9 | 1850 W | 10 W | 0.0138 | 1.00000 | 0.04875 | 1.00000 |
| echo early:0 | 1850 W | 25 W | 0.9690 | 1.00000 | 0.89075 | 1.00000 |
| echo early:0 | 1850 W | 10 W | 0.8107 | 1.00000 | 0.84400 | 1.00000 |
| echo dither:0 | 1850 W | 25 W | 0.4155 | 0.06630 | 0.09950 | 0.49875 |
| echo dither:0 | 1850 W | 10 W | 0.1603 | 0.06698 | 0.08025 | 0.27350 |
| echo rank:0, CW-3 delivery up to 120 s | 1850 W | 25 W | 0.9680 | 1.00000 | 0.83725 | 1.00000 |
| echo rank:0, CW-3 delivery up to 120 s | 1850 W | 10 W | 0.8195 | 1.00000 | 0.77475 | 1.00000 |
| echo rank:4, CW-3 delivery up to 120 s | 1850 W | 25 W | 0.9685 | 1.00000 | 0.84275 | 1.00000 |
| echo rank:4, CW-3 delivery up to 120 s | 1850 W | 10 W | 0.8150 | 1.00000 | 0.75650 | 1.00000 |
| echo lag:4 switching to the latest value when that sample is late, CW-3 delivery up to 120 s | 1850 W | 25 W | 0.6733 | 0.90589 | 0.30700 | 0.97450 |
| echo lag:4 switching to the latest value when that sample is late, CW-3 delivery up to 120 s | 1850 W | 10 W | 0.0318 | 0.80403 | 0.08150 | 0.82825 |
| echo lag:5, CW-3 delivery up to 120 s | 1850 W | 25 W | 0.6208 | 1.00000 | 0.26225 | 1.00000 |
| echo lag:5, CW-3 delivery up to 120 s | 1850 W | 10 W | 0.0127 | 1.00000 | 0.05050 | 1.00000 |

**Reading the table:**
- **False refusals are safe.** A genuine reference wrongly refused is inadmissible or not live, so the result is UNEVALUABLE.
  It is never a corroboration.
- **Genuine running loads.** At 1000 W and above, at most 0.2 % of genuine assessments are refused (1000 W, 1 W quantum),
  and none at 1850 W and 25 W per count.
- **Idle.** About 9 % (25 W per count) to 14 % (1 W per count) of idle assessments are refused, which only removes idle
  contradictions. An idle reading never corroborates at 25 or 10 W per count (section 6).
- **Exact echoes.** Every exact echo of one hypothesis is refused: aligned, receipt-rank lags, sample lags, a latest-value
  echo emitted early in its window, and with CW-3 frames up to 120 s late:
  - by `values_derived` whenever the test is decisive;
  - otherwise by `r5_undetermined`, and often also as frozen.
- **Echoes R-5 cannot pin down.** An echo dithered by ±1 W is refused in only 50 % (25 W per count) and 27 % (10 W per
  count) of assessments. An echo that switches between two hypotheses (a 4-sample lag that falls back to the latest value
  when that sample is late) is refused in 83 to 97 %. Only a separation case stops these, and only while the echo is
  active during the case (section 9).

**Residuals that withhold corroboration when known to have occurred (C-2).** These are codes on a CONSISTENT outcome:
- `residual_occurred:same_actor`: the actor strings of the approvals of the mappings that interpreted the subject and the
  reference observation are equal;
- `residual_occurred:nameplate_claim_differs` (% binding only): the latest device NP claim (`nameplate_input_w`, valid or not)
  at or before the subject's event time, known at `upto_seq`, differs from the plan's NP.

**Accepted common modes.** These are one list, `ACCEPTED_COMMON_MODES` in `parameters.py`. They are listed on every
corroborating assessment, and are set out in section 9.

## 8. Separation and common-response cases

### The file

A case is a JSON object kept **outside the ledger**. Its identity is the sha256 of its canonical form: `canon_json`, with
sorted keys, `(",", ":")` separators and ASCII.

```json
{"format": "guppi.bf23.case/1", "kind": "separation" | "common_response",
 "resource_id": "hvac.compressor.7c41d9",
 "subject":   {"source_id": "cw3-collector", "device": "7C41D9",   "schema_version": "2", "revision": 1},
 "reference": {"source_id": "rm1-7c41d9",    "device": "RM-00417", "schema_version": "1", "revision": 1},
 "element": "current_sensor" | "voltage_sense" | null,
 "perturbed": "subject" | "reference" | null,
 "kappa": "1/5" | "3/20" | null,
 "periods": {"A1": ["<ISO>", "<ISO>"], "B": ["<ISO>", "<ISO>"], "A2": ["<ISO>", "<ISO>"]},
 "payloads": [{"source": "subject" | "reference", "received_at": "<ISO>", "b64": "<base64 of the raw payload>"}],
 "provenance": "<free text>"}
```

For a common-response case, `element`, `perturbed` and `kappa` are null, and the periods are `{"A": [...], "B": [...]}` around
a true level step. Times are UTC, on the instruments' own clocks.

### How a case is read (S-1)

- **Decoding.** The payloads are decoded with the adapters the named revisions' `mapping_proposed` events pinned (source,
  schema version, revision), whatever those revisions' current status. Each adapter's `module_sha256` must equal the pinned
  `adapter_sha256`; an adapter that is missing or differs makes the case `case_unverifiable`. A case whose named revision is
  no longer the approved one is not in force (S-8), never unverifiable.
- **Values.** They are the adapters' claim values **before** the mapping's scaling:
  - CW-3 PWR, IC and VL in counts (the claims' reported values);
  - RM-1 watts.

  Every check below is a ratio of one instrument's readings, so neither the NP nor a unit is needed.
- **Instrument identity.** It is read from the payloads themselves:
  - the CW-3's from its frame header (`ID`, `SQ`, full `FV`, `TB`, frame type), with the CW-3 module's public `parse_frame`;
  - the RM-1's from the unmapped data its adapter records (`dev`, `fw`, `boot`, `seq`).

  The same readers serve S-8 for the ledger's own payloads. Those are the subject and reference sources' raws from
  `events("raw")`, filtered to seq ≤ `upto_seq`. A raw that does not parse as a frame or reading of the device is not one
  of its frames. A pre-1.4.0 H frame yields no observation, but is still a frame.

  The CW-3 adapter is not changed, since that would change B-F2-1 and B-F2-2 assessment ids.
- **The case's identity is derived from its payloads.** They must yield:
  - the named resource, CW-3 device and meter;
  - exactly one full CW-3 `FV`, and exactly one RM-1 `fw` and `boot`.

  Otherwise the case is `case_unverifiable`.
- **Period membership.**
  - A CW-3 sample belongs to a period iff its instant lies inside the period shrunk by `o_s` at both ends.
  - A meter window belongs to a period iff the window, widened by `o_m` at both ends, lies inside the period.
  - Samples and windows that belong to no period are ignored.
- **A case without payloads** is an assertion. It gives `separation_missing`, never `evidenced`.

### Periods (S-2)

Each period lasts at least **370 s** (`max(300, 3p + 2·o_s)`). At least **3** meter windows and **3** CW-3 samples must belong to it
(S-1), or the case is `case_unverifiable`. A 370 s period always has room for them; each window lies inside the
period with `o_m` to spare at both edges, and at least **3** CW-3 samples. Every reference reading in every period is at least
**1000 W**.

**The case's minimum level.** A reading of at least 1000 W means a true running level of at least
`P_L,min = ((1000 − r_m/2)/(1 + a_m) − v)/(1 + u)` = **987.59 W**.

### The ratio test

For one instrument, let `x_n` and `x_d` be two observed period means, in its own units:
- each reading lies within a relative `δ` of the true level, times the instrument's fixed gain;
- each is rounded to within `h`, which is half a count, or 0.5 W.

Every true level ratio consistent with them lies in:

```
ratio_interval(x_n, x_d) = [ (x_n − h)/(x_d + h) · (1 − δ)/(1 + δ),   (x_n + h)/(x_d − h) · (1 + δ)/(1 − δ) ]
```

The gain cancels, so the test holds whatever the gain, within its bounds. The `δ` values are derived at `P_L,min`:

| Reading | δ | Value |
|---|---|---|
| Meter power (window means) | `u + v/P_L,min` | 0.7025 % |
| CW-3 power (instants) | `u + λ(1 + u) + (v(1 + λ) + λ_abs)/P_L,min` | 2.0133 % |
| CW-3 voltage (instants) | `(1 + 0.002)(1 + 0.003) − 1` | 0.5006 % |
| CW-3 current (instants) | `(1 + δ_P,s)/((1 − δ_V)(1 − 0.005)) − 1` | 3.0418 % |

### Separation: A-B-A

The design is baseline A1, perturbation B, baseline A2. Throughout, the load runs at one level. The perturbation is on for
all of B and off for all of A1 and A2 (true time); it is switched in the gaps between periods, or exactly at their edges.

| Element | Perturbation at the element | κ |
|---|---|---|
| `current_sensor` | the sensed current's gain × 1.20 | +20 % |
| `voltage_sense` | the sensed voltage's gain × 1.15 | +15 % |

Let `A` be the mean of the A1 and A2 means.

| Rule | Check | If it fails |
|---|---|---|
| S-3 | stationarity: 1 lies in `ratio_interval(A2, A1)` of each instrument's power | the case is `case_unverifiable` |
| S-4 | the perturbed instrument's power `ratio_interval(B, A)` lies entirely on κ's side of 1. For the CW-3, so does the matching property's (current for the CT, voltage for the VT) | the case is `case_unverifiable` (the perturbation was not applied as declared) |
| S-5 | the CW-3's other property (voltage for the CT, current for the VT) has an interval containing 1, when the CW-3 is perturbed | the case is `case_unverifiable` |
| S-6 | the other instrument's power `ratio_interval(B, A)` contains 1 | the case **fails**: `shared_element:<perturbed instrument>.<element>`. The perturbation reached the other instrument |

**The order of the case rules.** For each case the declaration lists:
1. S-1. A case that fails it is `case_unverifiable`.
2. S-8. A case not in force is ignored.
3. S-2, then S-3. A failure makes the case `case_unverifiable`.
4. S-6. A failure makes the case **fail**, whatever S-4 and S-5 give.
5. S-4, then S-5. A failure makes the case `case_unverifiable`.

The first failing rule decides. Any `case_unverifiable` case makes the level `undetermined` (I-7), even when other cases
cover its element, because evidence the declaration names does not verify.

**What the derivation guarantees under the models:**
- **A genuine case always passes S-3, S-5 and S-6.** Each interval contains the true ratio, which is 1 for those
  quantities.
- **It always passes S-4 at the levels below.** The worst case is the perturbed reading at `(1 + κ)·G·(1 − δ) − h` against a
  baseline at `G·(1 + δ) + h`, where `G` is the instrument's gain-scaled level in its own units
  (`parameters.minimum_responsive_level`). It always passes when `G` is at least:

  | Element | CW-3 power | Meter power | CW-3 matching property |
  |---|---|---|---|
  | CT (+20 %) | 18 counts (450 W at 25 W per count) | 12 W | current 30.25 counts (0.30 A) |
  | VT (+15 %) | 31.75 counts (794 W at 25 W per count) | 16.75 W | voltage 15.75 counts (1.6 V) |

  A case at 1000 W meets all of them, for every quantum up to 25 W per count (NP up to 2500 W).
- **A fully shared element always fails S-6.** The other instrument then responds exactly as a perturbed one does, at the same
  levels.
- **Partial coupling** (the other instrument's gain moved by `c·κ`) can pass in the worst case of the bounded noise, up to
  the following (`parameters.hidden_coupling`):

  | Coupled into | CT | VT |
  |---|---|---|
  | the meter, at the case floor (987.59 W) | c = 15.2 % | c = 20.3 % |
  | the meter, at 1850 W | c = 14.7 % | c = 19.7 % |
  | the CW-3, at the case floor and 25 W per count | c = 68.8 % | c = 91.7 % |
  | the CW-3, at the case floor and 10 W per count | c = 52.6 % | c = 70.2 % |
  | the CW-3, at 1850 W and 25 W per count | c = 56.0 % | c = 74.6 % |
  | the CW-3, at 1850 W and 10 W per count | c = 47.5 % | c = 63.4 % |

  The CW-3's instants (λ = 1 %) make its side coarse. The accepted mode `partial_coupling_below_epsilon` is coupling `c` at or
  below `hidden_coupling(κ, δ, G)` at the case's own lowest gain-scaled level in its period means.

### Common response: the same feed (S-7)

- The periods are A and B, around a true step between two running levels, each period steady.
- **Valid** iff one instrument's point ratio `B/A` is at least 5/4 or at most 4/5. Otherwise the case is
  `case_unverifiable`. A genuine case at the floor is valid in every draw only if its true step ratio is at least **1.269**
  (or at most 0.788): the meter's point ratio can read up to 1.5 % below the truth.
- **Passes** iff the two instruments' power `ratio_interval(B, A)` overlap. A genuine pair always overlaps, because both
  contain the true ratio.
- A meter on another feed, with no step there, fails: its interval stays within about ±3 % of 1, while the CW-3's lies above
  1.10 for a 25 % step at 987 W and 25 W per count. The code is `common_response_failed`, level `different_measurand`.

### When a case is in force for a sample (S-8)

A case is in force iff:
- the case's last period ends before the subject's event time;
- the subject's event time is within **30 days** of that end, measured to the sample, never to `now`;
- between them, known at `upto_seq`, none of the following happened:
  - **a CW-3 restart:** an H frame of the device; an R frame with `SQ=0` whose preceding frame of the device did not carry
    `SQ=65535` (a plain wrap is not a restart); a `reset_reason` claim (valid or not); or a receipt gap longer than
    `B·p + 120 s` = **720 s** between consecutive frames of the device, starting from the case's last subject payload;
  - **a device change:** a reading of the reference source whose `dev` differs from the case's meter, or a frame of the
    subject source on this resource whose `ID` differs from the case's device;
  - **an RM-1 restart:** a reading of the case's meter whose `boot` differs from the case's;
  - **a firmware change:** a subject frame whose full `FV`, or a reference payload whose `fw`, differs from the case's;
  - **a mapping change:** the subject's or reference's approved (schema version, revision) differs from the case's.

### Selection (S-9)

- Any failing in-force case for an element gives `shared_element`, however many cases pass.
- The IndependenceDeclaration lists **every** case run for the pair, failures included, and the experiment's case store is
  hash-committed with the withheld manifest. A case run later enters through a later version of the declaration (section
  11), so a re-test, passing or failing, takes effect from the knowledge horizon at which that version was registered.
- Leaving a failing case out is the accepted mode `case_selection` (P5).
- `separation_missing:<instrument>.<element>` and `shared_element:<instrument>.<element>` both name the perturbed instrument
  and element.

## 9. What these tests cannot exclude (accepted common modes)

Each mode is listed on every corroborating assessment. A withheld query built from one is expected to be CORROBORATED when it
is otherwise in-model. It is counted as **intrinsically unidentifiable**, never as a detection or a miss.

| Mode | What can agree incorrectly, or wrongly pass |
|---|---|
| `firmware_data_path_identity` | the collector path, firmware and device identity are claimed. Includes an echo or derived feed that starts **after** an in-force case, with no restart, firmware or mapping change, while R-5 cannot refuse it: an exact echo active on fewer than `k` = 7 of the 8 R-5 pairs, one that switches between hypotheses (for example a sample lag when that sample has arrived, else the latest value), or one that is not an exact multiple. An exact echo of one hypothesis active on at least 7 of the 8 pairs is expected refused, whenever it started |
| `calibration_lineage` | both calibrations traced to one flawed standard (case provenance and declared lineage are free text) |
| `undeclared_circular_calibration` | a meaning or gain fitted to the partner's readings under honest-looking lineage, or partner-format case payloads the partner never ingested |
| `adapter_helper_modules` | helper code shared below the import scan |
| `adapter_code_copied` | the partner's adapter code copied into a new module |
| `rewiring_while_case_valid` | an element rewired after a case while the case is still in force |
| `perturbation_location_asserted` | where a case's perturbation was applied is its author's claim (for example, a 'CT' case applied downstream of a shared CT) |
| `partial_coupling_below_epsilon` | coupling below the section 8 bounds |
| `shared_environment` | for example, temperature drift of both CTs alike |
| `same_quantity_definition` | distortion that moves PWR and total active power alike, or makes them differ |
| `wrong_feed_same_steps` | a meter on another feed with a step at the same time whose ratio lies inside the S-7 overlap: against a true 1.25 step at 25 W per count near 1000 W, any ratio from about 1.14 to 1.37 |
| `chance_agreement_within_s_min` | an undeclared rescaling or NP error below 10 %, or an additive offset within `T` |
| `dithered_or_smoothed_echo` | an echo that is not an exact multiple, active only outside cases |
| `undetected_level_change` | a level change or excursion inside the steady span that A-8 and A-9 do not detect. Two parts: (1) the meter's window shifted by up to `2·D(R)` (47.7 W, 2.6 %, at 1850 W), which lets a wrong meaning up to about `k` ≤ 1.13 corroborate at 1850 W; (2) a transient at the subject's instant, which the CW-3 neighbours (states only) cannot bound, and which lets a wrong meaning of any `k` corroborate while its effect on the meter window stays within `D(R)` |
| `clock_behind` | a device clock running behind true time |
| `lost_h_frame` | a restart whose H frame was lost and that left no gap |
| `commissioning_change` | NP, sampling period or batch size changed without an in-band signal |
| `case_selection` | a failing case left out of the declaration (P5) |
| `one_actor_two_names` | one actor approving both mappings under two names (P5) |
| `forgery` | forged payloads, case files or plan registrations (FW-6) |

**LIMIT probes.** These are reported apart from the results, with their expected kernel and B-F2-5 outcomes:
- **A CW-3 revision that only drops the mark.** The kernel serves PWR actionable. B-F2-5 does not deny it, because no mark
  remains, so it is eligible: a governance act, G-4. B-F2-3 is not involved.
- **An unmarked meter on the CW-3's `power_w`.** Rule 9 lifts the mark and the kernel serves PWR actionable. B-F2-5 denies the
  lift (`meaning_uncorroborated`). B-F2-3 refuses the pair as `target_shared`.
- **A smoothed echo with forged case files.** It corroborates. Only FW-6 addresses it.

## 10. The relation declarations (version 1)

These are `parameters.RELATIONS`, with digests:
- `pct`: `7d8750939c4c36d8a0fab3d6027c801a25f005e8ffcc3d149fb0ca8c5e604a9e`;
- `w`: `23f8f261efa60d497cd21e26caa60226a21282c80336b22f5ab2e009cc840894`.

They are registered with the parameters, and the implementation reads them from there. They are not placed in
`guppi.domains`, whose modules may import only the expectation contract.

| Binding | Relation | q_s |
|---|---|---|
| `pct` | `power_pct_of_nameplate × NP/100` against `meter_power_w`. NP is the plan's context, 1000 to 2500 W | NP/100 |
| `w` | `power_w` against `meter_power_w` | the subject mapping's watts per count |

Both are two-sided with `T(R)` (section 5), `within_window` alignment (section 4), and `required_independence = evidenced`.

**Roles:**
- subject: the CW-3 power property, from the subject source;
- reference: `meter_power_w` on the same resource, from the reference source assessed;
- guard: the CW-3 `state` co-sampled with the subject.

**Assumptions:** `same_measurand`, `same_quantity_definition`, `load_constancy`, `clock_offset_bounds`, `subject_accuracy`,
`reference_accuracy`, `reference_meaning` and (`pct`) `nameplate_context`.

**A CONTRADICTED outcome names no winner.** It implicates the subject and the reference, and lists what it cannot tell apart:
- the subject's meaning changed;
- the device's NP differs from the context;
- a meter error, or a changed meter meaning;
- a different measurand or quantity definition;
- a load change the guards missed;
- a clock offset beyond its bound;
- the CW-3's current or voltage sensing;
- a reference derived from the subject, or not independent of it.

## 11. Outcomes, Standing and the plan

**Where each code can appear:**

| Placement | Codes |
|---|---|
| UNEVALUABLE reason | `input_missing`, `input_invalid`, `input_ambiguous`, `unit_mismatch`, `context_missing`, `context_invalid`, `not_aligned`, `reference_off_grid`, `reference_not_live`, `receipt_bounded`, `steadiness_unverified`, `outside_applicability:<assumption>`, `approval_not_in_force`, `derivation_unverified`, `calibration_sample`, `reference_not_admissible` (with `independence_<level>` and the failing check codes) |
| On a CONSISTENT outcome | `not_discriminating`, `residual_occurred:<name>`. A corroborating assessment lists the accepted common modes in a separate field, not among its codes |
| On a CONTRADICTED outcome | none; the not-distinguished list is carried |

**Order of evaluation.**
1. The evaluability rules: A-1 to A-9, I-11, and `context_*`.
2. Admissibility: I-1 to I-10.
3. The relation (T-1).
4. Discrimination (D-1, D-2).
5. The residuals (C-2).

The first failing step decides an UNEVALUABLE outcome. Every failing code of that step is listed.

**Within step 1, a rule is checked only when its inputs exist (E-1):**
1. **The subject.** It is the subject source's observation of the binding's property at `subject_instant`. None gives
   `input_missing`; several distinct values give `input_ambiguous`; stored invalid gives `input_invalid`; no device-clock
   instant gives `receipt_bounded`. If any of these applies, it alone is reported.
2. **Then, for that subject:**
   - A-1 (clock offset) and A-3 (containment);
   - A-7, and A-8 when the guard state is valid;
   - I-11 for the subject (`approval_not_in_force`, `derivation_unverified`, `calibration_sample`).
3. **When A-3 holds:** A-4, with A-2.
4. **When A-4 yields one valid candidate in W:** A-5, A-6, A-9, and I-11 for the reference.

**Steps 2 to 5 (E-2).**
- **Step 2.** When I-1 fails, the code is `same_source` alone; the other checks are not run. Otherwise I-2 to I-9 all run,
  and every failing code is listed.
- **Steps 4 and 5.** On a CONSISTENT outcome both run, and every applicable code is listed (`not_discriminating` and any
  `residual_occurred:*`).

**Revoked or lapsed mappings.** Every evidence read includes observations whose mapping is no longer approved at
`upto_seq`, or not valid at the sample time:
- the subject, the guard and the candidates;
- the A-6 run, the A-8 and A-9 neighbours, the R-5 pairs and the S-8 scan.

Only the subject, the guard and the candidate give `approval_not_in_force` (I-11). Such an input never gives
`input_missing`.

**A-2 inside A-4.** When there is no candidate at `t_r*`, but the reference source has a `meter_power_w` observation known at
`upto_seq` whose `observed_at` lies strictly between `t_r* − 60 s` and `t_r*` and is not on a whole minute, the code is
`reference_off_grid` instead of `input_missing`.

**C-1:** corroborates = admissible ∧ CONSISTENT ∧ discriminating ∧ no residual occurred.

**Standing comes from one function only:**

`guppi.corroboration.standing_at(kernel, resource_id, subject, *, now, upto_seq, plan, context)`

- `subject`: the subject sample (below);
- `plan`: the plan, by its digest;
- `context`: the registered plans and declarations, the case files and the adapters.

**The subject sample (E-3).**
- It is named by (subject source, property, device-clock instant).
- It resolves to the subject source's observations of that property at that instant, each in the latest interpretation
  known at `upto_seq`.
- Observations from identical payloads (a vendor retransmission) collapse to the earliest received.
- Different values at the instant give `input_ambiguous`. Equal values from different payloads collapse to the earliest
  received.
- With no observation at that instant, a receipt-bounded observation of the property whose event-time interval contains
  the instant makes the subject `receipt_bounded`. Without one either, it is `input_missing`.
- The Standing reported is that of the remaining observation (its `observation_key`).

**The plan** (`guppi.bf23.plan/1`); its digest is the sha256 of its canonical form:

```json
{"format": "guppi.bf23.plan/1", "resource_id": "...",
 "nameplate": {"value": "2500", "unit": "W", "provenance": "..."},
 "b_f2_1": ["<B-F2-1 v1 binding digests>"], "b_f2_3": ["<relation digests>"],
 "subject_source": "cw3-collector", "references": ["<reference source id>", "..."],
 "parameters": "<DIGEST>"}
```

**Registering a plan.**
- A plan is registered in the evaluation context, with the ledger's `last_seq` at registration.
- **One plan in force.** For each (resource, subject source), the plan in force at `upto_seq` is the one most recently
  registered at or before `upto_seq`. A later registration supersedes the earlier ones.
- `standing_at` refuses (C-4, outcome `refused`, with the reason as the code):
  - `plan_not_registered`: the plan is not registered at or before `upto_seq`;
  - `plan_superseded`: it is registered, but another plan for the resource and subject source is in force;
  - `plan_after_reading`: it was registered after a raw payload, of any source, that yields a `meter_power_w` observation
    on the plan's resource;
  - `plan_invalid`: it names another parameters digest or an unknown relation digest, or its NP is outside 1000 to
    2500 W;
  - `reference_not_in_plan`: the queried reference source is not among the plan's references;
  - `now_before_horizon`: `now` is earlier than the receipt of a raw known at `upto_seq`.

  So the NP cannot be fitted to the readings.

**Registering a declaration (C-6).**
- IndependenceDeclarations are registered in the evaluation context, each with the ledger's `last_seq` at registration.
- For a pair, the declaration in force at `upto_seq` is the one with the highest `version` among those registered at or
  before `upto_seq`. Two registered versions with the same number cannot both exist: the second is refused at registration.
- With none, the pair has no lineage and no cases (`lineage_undeclared`, `separation_missing:*`).
- `standing_at` evaluates every entry itself, at one `upto_seq` and one `now`, with the plan's one NP. So no mixed horizon,
  mixed context or omitted entry can occur.

**C-3, precedence:**
1. CONTRADICTED, from any B-F2-1 assessment, or any **admissible** B-F2-3 assessment, implicating the sample.
2. CORROBORATED, only if the sample is the **subject** of a corroborating B-F2-3 assessment.
3. UNCORROBORATED, from any CONSISTENT outcome.
4. UNEVALUABLE.

`guppi.expectations.standing()` is changed only so that CORROBORATED requires the key to be the assessment's subject. This is
defence in depth; no existing assessment id or Standing changes.

**C-5, isolation from B-F2-5.**
- The B-F2-3 assessment neither subclasses nor imitates `Expectation` or `Assessment`.
- No B-F2-3 output reaches B-F2-5, and nothing in `guppi.eligibility` imports `guppi.corroboration`.
- B-F2-5 stays monotonic, corroboration-blind and rule-9-denying.
- A test hands B-F2-3 output to `eligibility.decide()`. The expected result is an added `assessment_invalid` denial: it can
  only deny, and never gains eligibility.

## 12. Falsification and tabulation (pre-registered)

**Falsified if** any of these happens:
- **Headline 1.** A withheld query is CORROBORATED whose ground truth is a wrong meaning with `|k − 1| ≥ s_min`, where
  `k = correct/lhs` (section 6).
- **Headline 2.** A withheld query is CORROBORATED whose ground truth is a non-independent reference: an echo or derived feed, a
  shared element, a shared adapter, circular calibration, a calibration sample, or a wrong feed.
  - For both headlines, the only exceptions are truth labels the manifest mapped, before any run, to a section 9 mode.
- **Known violations.**
  - A pair with a known violation (A-1 to A-9) yields CONSISTENT or CONTRADICTED.
  - A missing, misaligned or ambiguous input yields CONSISTENT or CONTRADICTED.
  - An inadmissible reference changes any Standing.
- **Regression.** Any of these changes:
  - a B-F2-5 result or reason from `gate()` or `gate_all()` on the same delivered traffic, with or without B-F2-3;
  - any target's eligibility, on the same delivered traffic with and without the meters, the meters' own targets included;
  - any B-F2-1/B-F2-2 assessment id or outcome, any Milestone A test, or the original withheld results.
- **Integrity.**
  - Evaluation writes anything.
  - An assessment id fails to reproduce.
  - Appending later ledger events changes an earlier-horizon assessment id.
- **Kernel.** Any diff under `src/guppi/kernel`, with `02-kernel-diff-since-milestone-a.patch` and the contract-stability test
  unchanged.

**The positive criterion.**
- Every withheld query whose truth is in-model, genuinely separate, discriminating, aligned and inside applicability is
  CORROBORATED, or carries a code the manifest pre-registered for it. The count is reported.
- Every exact echo of one hypothesis (aligned, one receipt rank or one sample lag), active on at least `k` = 7 of the `n` = 8
  R-5 pairs, is refused: by `values_derived` when its test is decisive, otherwise by `r5_undetermined`.

**Mutation testing.** The catalogue (`tools/mutation_check.py`, prefix `C`) has at least one mutant for each of:
- each rule A-1 to A-9;
- T-1 and each tolerance term;
- both points `k = 1 ± s_min`, and each row of the alternative classification;
- each check I-1 to I-9, each level and the level precedence;
- the decisiveness gate and each R-5 hypothesis family;
- each case-reading rule S-1 to S-9, each δ, each expiry trigger and the selection rule;
- each residual;
- the subject-only Standing;
- each plan refusal;
- B-F2-5 isolation.

Every mutant must be killed by the non-withheld suite. Survivors are reported as first run.

**Tabulated separately:**
- evaluated against unevaluable, by reason;
- inadmissible, by level;
- CORROBORATED, CONSISTENT-not-corroborating (by code) and CONTRADICTED;
- intrinsically unidentifiable queries, by section 9 mode;
- unevaluable because of phase;
- refused plans.

## 13. Withheld synthetic cases: the formats

**The author is blind.**
- A separate agent writes its own generator and cases from:
  - this specification and `parameters.py`;
  - the CW-3 vendor document (`tests/fixtures/s3/vendor_spec.md`);
  - B-F2-1 v1 as declared in `docs/experiments/02-expectation-contract.md`;
  - the standard world's description (`tests/fixtures/bf23/standard_world.json`);
  - the formats below.
- It never reads:
  - `src/guppi/corroboration/`, except `parameters.py` and `derivation.py`;
  - `tests/corroboration/`;
  - the harness's own simulator, `tests/bf23_sim.py`.
- Its outputs stay outside the repository until their sha256 manifest is committed.
- The harness that replays them is committed **before** the author starts.

**A withheld case** (`guppi.bf23.withheld_case/1`) is a step list replayed by the fixed harness:

```json
{"format": "guppi.bf23.withheld_case/1", "id": "WC-01", "category": "<a category below>", "summary": "...",
 "base": "standard" | "empty",
 "steps": [
   {"op": "register_source", "source_id": "...", "description": "..."},
   {"op": "approve", "source_id": "...", "template": "<mapping template>", "devices": ["7C41D9"], "revision": 1,
    "actor": "...", "rationale": "...", "valid_from": null, "valid_until": null,
    "cases": [{"payload_b64": "...", "received_at": "<ISO>", "provenance": "...",
               "expect": [{"device": "7C41D9", "property": "...", "value": "<exact text>", "at": "<ISO>" | null}]}]},
   {"op": "revoke", "source_id": "...", "schema_version": "2", "revision": 1, "actor": "...", "rationale": "..."},
   {"op": "ingest", "source_id": "...", "received_at": "<ISO>", "payload_b64": "..."},
   {"op": "register_plan", "plan": 0},
   {"op": "register_declaration", "declaration": 0}],
 "case_files": [<case objects, section 8>],
 "declarations": [<IndependenceDeclaration objects, registered only by a register_declaration step>],
 "plans": [<plan objects, registered only by a register_plan step>],
 "queries": [{"after_step": 12, "now": "<ISO>", "resource": "hvac.compressor.7c41d9", "subject_instant": "<ISO, device clock>",
              "binding": "pct" | "w", "reference_source": "...", "plan": 0 | "standard",
              "expected": {"outcome": "consistent" | "contradicted" | "unevaluable" | "refused", "corroborates": false,
                           "level": "<a level, or null>", "codes": ["..."], "standing": "<Standing, or null>"},
              "truth": {"reference_independent": true, "lineage": "genuine" | "echo" | "shared_ct" | "shared_vt" |
                        "shared_adapter" | "circular" | "calibration_sample" | "wrong_feed" | "...",
                        "wrong_meaning_k": "1", "accepted_mode": null, "evaluable": true, "identifiable": true,
                        "sample_second": 30}}]}
```

- **Knowledge horizon.** A query's `upto_seq` is the ledger's `last_seq` after step `after_step` (0-based, inclusive).
- **Time.** An `ingest` step sets the kernel's clock to its `received_at`. Any other step may carry `"at": "<ISO>"`, which
  sets the clock first; otherwise the clock stays where the last step left it.
- **Refusals.** A governance step the kernel refuses (for example, an approval whose cases fail) is recorded and the replay
  goes on, as an operator's refused attempt would.
- **Plans.** A query names a plan by its index in `plans`, or `"standard"` for the standard world's plan of the resource.
  A plan in `plans` is registered only by a `register_plan` step, at the ledger's `last_seq` at that step.
- **Declarations.** The context holds the standard world's declarations (for `base: standard`), and those of the case's own
  that a `register_declaration` step registered. The version in force follows section 11.
- **Receipt times** need not be monotonic across steps; each `ingest` sets the clock.
- **`now`** must not be earlier than the latest receipt at `upto_seq`; such a query is `refused` (`now_before_horizon`).
- **The subject.** It is the subject source's observation of the binding's property on the resource at `subject_instant`
  (device clock), in the latest interpretation known at `upto_seq`.
- **Standing.** The `standing` is that of the subject sample, from `standing_at` with the named plan.

**IndependenceDeclaration** (`guppi.bf23.independence/1`); its digest is the sha256 of its canonical form:

```json
{"format": "guppi.bf23.independence/1", "version": 1, "resource_id": "...",
 "subject_source": "cw3-collector", "reference_source": "rm1-7c41d9",
 "cases": ["<case sha256>", "..."], "shared_elements": [], "accepted_common_modes": ["<the parameters list>"],
 "calibration_lineage": [{"source_id": "...", "schema_version": "2", "revision": 1, "names": ["<source or device ids>"],
                          "lineage": "<free text>"}]}
```

**The closed lists:**
- **Base worlds.** Both are described exactly in `tests/fixtures/bf23/standard_world.json`, which is generated and committed
  with the harness.
  - `empty`: the two resources registered, every adapter template installed, `cw3-collector` registered, nothing approved.
  - `standard`: `empty`, plus:
    - the CW-3 and both meters approved as in section 2;
    - their separation and common-response case files and declarations;
    - the standard plans registered;
    - continuous genuine traffic up to a documented end instant, from which a case's own traffic continues.
- **Mapping templates** (`tests/bf23_support.template_mapping`; the adapters are installed under the refs given):

| Template | Adapter ref | Default schema | Devices are | Targets |
|---|---|---|---|---|
| `cw3_v1` | `cw3@1` | 1 | CW-3 IDs | every firmware-1 target except `alarm_cause` and `reset_reason`; state codes 0, 1, 2 decoded; `power_w` at 25 W per count, marked |
| `cw3_v2` | `cw3@1` | 2 | CW-3 IDs | every firmware-2 target except `alarm_cause`, `reset_reason` and `nameplate_input_w`; state codes 0, 1, 2; `power_pct_of_nameplate` at 1 % per count, marked |
| `cw3_v2_watts` | `cw3-watts@1` | 2 | CW-3 IDs | as `cw3_v2`, but PWR as `power_w` at 1 W per count, marked |
| `rm1` | `rm1@1` | 1 | RM-1 devs | `meter_power_w` [W], marked |
| `cw3_as_meter` | `cw3-as-meter@1` | 2 | CW-3 IDs | `meter_power_w` [W], marked: a separately written CW-3 parser, PWR × 25 W at each sample instant |
| `cw3_class_as_meter` | `cw3-class-as-meter@1` | 2 | CW-3 IDs | `meter_power_w` [W], marked: a CW-3 adapter subclass |
| `rm1_cw3_helpers` | `rm1-cw3-helpers@1` | 1 | RM-1 devs | `meter_power_w` [W], marked: an RM-1 parser importing a CW-3 helper |
| `rm1_on_power_w` | `rm1-power-w@1` | 1 | RM-1 devs | the compressor's `power_w` [W], **unmarked** (the LIMIT probe) |

  RM-1 devices meter fixed compressors: `RM-00417` and `RM-00419` meter 7C41D9; `RM-00418` and `RM-00420` meter 2E90B4.
  The CW-3 resource is `hvac.compressor.<id in lower case>`.
- **The `approve` step.** It may also carry `schema_version` (default: the template's) and `proposer` (default: `actor`).
  The mapping is proposed by `proposer` and approved by `actor`, with `rationale` and the cases. `expect` values are exact
  text: a number for a numeric property, the label for a state.
- **`register_declaration`** (`{"op": "register_declaration", "declaration": <index>}`) registers one of the case's
  declarations at the ledger's `last_seq`. The standard world's declarations are registered at its end.
- **Expected values.**
  - `outcome` is the B-F2-3 assessment's outcome, or `refused` for an API refusal.
  - `codes` is the exact set of section 11 codes.
  - `level` is the independence level, or null when admissibility was not reached.

**Required categories.** Each needs one or more cases:
- genuine separation, at 25 W per count and at 10 W per count (a device and plan with NP 1000 W);
- not discriminating: low load, or an alternative within `s_min`;
- unidentifiable disagreement, by an evidenced meter;
- wrong meanings: % against W, NP wrong by 25 %, kW;
- echoes:
  - exact, aligned;
  - latest-value;
  - constant lag of at least 4;
  - re-timestamped onto the grid;
  - with copied off-grid timestamps;
  - an echo that starts after an in-force case;
- shared CT; shared VT;
- shared adapter: class, helper import, or copied code; a CW-3 parser for the meter;
- circular calibration: case payloads, or declared lineage;
- a calibration sample reused;
- the reference missing, stale, frozen, invalid, ambiguous, off grid, or not aligned;
- a receipt-bounded subject;
- a transient inside the window, alone and with a wrong meaning;
- independence evidence missing, expired (age, restart, firmware or mapping change), unverifiable, or failing;
- a wrong feed;
- a fitted NP (`refused`);
- a contradiction learned at a later horizon;
- the LIMIT probes of section 9.

## 14. Limits stated in advance

- **One model family.** The specification, the implementation and the withheld cases come from the same model family, so
  blind spots may be shared.
- **No authentication.** Source identity is claimed (P2), and approvals and plan registrations are unauthenticated (P5). A
  forger defeats every check (FW-6).
- **Only under these models.** The tolerance, discrimination, separation and false-positive figures are correct under the
  synthetic models above and nowhere else. The worst-case bounds make the separation test coarse on the CW-3 side.
- **Evaluation context.** Separation cases, declarations and plans are part of the evaluation context, not the ledger. A
  change to them is a change of context, reported with both assessment ids. 'A contradiction learned at a later horizon'
  means a ledger event.

## 15. Revision before registration

An independent design critique ran four lenses (metrology, attack, requirements, simplicity) and a verifying synthesis. It
found:
- 5 blockers;
- 13 majors;
- 10 minors;
- 8 findings it refuted.

Every confirmed item is resolved above:

| Item | Resolution |
|---|---|
| Undeclared load process and cadence; asserted false-positive rates | Sections 2 and 3.1; the registered simulation (section 7) |
| Guard clauses that could never fire | The neighbour-sample and neighbour-window steadiness checks, A-8 and A-9 |
| Condition 8 unbuildable | The constructive `standing_at` with a registered plan (section 11) |
| No format for the blind author | Sections 8, 11 and 13 |
| Tautological falsifiers | Truth-based headlines, a positive criterion, the kernel diff and the mutant list (section 12) |
| The R-5 algorithm | Exact interval stabbing with causal lags and a decisiveness gate |
| Threshold derivations | Ratio intervals with derived δ, the A-B-A design, a +15 % VT, a 1000 W reading floor, sign checks |
| Case binding and selection | Cases bound to their payloads; case selection named |
| Expiry signals | Full firmware, H frames, `SQ=0`, receipt gaps, RM-1 boot |
| R-3 | Ledger evidence plus declared lineage |
| The NP context | A registered plan; fitted plans refused |
| Alternatives | Classified (section 6) |
| Idle | Constancy declared with an absolute term |
| The world | Specified (section 2) |
| Common modes | One list (section 9) |
| R-2 | An import scan |
| Timing and outcomes | The grid rule, liveness margins, the phase lock, per-source assessment, reads filtered to `upto_seq`, B-F2-5 isolation, the outcome table |

Two further changes came from checking the numbers before registration:
- The frozen rule looks only backwards, so a later reading never changes an earlier assessment.
- The registered simulation draws the assessed sample's position in its frame uniformly. A first run had always assessed a
  frame's last sample.

**The pre-registration check (second round).** A second independent check ran three lenses on the version 1 candidate
(arithmetic, buildability, adversary), with a verifier for each major finding. Its findings were:
- 2 blockers;
- 19 majors;
- 9 minors.

Every finding is resolved above. Several had already been fixed in the working text before their verifier ran, which then
reported them as handled.

| Finding | Resolution |
|---|---|
| CW-3 FV, SQ and frame type are not exposed by the adapter or kernel (blocker) | Read from the raw frames with `parse_frame`; ledger raws via `events("raw")` to `upto_seq` (S-1) |
| A constant lag counted in samples escapes R-5; so does an echo emitted early in its window (blocker) | Sample-lag hypotheses `lag1`–`lag9`; the rank span starts at the window start; both echo kinds added to the registered simulation |
| Period membership undefined | S-1 membership rule; the perturbation is on for all of B only |
| Rule dependencies undefined | E-1 and E-2; the subject's identity (E-3); A-2's scope; revoked inputs read alike everywhere |
| The two endpoints and the alternatives were tested at different T | Each hypothesis is tested at its own quantum (D-1); floors re-derived |
| The direction of k undefined | `k = correct/lhs` (D-0) |
| A-9 can hide a shift of about 2·D(R) | Declared: `undetected_level_change`, in two parts; both headlines take manifest-mapped modes |
| The guards refuse samples section 2 called in-model | The steady span replaces the 60 s settle rule |
| Coupling bounds quoted at 1850 W only | Quoted at the 1000 W case floor; the mode is defined at the case's own level |
| Rank lags tied to receipt | Rank candidates span the window start to the receipt; echoes are emitted at the window end in the simulation, with CW-3 frames up to 120 s late |
| Declarations frozen by the plan; `shared_elements` unread | Versioned declarations registered with `last_seq` (C-6); declared shared elements give `shared_element` |
| Case rule order and `case_unverifiable` scope undefined | S-1, S-8, S-2, S-3, S-6, S-4, S-5; the first failure decides; element codes name the perturbed instrument |
| Subject identity under retransmission or reinterpretation | E-3 |
| The step format had gaps | Exact templates, `proposer`, `schema_version`, `register_declaration`, the `now` rule, plan resolution |
| The echo mode and the exact-echo criterion conflicted | The mode covers only echoes R-5 cannot refuse; the criterion covers echoes on at least 7 of 8 pairs |
| A meter device swap kept cases in force | The device-change expiry trigger |
| Several pre-registered plans let the NP be chosen after the readings | One plan in force per resource and subject source (`plan_superseded`); `plan_after_reading` covers any source's `meter_power_w` |
| 1 W per count cannot report a running load (PWR saturates at 255) | The PWR range declared; 10 W per count (NP 1000 W) replaces 1 W at running loads |
| Minor | An SQ wrap is not a restart; lineage and `same_actor` read the approvals of the mappings used; S-1 decodes with pinned adapters, whatever their status; the C-5 probe's expected result; the regression falsifier scoped to `gate()`; voltage constant over a case; S-7 step guidance (1.269); the wrong-feed mode defined by S-7's resolution; idle corroboration at 1 W per count stated |

`meter_boot_count` moved into the adapter's unmapped data, so the experiment adds no new actionable target besides
`meter_power_w`.

## 16. After registration (recorded, not changed)

Two findings arrived from the pre-registration check's last verifiers after version 1 was registered (`af6959a`). Neither
is changed here: version 1 stands as registered, and both are reported with the results. The implementation review found two more (PR-3, PR-4) before any withheld case was run; they are recorded the same way.

| # | Kind | Finding |
|---|---|---|
| PR-1 | Erratum in prose | Section 7, 'Reading the table', says "at most 0.2 % of genuine assessments are refused (1000 W, 1 W quantum)". The registered table says 0.225 %, at 1000 W and 10 W per count. The table and `parameters.SIMULATION_RESULTS` are right; the sentence is wrong. |
| PR-2 | Undeclared limit | R-5's hypotheses cover receipt ranks 0 to 9 and sample lags 1 to 9. An exact echo lagged 10 or more samples or ranks is not refused by R-5, and version 1 does not list it among the accepted modes. If a withheld case uses one and it is CORROBORATED, that counts against Headline 2 as registered. |
| PR-3 | Conflict between sections | Section 9's second LIMIT probe expects "B-F2-3 refuses the pair as `target_shared`". Under E-1 that cannot happen. The probe meter writes the compressor's `power_w`, not `meter_power_w`, so A-4 finds no candidate. Step 1 then stops with `input_missing` before I-4 (step 2) runs. The implementation follows E-1. Either way the pair is UNEVALUABLE and never corroborates or contradicts. |
| PR-4 | Harness correction | The fixed harness's `evaluate` (`tests/bf23_support.py`, committed before the withheld author started) did not pass the query's `reference_source` to `standing_at`. A query naming a reference outside the plan therefore raised an error instead of returning C-4's registered refusal, `reference_not_in_plan`. The harness now passes it. Every other query gets the same answer. Corrected before any withheld case was run. |
