# Experiment 02, B-F2-3: experimental specification (draft under review; becomes version 1 when pre-registered)

**Status: DRAFT under adversarial design review. Not yet pre-registered.** When the review's changes are made, this
document becomes version 1 in a separate commit, before any withheld case is generated and before any B-F2-3 detection
code is written. From then on the parameters are fixed: a changed value, formula, threshold or rule is a **version 2**,
recorded as such, never an edit of version 1.

**Machine-readable parameters.** `src/guppi/corroboration/parameters.py`. Its canonical record and sha256 digest are pinned by a
test, and the experiment report records the digest and the commit that registered it. The code reads every number from there.

**What is synthetic.** Everything. The instruments, their error models and the physics are declared here for a simulated
compressor feed. No real vendor specification is used as evidence: the proposal's 76 W tolerance and 10 % threshold were
examples, and the values below are **derived from the declared synthetic models**. A result under these models says nothing
about any physical instrument. Simulated independence is never proof of physical independence.

## 1. The question

Can GUPPI tell genuinely corroborating measurements, under explicitly declared and tested assumptions, from agreement
caused by:
- shared sensors;
- copied outputs;
- circular calibration;
- insufficient measurement precision;
- common-mode failure?

**What CORROBORATED will mean.** At one sample, one knowledge horizon (`upto_seq`) and one evaluation context:
- two sources whose separation is **evidenced** agreed within the declared tolerance `T`, under the declared assumptions;
- every declared alternative meaning, and every rescaling by at least `s_min`, would have disagreed on the same bytes.

**What it will not mean.** It says nothing about:
- other samples, other loads, the source or its mapping;
- whether either instrument is right;
- where the data physically came from.

It is never an input to eligibility (B-F2-5), it never clears a stored mark, and it permits nothing.

## 2. The synthetic world

- **One single-phase compressor feed per compressor**, with physical sensing elements identified by name.
- **The genuine topology.** The CW-3 senses current through CT `cw3.ct` and voltage through `cw3.vt`. The reference meter
  senses current through its own CT `rm.ct` and voltage through its own `rm.vt`.
- **Other topologies are scenarios.** For example, the meter wired to `cw3.ct` is the shared-sensor scenario. Perturbing an
  element changes the reading of every instrument wired to it.
- **True load `P(t)`**, at 1 s resolution:

| State | Load | Variation |
|---|---|---|
| idle | 30 to 70 W | |
| starting | up to 2400 W, for at most 20 s | |
| running | 1000 to 3200 W | Load constancy (§4) |

- **Power factor** 0.80 to 0.95 running, 0.90 idle. True RMS voltage 225 to 250 V. True current = P / (V × pf).
- **Clocks.** True time is UTC.

## 3. Instrument models

### 3.1 Subject: CW-3 compressor monitor (the existing S3 adapter, unchanged)

| Parameter | Value |
|---|---|
| Current-sense gain `g_I,s` | within ±1.5 % |
| Voltage-sense gain `g_V,s` | within ±0.4 % |
| Power | computed on the device from the sensed current, voltage and phase angle at the sample instant: `P_s = g_I,s × g_V,s × P(t_s)` |
| Total power gain error `a_s` | **2 %** (the product of the gains is within ±1.906 %) |
| PWR quantum `q_s` | the meaning in force: 25 W per count (firmware 1, documented); 1 % of NP per count (firmware 2, documented: 25 W at NP 2500); 1 W per count (watts, the meaning found after the silent change) |
| Rounding | at most `q_s / 2` |
| IC, VL | 0.01 A and 0.1 V per count, from the same sensed current and voltage |
| Device clock offset `o_s` | within ±5 s of true time |
| Sample time | `TB − 5 s × age`: an instant |
| Averaging | none: an instantaneous sample |

Because PWR is computed from the same sensed current and voltage, a CW-3 gain error moves P and V × I together. So B-F2-1 v1
(`P ≤ V × I + 25 W`) still holds under this model. B-F2-1 v1 is **not changed** and needs no version 2 here.

### 3.2 Reference: RM-1 synthetic revenue meter (new adapter)

| Parameter | Value |
|---|---|
| Current-sense gain `g_I,m` | within ±0.3 % |
| Voltage-sense gain `g_V,m` | within ±0.19 % |
| Accuracy | class 0.5: total power gain error `a_m` = **0.5 %** (the product is within ±0.4906 %) |
| Reading | the mean of true × gain over a **60 s window, end-anchored** on the meter clock, rounded to the nearest **1 W** (`r_m` = 1 W) |
| Window ends | on whole minutes of the meter clock (the meter's native grid) |
| Meter clock offset `o_m` | within ±2 s of true time |
| Delivery | within **30 s** of the window end (the live bound) |
| Wire format | one strict JSON object per payload: `{"model":"RM-1","dev":"RM-xxxxx","fw":"2.1.0","boot":n,"seq":n,"end":"<ISO-8601 UTC, meter clock>","win":60,"pw":<integer W>}` |
| Schema version | the firmware major version. The adapter refuses `win` ≠ 60: the window is part of the meaning |
| What it writes | `meter_power_w` (W) and `meter_boot_count` on the compressor resource it is mapped to, in a new world. **It never writes the CW-3's power properties** |
| Marking | its mapping marks `meter_power_w` `requires_corroboration`, as defence in depth |

## 4. Load-constancy and measurement-alignment assumptions

- **Load constancy** (`load_constancy`).
  - While running and at least 60 s after the last state change, `|P(t) − P̄_w| ≤ λ × P̄_w` for every t in any 60 s window `w`.
  - **λ = 1 %.**
  - Starting transients, and the 60 s after any state change, are outside applicability.
- **Clock offsets** (`clock_offset_bounds`): `|o_s| ≤ 5 s` and `|o_m| ≤ 2 s`.
- **Containment.** A subject sample at `t_s` and a reference window ending at `t_r` are aligned iff the subject's
  worst-case instant interval lies inside the window:
  - `[t_s − (o_s + o_m), t_s + (o_s + o_m)] ⊆ [t_r − 60 s, t_r]`, both on their own clocks.
  - The margin is `o_s + o_m` = **7 s**, so 46 s of each 60 s window is usable (77 %).
- **The maximum span** follows: `max_skew` = 60 + 2 × 2 + 2 × 5 = **74 s**. No aligned pair spans more.
- **Exactly one reference.**
  - Exactly one live reference window containing the sample: aligned.
  - None: `input_missing`. When a reference window overlaps the sample only within the margin, `not_aligned`.
  - More than one: `input_ambiguous`.
  - An older reading is never borrowed.
- **Live reference** (`reference_not_live` otherwise):
  - delivered within 30 s of its window end, and not ahead of receipt by more than `o_m`;
  - not **frozen**, meaning the same value in 4 or more consecutive windows of the meter's grid.
- **Subject time** (§3.1).
  - A device-clock instant is required. A receipt-bounded sample (no TB) gives `receipt_bounded`, and never corroborates.
  - A device time ahead of receipt by more than `o_s` gives `outside_applicability:clock_offset_bounds`. The kernel itself
    admits up to 300 s.
- **State guard.**
  - The subject's co-sampled CW-3 state must be present, valid, and `running` or `idle`.
  - `starting` gives `outside_applicability:load_constancy`.
  - So does any other state reading in the containment span that differs from it, or any two subject power samples within
    the reference window that differ by more than `2λR + 2 × q_s/2`.
- **Same measurand and quantity** (`same_measurand`, `same_quantity_definition`). Both instruments measure the same
  compressor feed, and PWR, computed from V, I and phase angle, equals total active power. Under current distortion the two
  differ. This is declared, not detected, and is listed among what a contradiction cannot tell apart.

## 5. The two-sided tolerance

For a pair with reference reading `R`, every term is a worst case. Relative terms use `R`, so a faulty high subject reading
cannot widen `T`. `T` is fixed per pair, including under rescaling and for every alternative meaning (§6).

```
|lhs − R| ≤ q_s/2                       subject rounding
          + a_s · P(t_s)                subject gain
          + λ · P̄                       load constancy: instant against the 60 s mean
          + a_m · P̄                     meter gain
          + r_m/2                       meter rounding
with P̄ ≤ (R + r_m/2)/(1 − a_m) and P(t_s) ≤ (1 + λ) P̄:

T(R) = q_s/2 + r_m/2 + b · (R + r_m/2),     b = (a_s(1 + λ) + λ + a_m)/(1 − a_m) = 176/4975 ≈ 0.035377
```

| R | T (q_s = 25 W) | T (q_s = 1 W) |
|---|---|---|
| 40 W | 14.43 W (36.1 %) | 2.43 W |
| 200 W | 20.09 W (10.0 %) | 8.09 W |
| 1000 W | 48.39 W (4.8 %) | 36.39 W |
| 1850 W | **78.46 W (4.2 %)** | 66.46 W |
| 2950 W | 117.38 W (4.0 %) | 105.38 W |

- CONTRADICTED iff `|lhs − R| > T`, in exact arithmetic.
- A gap of exactly `T` is CONSISTENT, with margin 0.

## 6. Discrimination: the minimum rescaling

- **`s_min` = 10 %.**
- Agreement corroborates only if, at the same `T`, two kinds of wrong reading would have been CONTRADICTED on the same bytes:
  - every rescaling `k × lhs` with `|k − 1| ≥ s_min`. Checking `k = 1 ± s_min` suffices, because the gap grows outward;
  - every **distinct** alternative meaning (below).
- Otherwise the assessment is CONSISTENT with `not_discriminating`, never corroborating.

**Why 10 %.**
- At running load the tolerance is about 4.2 % of the reading. Whatever the gap, guaranteed discrimination needs
  `s_min × R > 2T`. At 1850 W that requires `s_min` > 8.5 %.
- 10 % keeps that margin above 1064 W at the 25 W quantum. It also covers the meaning errors that matter here:
  - a 2000 W rather than 2500 W nameplate (25 %);
  - 20 rather than 25 W per count (20 %);
  - % against watts (×25);
  - watts against kW (×1000).
- A wrong meaning that rescales by less than 10 % is an accepted residual, `chance_agreement_within_s_min`. Agreement bounds
  the nameplate only to within 10 %.

| Floor | q_s = 25 W | q_s = 1 W |
|---|---|---|
| Discrimination possible (gap 0): `s_min × R > T` | R ≥ 202 W | R ≥ 16 W |
| Guaranteed for any gap within T: `s_min (R − T) > 2T` | R ≥ 1064 W | R ≥ 84 W |

So idle samples (30 to 70 W) at the 25 W quantum never corroborate.

**Alternative meanings** for PWR, each computed from the subject's reported count:
- 25 W per count;
- 1 % of the context NP per count;
- 1 W per count;
- 1000 W per count;
- each meaning of the subject's property in every revision of the subject source's mappings in the ledger at `upto_seq`.

An alternative that gives **exactly the subject's watts** at this sample is the same physical claim (for example, 25 W per count
equals 1 % of 2500 W). It is listed as `equivalent_here`, and it neither needs discrimination nor blocks it. Every other
alternative must be CONTRADICTED at `T`, or the assessment is `not_discriminating`.

## 7. Independence: established from evidence

**How it is established.**
- The level is worked out for each pair, at the assessment's `upto_seq`, from provenance read through the kernel's public
  interface (`project`, `explain`, `events`, `last_seq`).
- A versioned **IndependenceDeclaration**, whose digest enters each assessment, can lower the level, never raise it.
- Every check can only refuse.

**Levels**, weakest first. The weakest level that applies wins:

| Level | When |
|---|---|
| `same_payload` | the subject and reference share one raw payload |
| `same_source` | the same `source_id` (R-1) |
| `shared_lineage` | any of R-2 to R-5 fails, or the declaration names a shared element |
| `undetermined` | evidence a check needs does not verify at `upto_seq` (for example, fewer than `n` aligned pairs, or a retained case file whose hash does not match) |
| `asserted` | a perturbable element has no in-force, passing separation case |
| `evidenced` | everything passes |

**Required independence of the v1 relation: `evidenced`.** A reference below it is **inadmissible**. The assessment is
UNEVALUABLE with `reference_not_admissible`, plus the level and the failing codes. It can neither corroborate nor contradict.

**The checks:**

| # | Check | Fails as |
|---|---|---|
| R-1 | different `source_id` | `same_source` |
| R-2 | each source has its own mapping approved and in force at `upto_seq`; both derivations verified; adapter identities disjoint (no shared module and class, and no shared module source hash) | `approval_not_in_force`, `derivation_unverified`, `adapter_shared` |
| R-3 | neither approval's conformance cases (recorded in the ledger) include a payload of the partner source; the retained case files, verified against the approval's `cases_sha256`, do not expect the partner's property; neither source's approval rests on the partner's readings | `circular_calibration` (a missing or unverifiable retained case file gives `undetermined`) |
| R-4 | for each perturbable element of each instrument (`current_sensor`, `voltage_sense`), an in-force separation case passes (§8) | `shared_element:<element>` if a case fails; `asserted` if none is in force |
| R-5 | judged on the subject's pair and on the `n` = 5 aligned pairs ending at the subject; fewer than 5 gives `undetermined` | see below |

**R-5 in detail:**
- `payload_shared`: the subject and the reference raw payloads have equal sha256.
- `calibration_sample`: an input's payload is a conformance-case payload of either approval, or a captured payload of a
  separation case.
- `values_derived`: for some lag `L` in {0, 1, 2, 3} subject samples and some constant `c`, at least `k` = 4 of the 5 pairs
  satisfy `|R_i − c × lhs_{i−L}| ≤ ρ`, with `ρ = r_m/2` = 0.5 W. `c` is taken from each pair in turn.
- `times_derived`: in at least 4 of the 5 pairs, the reference time equals the subject's, or every reference time is
  `t_s + d` for one constant `d` while lying **off** the meter's native whole-minute grid.

**Stated false-positive rates**, from the model at 1850 W:
- `values_derived`: about 1 × 10⁻⁶ per assessment. The chance that a genuine pair matches within 0.5 W is about 1/157.
- `frozen`: about 6 × 10⁻⁶ per run of 4 windows.
- `times_derived`: 0 for an on-grid genuine meter, by construction.

**Residuals that withhold corroboration when known to have occurred** (`residual_occurred:<name>`):
- `same_actor`: the two approvals' actor strings are equal;
- `nameplate_claim_differs`: a device NP claim within the context's validity interval differs from the context.

**Accepted common modes.** These are declared with a rationale, enter the digest, and are listed on every corroborating
assessment:
- `firmware_data_path_identity`: the collector path, firmware and device identity are claimed, not authenticated;
- `calibration_lineage`: both calibrations may trace to one flawed standard, and case provenance is free text;
- `adapter_helper_modules`: modules an adapter imports are not fingerprinted (until FW-7);
- `rewiring_while_case_valid`;
- `shared_environment`: for example, temperature drift of both CTs alike;
- `chance_agreement_within_s_min`;
- `one_actor_two_names` (P5);
- `forgery` (FW-6): forged payloads or case files.

## 8. Separation cases: perturbation sizes, cross-response, timing and expiry

**The format.**
- A separation case is a JSON file kept **outside the ledger**, content-addressed by its sha256, and listed in the
  IndependenceDeclaration before evaluation.
- It contains:
  - the element, its instrument (`cw3` or `rm`) and the perturbation applied;
  - the baseline and perturbation periods (true UTC);
  - for each instrument, the source id, firmware (declared schema version), boot or restart marker and mapping revision in
    force;
  - the **captured raw payloads** of both instruments over both periods, base64 with receipt times.
- The evaluator decodes the captured payloads with the **approved adapters**, whose fingerprints are checked against the
  mappings' pinned `adapter_sha256`, and with the mappings' scalings.
- A case without captured payloads is an assertion. It gives `asserted`, never `evidenced`.

**Perturbations**, applied at the element so that every instrument wired to it responds:

| Element | Perturbation | Must move (perturbed instrument) | Must not move (perturbed instrument) |
|---|---|---|---|
| `current_sensor` | gain × 1.20 (κ = +20 %) | power, and current where reported | voltage |
| `voltage_sense` | gain × 0.90 (κ = −10 %) | power, and voltage where reported | current |

**Response.** Δ = mean over the perturbation period − mean over the baseline period, with the baseline at running load `P̄`
and `V̄`, `Ī` its means:

| Quantity | Threshold |
|---|---|
| Perturbed instrument, power | `|Δ_P| ≥ δ_P = |κ| × P̄ / 2`: 185 W (CT) or 92.5 W (VT) at 1850 W |
| Perturbed instrument, matching property | `|Δ_I| ≥ κ_I × Ī / 2`, or `|Δ_V| ≥ |κ_V| × V̄ / 2` |
| Perturbed instrument, other property | `|Δ_V| ≤ 0.005 × V̄ + 0.1 V`, or `|Δ_I| ≤ 0.02 × Ī + 0.01 A` |
| **Permitted cross-response** of the other instrument, power | `ε = λ_case × P̄ + q_other`, with `λ_case` = 1 % (drift of period means in steady running) and `q_other` its quantum. At 1850 W: **19.5 W** for the meter, **43.5 W** for the CW-3 at 25 W per count |

**Timing.** Each period must:
- last at least **300 s**, longer than every averaging window (60 s), the delivery bound (30 s) and the CW-3 tick (5 s);
- hold at least 3 complete meter windows and 3 CW-3 samples;
- run throughout, at least 60 s after the last state change.

**Reciprocity.**
- There is one case per element per instrument: 4 cases in all.
- Perturbing the meter's own elements must move the meter, so a frozen or echoing meter fails.

**Expiration.** A case is in force from its end until the first of these, read from the ledger at `upto_seq`:
- **30 days**;
- a restart of either instrument: a CW-3 `reset_reason` observation, or a change of the meter's `boot`;
- a firmware change: a payload of either source whose declared schema version differs from the case's;
- a mapping revision: the mapping in force for either source at the subject's sample is not the one the case records.

**What a case outcome means:**
- A failing case gives `shared_element:<element>`, so the level is `shared_lineage`.
- An expired or missing case gives `asserted`.
- A hash that does not match gives `undetermined`.

## 9. Known common-mode failures the separation tests cannot exclude

Each of these can make both instruments agree incorrectly, with every case passing. They are reported, not hidden:
1. **Calibration lineage.** Both gains are traced to one standard that is wrong by up to `s_min`, or by more when the
   standard is wrong by a common factor.
2. **Shared environment.** Both CTs drift alike with temperature. Separation tests run at one temperature.
3. **Rewiring after a case, while it is still valid.** For example, the meter's CT moved onto the CW-3's CT conductor.
4. **Forgery.** Smoothed echoes with forged case files or payloads (FW-6). These are the T-11 LIMITs.
5. **A wrong meaning within `s_min`**, such as an NP that is wrong by less than 10 %.
6. **One actor using two names** for the two approvals (P5).
7. **Shared quantity definition under distortion.** If both instruments compute power the same wrong way, distortion
   cannot separate them.

## 10. The relation declarations (version 1)

There are two bindings, like B-F2-1:

| Binding | Statement | Tolerance |
|---|---|---|
| `% binding` | `power_pct_of_nameplate × NP / 100 = meter_power_w`, with context NP. The NP carries a provenance, a value and a validity interval | `T(R)` with `q_s` = NP/100 |
| `W binding` | `power_w = meter_power_w` | `T(R)` with `q_s` = the subject mapping's watts per count |

Both have:
- **Inputs bound by role and source:**
  - subject: CW-3 power, from the subject source;
  - reference: `meter_power_w`, from any other source;
  - guard: the CW-3 `state` co-sampled with the subject.
- `within_window` alignment (§4), a two-sided relation, and `required_independence = evidenced`.
- **Assumptions:** `same_measurand`, `same_quantity_definition`, `load_constancy`, `clock_offset_bounds`, `subject_accuracy`,
  `reference_accuracy`, `reference_meaning` and (% binding) `nameplate_context`.

**What a CONTRADICTED outcome cannot tell apart** (it names no winner, and implicates both inputs):
- the subject's meaning changed;
- the device's NP differs from the context;
- a meter error, or a changed meter meaning;
- a different measurand or quantity definition (for example, distortion);
- a load change;
- a clock offset;
- the CW-3's current or voltage sensing;
- a reference derived from the subject, or not independent of it.

## 11. Corroboration and Standing

**CORROBORATED needs all eight conditions:**
1. CONSISTENT under the two-sided relation.
2. Established level `evidenced` (`independence_<level>` otherwise).
3. Discriminating (`not_discriminating`).
4. Inputs verified and approvals in force (`derivation_unverified`, `approval_not_in_force`).
5. Aligned on the event time with no known violation (`receipt_bounded`, `outside_applicability:<assumption>`).
6. No residual known to have occurred (`residual_occurred:<name>`).
7. No input is a conformance or separation sample (`calibration_sample`).
8. One complete pinned plan for the resource, checked by Standing (`plan_incomplete`, `plan_mismatch`): the B-F2-1 bindings
   and the B-F2-3 bindings, with their expectation, context and declaration digests, one `upto_seq` and one evaluation time.

**Only the subject gains CORROBORATED.** CONTRADICTED wins. Standing is per sample, per horizon and per evaluation context.
It is never generalised to the source, the mapping or later observations.

**Boundaries with B-F2-5:**
- B-F2-5 is unchanged: monotonic, corroboration-blind, and with its rule-9 denials.
- No B-F2-3 output reaches it. Its plan has no B-F2-3 entries, and nothing in `guppi.eligibility` imports
  `guppi.corroboration`.
- A meter never makes a previously denied projection eligible. This is tested on every target.

## 12. Falsification and tabulation (pre-registered)

**Falsified if:**
- an in-scope wrong meaning is CORROBORATED (the **headline count**);
- a pair below `evidenced` corroborates or contradicts;
- a B-F2-5 result or reason changes with B-F2-3;
- evaluation writes anything;
- an assessment id fails to reproduce;
- a missing, misaligned or ambiguous input yields CONSISTENT or CONTRADICTED;
- a B-F2-1/B-F2-2 assessment id or outcome changes, a Milestone A test changes, or the original withheld results change.

**Tabulated separately:**
- evaluated against unevaluable;
- in-scope rows against `outside_applicability` rows;
- CORROBORATED, CONSISTENT and not corroborating (by code), CONTRADICTED, and UNEVALUABLE (by reason);
- the **intrinsically unidentifiable** cases: a wrong meaning within `s_min`, an accepted common mode that occurred, and
  forgery. These are counted, never hidden.

## 13. Withheld synthetic cases

**The author is blind.**
- A separate agent authors the cases from this specification and the published wire formats only, without the detection
  code.
- It writes its own generator, and the generated cases with their truth and expected outcomes, outside the repository.
- Only their sha256 manifest is committed before any case is run.

**Required categories:** one or more cases each for
- genuine separation;
- echoes: exact, lagged and re-timestamped;
- a shared adapter;
- a shared CT;
- circular calibration;
- a calibration sample reused;
- an undetectable common mode;
- not discriminating;
- unidentifiable disagreement;
- each kind of missing, stale, invalid, ambiguous or misaligned reference;
- independence evidence missing, expired or revised;
- a later-horizon contradiction.

**Reporting.**
- Results are reported as first run. Any later fix is reported separately and does not replace the first-run record.
- Unevaluable and intrinsically unidentifiable cases are tabulated separately.

## 14. Limits stated in advance

- **The same model family** wrote the specification, the implementation and the withheld cases, so blind spots may be shared.
- **Nothing here authenticates a source.** Source identity is claimed (P2), and approvals are unauthenticated (P5). A forger
  defeats every check (FW-6).
- **Under these synthetic models only.** The tolerance, discrimination and separation thresholds are correct under the
  models above and nowhere else.
