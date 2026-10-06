# Experiment 02: the expectation contract (Milestone B)

**Status: first slice (B-F2-1, B-F2-2).** The owner accepted it as a successful first research slice, subject to normal
review of PR #2. It is prepared for final review and is **not merged**. Synthetic data only. Nothing here talks to a device,
a live integration or a language model, and nothing here can cause an action.

Milestone A (`main` at `14955bf`, report `docs/experiments/01-evidence-contract.md`) is the baseline: an experimental evidence
contract, not a production-certified system.

## Owner's review decisions (after the first slice)

| # | Decision | Where it shows |
|---|---|---|
| 1 | **Vocabulary.** Keep the two-level split between an assessment's Outcome and an observation's Standing. CONSISTENT means a declared relation is satisfied under its assumptions; it is not proof of correct meaning. CORROBORATED is reserved for the separately specified independent, two-sided contract of B-F2-3. | "The contract" (unchanged) |
| 2 | **B-F2-5 is the next slice, ahead of B-F2-3.** It is a pure, read-only, assessment-aware eligibility gate outside the kernel, and monotonic: it can only remove eligibility, so a kernel denial can never become permission. It denies on relevant unresolved contradictions, missing or unevaluable required assessments, and interpretations that still require corroboration. It never denies unrelated resources. The projection and its assessments must share the knowledge horizon and evaluation context; stale or mismatched assessments are not current evidence. It returns typed reasons and provenance, and it is a research signal with no action consumer. It must be tested against the contradicted-current-and-voltage limitation and with a property test showing it never turns a denial into permission. | "Next slices" below. It goes in a separate, bounded draft PR **after this one is merged**. |
| 3 | **B-F2-3 stays outside the kernel.** Corroboration may improve evidence **Standing only**; it must never lift `projection.actionable = false` through the gate. Standing and eligibility are separate contracts. Not implemented yet: its independent-source requirements are proposed, and the authorization-boundary decision is described separately. | Proposal delivered for review **outside this PR**; where to commit it is an open owner decision |
| 4 | **CI.** A separate, minimal GitHub Actions maintenance PR is approved: Python 3.11, pytest and pyflakes, full Git history, no live credentials, no broader workflow permissions. | "Repository maintenance: CI" |
| 5 | **Experiment discipline.** This PR stays limited to B-F2-1 and B-F2-2. The regression fixture and the first-run withheld results are preserved. Evaluated and unevaluable controls are kept apart, as are in-scope detection errors and observations outside the declared error budget. A known violation of a rule's measurement-error assumption is reported explicitly, never treated silently as ordinary applicable evidence. | "Withheld validation" (re-tabulated), `docs/experiments/02-withheld-first-run.json`, and the rule under "Rules that bind every later engine" |

## Mission

Determine whether GUPPI can recognise contradictions and changes of meaning in individually plausible observations while
preserving provenance, uncertainty and the distinction between detection and diagnosis.

The full milestone (research report, "Milestone B: Expectation contract"):
- implement threshold, deadline, missing-event, conflict, contextual-baseline and change-point assessments;
- put deterministic rules and at least two statistical engines behind the same typed interface;
- never expose causal diagnosis as anomaly output.

That is the destination, not this slice. This slice is the smallest cross-signal experiment that can fail: B-F2-1 and B-F2-2,
over Milestone A's unchanged CW-3 regression fixture.

## Hypothesis (this slice)

**H2.1.** A declared, versioned expectation can be evaluated **outside the kernel**, reading evidence only through the kernel's
public read interface (`project`, `explain` and `last_seq`). It can find the silent in-range PWR change that Milestone A admitted, which no
single observation reveals: all 7 in-range silent-change samples contradicted, none of the 34 controls. Each finding is a typed,
reproducible assessment with provenance, and no evidence is changed.

**H2.2.** The same expectation, declared as an upper bound only, lets a downward change of meaning (W to kW) pass. The system
reports that pass as consistency, never as corroboration, and the interpretation stays uncorroborated and not actionable.

### What would falsify it

| # | Falsified if |
|---|---|
| F-1 | Any of the 7 in-range silent-change samples is not CONTRADICTED, or any of the 34 control samples is CONTRADICTED |
| F-2 | The W-to-kW samples are CONTRADICTED (the bound cannot see them), or any is reported as corroborated, or the projection becomes actionable |
| F-3 | Evaluation changes the ledger, an observation or a projection; or an assessment cannot be reproduced exactly from the ledger and the declaration (also after a rebuild into a fresh database) |
| F-4 | A missing, invalid, misaligned or ambiguous input yields CONSISTENT (a fabricated pass) |
| F-5 | Detection needs a kernel change. This would be recorded in the central-change ledger, and "outside the kernel" reported as falsified |
| F-6 | An assessment names a cause, or a CONTRADICTED outcome is reported against PWR alone when the relation cannot tell which input is wrong |
| F-7 | In the withheld cases: a false positive on a correct reading inside the declared applicability, or a false negative outside the cases declared undetectable in advance |

## Scope

| In this slice | Not in this slice |
|---|---|
| The expectation contract's vocabulary: outcomes, standings, declarations, assessments | Threshold, deadline, missing-event, contextual-baseline and change-point engines |
| One deterministic relation engine (a declared inequality between co-sampled fields of one payload) | Statistical engines (none yet; at least two are required for the milestone) |
| One declared physical expectation, in two bindings (PWR as % of nameplate, PWR as W) | Independent corroboration (B-F2-3), change-point brackets (B-F2-4), actionability (B-F2-5) |
| B-F2-1, B-F2-2, withheld synthetic validation | Persisting assessments, any kernel change, anything live |

## The contract

### Detection is not diagnosis

An assessment says only whether a declared relation held among specific observations under declared assumptions.

- It has no cause field.
- A CONTRADICTED assessment implicates **every** input and **every** assumption. It lists the explanations the relation cannot
  tell apart, for example "real power overstated", "current understated" or "an assumption does not hold".
- It never says that PWR is wrong. In the research report's terms, it is a deviation assessment, never a causal hypothesis,
  and one kind is never silently converted into the other.

### Two levels, five words

A single status cannot express B-F2-2. A sample can pass the check (CONSISTENT) while its meaning is still unconfirmed
(UNCORROBORATED), and both are true at once. The contract therefore separates two levels.

**Outcome:** what one evaluation of one expectation found.

| Outcome | Meaning |
|---|---|
| `CONSISTENT` | Every input was present, valid, aligned and in the declared unit, and the relation held within its declared tolerance. For a one-sided or same-source relation this is a *necessary* condition only: it is not confirmation. |
| `CONTRADICTED` | Inputs as above, and the relation was violated beyond its tolerance. The inputs, under the declared assumptions, cannot all be right. |
| `UNEVALUABLE` | The relation could not be evaluated. This is not a pass and not a failure. It always carries a reason: `input_missing`, `input_not_co_sampled`, `input_invalid`, `input_ambiguous` (also when the *subject* has a second reading for the same sample), `unit_mismatch`, `context_missing` or `context_invalid` (a context value that is not an exact number inside the declared range). |

**Standing:** what all assessments together say about one observation's interpretation. Every input counts, not only the
subject.

| Standing | Meaning |
|---|---|
| `CONTRADICTED` | At least one evaluable assessment that includes it is CONTRADICTED. This is an unresolved anomaly. |
| `UNCORROBORATED` | Not contradicted. At least one assessment is CONSISTENT, but none can corroborate: each is one-sided, or all of its inputs come from one payload. It parallels the kernel's `MEANING_UNCORROBORATED` (nothing independent confirms what the value physically means) but is a separate judgement. It also applies to inputs, such as current and voltage, that the kernel does not mark. |
| `UNEVALUABLE` | No assessment that includes it could be evaluated. |
| `CORROBORATED` | Reserved. It requires a CONSISTENT outcome of a **two-sided** relation between **independent** sources (B-F2-3), and the observation must be that assessment's **subject**: corroboration never spreads to the other inputs. Nothing in this slice can produce it, by construction. (The subject-only condition was added to `standing()` by B-F2-3 as defence in depth; no assessment id or Standing changed.) |

Standing is computed from assessments and is never stored. It does not change the kernel's statuses or its `actionable` flag;
that is B-F2-5.

### An expectation declaration

An expectation is data: id, version, statement, inputs, relation, tolerance, assumptions, alignment and applicability. Its
`digest` (sha256 of the canonical declaration) goes into every assessment. A changed relation, tolerance or assumption is a new
version, never an edit.

- **Relation.** `lhs` and `rhs` are sums of terms, where a term is a rational coefficient times a product of named inputs. They
  are compared in a declared unit under a declared *sidedness*:
  - `upper_bound`: CONTRADICTED iff `lhs > rhs + tolerance`;
  - `lower_bound`: CONTRADICTED iff `lhs < rhs - tolerance`;
  - `two_sided`: CONTRADICTED iff `|lhs - rhs| > tolerance`.

  Arithmetic is exact (`Fraction`), as in the kernel.
- **Inputs.**
  - *Observed inputs* bind a name to a resource property and the unit it must be in.
  - *Context inputs* are declared parameters of one resource, each with a value, unit and provenance, and optionally a
    declared range. A supplied value must be an exact number (`int` or `Fraction`) inside that range, or the assessment is
    UNEVALUABLE (`context_invalid`). Using one is recorded as uncertainty `context_assumed`, because a parameter is an
    assumption, not evidence. A context has no validity interval in this slice.
- **Alignment.** `co_sampled`: every observed input must come from the subject's source, resource, raw payload and current
  interpretation, with an *identical* event-time statement. If the payload holds more than one such reading of any input,
  the subject included, the sample is ambiguous. Nothing else is paired. In particular:
  - nothing from another payload;
  - nothing merely overlapping in time;
  - nothing older.
- **Independence.** `same_payload`: the inputs share one source. Agreement among them establishes internal consistency only,
  so a common-mode failure can pass unseen. Every evaluable assessment carries uncertainty `internal_consistency_only`.

### An assessment

Each assessment is a frozen, typed record. It holds:
- the expectation (id, version, digest);
- the subject and every input, each with its full provenance:
  - raw seq and payload sha256, and its ordinal (claim order within the interpretation, so duplicate records stay
    distinct);
  - interpretation seq;
  - mapping id and revision, and adapter sha256;
  - source and resource;
  - the interpreted value and unit, and the reported value and unit;
  - event-time interval and time basis, and receipt time;
  - kernel quality, reasons and uncertainties;
- every context value used, with its provenance;
- `lhs`, `rhs`, tolerance and margin;
- the outcome;
- unevaluable reasons, with the input each one concerns;
- uncertainties (the inputs' kernel uncertainties, plus `internal_consistency_only`, `one_sided` and `context_assumed` as
  they apply);
- the assumptions relied on;
- for CONTRADICTED only, the explanations not distinguished;
- the evaluation time and the knowledge time (`upto_seq`).

Its `assessment_id` is the sha256 of the canonical record, without the session-local `obs_id` handles. The same ledger,
declaration, context, evaluation time, `upto_seq` and verification state give the same id. That holds across processes, hash
seeds and `rebuild_into` a fresh database. A derivation restored unverified is a different epistemic state, so it gives a
different id. An evaluation time earlier than the receipt of the evidence it would assess is refused.

Assessments are **derived, like projections**. They are computed on demand and are never authoritative; the ledger is. In this
slice they are not persisted, so contradicted evidence stays exactly where it was: in the ledger, in `explain`, and in every
projection's buckets. Whether to persist them is a decision for B-F2-4.

### Rules that bind every later engine

- **Unevaluable is explicit.** Missing, stale, invalid, temporally incompatible or ambiguous input gives UNEVALUABLE with a
  reason. It never gives a pass.
- **A known violation of a measurement assumption is reported explicitly** (owner decision 5).
  - An observation known to break a rule's measurement-error assumption is outside that rule's applicability. It is never
    counted as ordinary applicable evidence, in either direction.
  - In this slice the engine cannot know a measurement error. The withheld evaluation therefore puts every sample whose
    pre-registered truth states one in its own rows, apart from every in-scope count.
  - A wrong *meaning* (a changed scaling, or a wrong nameplate context) also breaks a declared assumption. But finding it is
    the rule's job, so such samples are listed explicitly and counted as detection targets.
- **Scope is explicit.** An expectation is applied to named resources. Every observation of its subject property for such a
  resource, valid or not, gets exactly one assessment. Evidence about resources it is not applied to (including unregistered
  devices, whose claims the kernel holds invalid) gets none, and stays the kernel's business.
- **A revoked meaning is not evidence.** Observations under a revoked mapping get no assessment at later knowledge times.
  Their earlier assessments are reproduced exactly at any `upto_seq` before the revocation.
- **Assessments are about a sample, not about now.** An assessment covers its subject's event-time interval. Staleness is a
  property of using it for a present decision. An old CONSISTENT assessment says nothing about the current state.
- **Freeze learning during unresolved anomalies.** No baseline learns in this slice. Any later learning engine must exclude
  observations whose standing is CONTRADICTED, and must suspend updates for an affected target while any contradiction is
  unresolved.
- **Nothing becomes actionable here.** The expectation layer only reads. It cannot set `actionable`.
  - Today, contradicted interpretations are kept from action only where the kernel's `MEANING_UNCORROBORATED` already
    applies.
  - The current and voltage of a contradicted sample are still served KNOWN and actionable. A LIMIT test pins this.
  - Closing the gap is B-F2-5.

## The declared expectation: real power within apparent power (version 1)

Module: `src/guppi/domains/electrical.py`. It is separate from the kernel (`src/guppi/kernel/`), from the generic contract and
engine (`src/guppi/expectations/`) and from the CW-3 adapter (`src/guppi/sources/`). It binds to resource *properties*, never
to an adapter.

**Statement.** For one sample of one single-phase feed, real power cannot exceed the product of RMS voltage and RMS current:
`P <= V x I + 25 W`.

**Bindings.** Same law, separate ids:

| Expectation id | lhs (W) | rhs (W) |
|---|---|---|
| `electrical.real_power_le_apparent_power.power_pct_of_nameplate` | `power_pct_of_nameplate [%] x nameplate_w [W, context] / 100` | `line_voltage_v [V] x current_a [A]` |
| `electrical.real_power_le_apparent_power.power_w` | `power_w [W]` | `line_voltage_v [V] x current_a [A]` |

**Sidedness:** `upper_bound`. It can detect only a real-power interpretation that is too **high** relative to `V x I`. A
reading that is too low (W to kW, a downward drift, an understated nameplate) passes by construction.

**Tolerance: 25 W**, one PWR count of the documented meaning (25 W per count in firmware 1.x; 1 % of NP when NP is 2500 W).

The tolerance must cover:
- PWR rounding: at most half a count. That is 12.5 W at 25 W per count, and NP/200 under the % binding.
- IC and VL quantisation: at most `V x 5 mA + I x 0.05 V + 5 mA x 0.05 V`, about 1.7 W at 240 V and 10 A.
- The synthetic ground truth's own rounding: its true power exceeds its true `V x I` by up to 0.875 W (frame 21). That is
  physically impossible; it comes from rounding, not from a modelled measurement error.

Some allowance is necessary: without one, idle controls false-alarm. On the fixture, any allowance of at least 11.8 W
suffices. That figure is the largest excess of a correct reading over `V x I`: 11.8 W in firmware 1.x, and 11.6 W in the
firmware 2.x controls. 25 W is the declared value.

**The % binding is declared for `0 < NP <= 2500 W`** (context range 1 to 2500 W). Above 2500 W, one count exceeds the
allowance, and correct idle readings at a power factor near 1 would false-alarm: at NP 6000 W a correct 30 W idle reading
is contradicted. A larger NP needs a new version with a tolerance that depends on NP.

**Assumptions** (recorded in every assessment):

| Code | Assumption | Basis | If false |
|---|---|---|---|
| `single_phase` | A two-wire single-phase load: VL is measured across the conductors whose current IC senses, so `\|P\| <= V_rms x I_rms` for any waveform (Cauchy-Schwarz) | Vendor section 1: one current leg, voltage at the line terminals | Depends on how PWR is produced. If the device computes PWR from the same sensed V and I (vendor 4.2), the bound holds by its own arithmetic, so wiring and phase errors **pass silently**. If P is measured otherwise, a wrong configuration can false-alarm. |
| `same_point_same_window` | P, V and I describe the same feed over the same averaging window | **Assumed.** Vendor section 4.2 says PWR is computed on the device "from the sensed current, voltage and phase angle", but it does not state the window. | A window mismatch could false-alarm at every compressor start or stop |
| `rms_quantities` | IC and VL are RMS values over that window | Vendor section 4.2 ("RMS") | The bound need not hold |
| `approved_scalings` | `current_a` is 10 mA per count and `line_voltage_v` is 0.1 V per count, as approved | Milestone A mapping and conformance | A changed IC or VL meaning is implicated as much as PWR |
| `nameplate_context` (% binding only) | The context is the NP value *programmed into the monitoring device*: the divisor of PWR's percentage, not the compressor's label rating | Operator-declared. In this experiment its only sources are the device's own NP claim (H frame 15, which the kernel keeps unauthorised because no independently measured frame carries NP) and the ground truth. | Vendor section 5: NP can change without any in-band signal, and the context has no validity interval. A declared NP above the device's setting can cause a contradiction; one below it can hide one. Both happened in the withheld cases (CX-05, CX-06). |
| `error_budget` | Rounding, quantisation and measurement error together stay within 25 W | Arithmetic above, plus the synthetic ground truth | Not established for real devices. A relative error of 1 % at 2500 VA and a power factor near 1 already exceeds it. At the fixture's running points (power factor about 0.85 and above) the margin is about 300 W. At idle it is small: the smallest margin of a correct reading is 13.2 W, about half the allowance. |

**Applicability.** Only where all of the following hold:
- the observed inputs are co-sampled;
- the assumptions above hold;
- the error budget holds.

A rule that works on this fixture is not universally valid. Every assessment names the assumptions it relied on.

**Explanations a CONTRADICTED outcome cannot tell apart:**
- real power overstated (for example, PWR's meaning changed);
- current understated;
- voltage understated;
- the declared nameplate context higher than the NP programmed in the device (% binding);
- an assumption (`single_phase`, `same_point_same_window`, `rms_quantities`, `error_budget`) does not hold.

## Test plan

| Criterion | Test |
|---|---|
| B-F2-1 | Over the unchanged regression fixture's world, the % binding flags exactly the 7 in-range silent-change samples. It flags none of the 34 controls: 24 CONSISTENT, and 10 UNEVALUABLE, because the kernel already holds those inputs invalid (`timestamp_ahead_of_receipt`). The 23 out-of-range samples are UNEVALUABLE (`input_invalid`, `value_out_of_range`). Every assessment is joined to its fixture sample by frame and sample age. |
| B-F2-1 provenance | Every CONTRADICTED assessment records the rule, version, digest, all three inputs with their provenance, the nameplate context, the assumptions, the uncertainties and the evaluation time. Each implicated observation is still in the ledger, in `explain`, and in its projection's buckets. |
| B-F2-1, kernel-independent | The same declared relation, as plain arithmetic over the fixture's own columns, flags 30 of 30 silent-change samples and 0 of 34 controls. The engine agrees with it on every evaluable sample. |
| B-F2-2 | After Milestone A's operator split (PWR is watts from frame 31), synthetic frames in which the device silently switches to kW are CONSISTENT under the `power_w` binding. Their standing is UNCORROBORATED, never CORROBORATED. The kernel still reports `MEANING_UNCORROBORATED`, and the projection is not actionable. |
| Bitemporal | At the knowledge time before the split, the 7 contradictions reproduce. After the split, the same bytes are CONSISTENT under watts, and UNEVALUABLE where PWR was left unauthorised. |
| Unevaluable is explicit | Missing, not co-sampled, invalid, ambiguous (input or subject), wrong-unit, missing-context and invalid-context inputs each give UNEVALUABLE with their reason, never CONSISTENT. |
| Evidence untouched | Ledger length, chain head, every projection and every observation row are identical before and after evaluation. |
| Reproducible | Assessment ids are identical across repeated runs and `rebuild_into` (test), and the whole suite passes under `PYTHONHASHSEED` 0, 1 and 2 (run). Each declared version is pinned to its digest. |
| Boundaries | The kernel imports nothing from `expectations` or `domains`. `expectations` imports no source, domain or property name. `domains` imports no adapter. The kernel diff since `14955bf` equals the committed patch (empty). |
| Withheld validation | Cases authored blind (below). Detection counts, false positives, false negatives, unevaluable cases and intrinsically unidentifiable cases are reported per category. |

## Withheld validation protocol

A separate agent authored the withheld cases. It had the vendor spec, the Milestone A test support and this declaration only;
it did not see the implementation. For each sample it records:
- the device frames, as fields, which the harness encodes with Milestone A's CRC-correct frame builder;
- the receipt times;
- the ground truth: true power, current, voltage and PWR meaning;
- the outcome the declared contract requires, worked out by hand from the declaration;
- whether the change is identifiable by this expectation at all.

The file's sha256 was committed before any case was run. The results below are from the first run. Any change made after
seeing them is listed with its reason.

## Results

**Reproduce:**
- `python3 tools/exp02_report.py` rebuilds the B-F2-1, B-F2-2 and withheld-validation tables below from the committed
  fixtures. It exits 0 only if all three hold, as its docstring defines.
- `python3 -m pytest -q -p no:cacheprovider` runs the tests.
- `python3 tools/mutation_check.py --only expectations: domains:` reproduces the mutation result.
- The review counts come from review workflows whose outputs are not committed.
- **On a clone from GitHub,** create the freeze tag first: `git tag evidence-kernel-freeze 2c65b46`. It was never pushed,
  and without it one Milestone A test skips. The CI in PR #3 does the same.

### B-F2-1: the silent change is found, and nothing else is flagged

| Fixture segment | PWR | Outcome | Samples |
|---|---|---|---|
| silent change | in range (the 7 idle samples) | **CONTRADICTED** | **7 of 7** |
| control | in range | CONSISTENT | 24 |
| control | in range | UNEVALUABLE (`input_invalid`: the kernel holds P, V and I invalid, `timestamp_ahead_of_receipt`, frames 22 and 25) | 10 |
| silent change | out of range | UNEVALUABLE (`input_invalid`: PWR already invalid, `value_out_of_range`) | 23 |

- **No control is flagged.** The 34 controls are two separate groups:
  - **24 evaluated controls:** all CONSISTENT; this is the false-positive test, and it gives 0 of 24;
  - **10 unevaluable controls:** neither flagged nor passed, because the kernel already held their inputs invalid.
- **Kernel-independent cross-check.** The same relation, as plain arithmetic over the fixture's own columns, flags 30 of 30
  silent-change samples and 0 of 34 controls. Wherever the engine could evaluate, it computed exactly the fixture's
  `documented_meaning_w` and `apparent_power_va`.
- **The 23 out-of-range samples** would also violate the relation. The kernel rejected them first, and the engine does not
  re-judge evidence the kernel holds invalid.
- **Extra controls.** All 88 firmware 1.x samples (25 W per count, both devices) are CONSISTENT. Three of them have
  receipt-bounded event times and carry `event_time_bounded`. The smallest margin is 13.2 W.
- **Each of the 7 contradictions** is a typed assessment. It records:
  - the expectation id, version 1 and digest;
  - all three inputs (P%, V, I) from one sample of one payload, each with raw seq, payload sha256, interpretation seq,
    mapping id and revision, adapter sha256, interpreted and reported value and unit, event-time interval and receipt time;
  - the nameplate context and its provenance;
  - the six assumption codes;
  - uncertainties `meaning_uncorroborated`, `internal_consistency_only`, `one_sided` and `context_assumed`;
  - the five explanations it cannot tell apart;
  - a negative margin;
  - the evaluation time and `upto_seq`.
- **Evidence is untouched.** The ledger, chain head, every projection, and every interpretation and observation row are
  identical before and after evaluation.
- **Standing.** P, V and I of each contradicted sample alike have standing CONTRADICTED. Nothing has standing CORROBORATED.

### B-F2-2: one-sided knowledge

After Milestone A's operator split (PWR is watts from frame 31), three synthetic frames re-send frames 30 to 32's readings with
PWR silently in kW and the same FV marker.

| | Value |
|---|---|
| kW samples | 15 (running 1779 to 1912 W true, read as 2 W; idle 40 to 44 W true, read as 0 W) |
| Outcome | **CONSISTENT, 15 of 15**: the interpretation is wrong by orders of magnitude and passes |
| Standing | **UNCORROBORATED, 15 of 15**, never CORROBORATED; `corroborates` false |
| Uncertainties | `one_sided`, `internal_consistency_only`, `meaning_uncorroborated` |
| Kernel projection of `power_w` | KNOWN 0 W, `meaning_uncorroborated`, **not actionable** |

**Bitemporal.** At the knowledge time before the split, the same assessment ids as in a world that never split are reproduced
(7 contradictions). After the split, the same bytes are judged by their new interpretation:
- frames up to 19 are CONSISTENT (documented meaning);
- frames 20 to 30 are UNEVALUABLE (PWR left unauthorised, `target_not_authorized`);
- frames from 31 are CONSISTENT (watts).

Nothing was edited, and the chain verifies.

### Unevaluable is explicit (implementer's own cases)

Each of the following gives UNEVALUABLE with its reason, never CONSISTENT. Each is a test in `test_expectation_engine.py`.

| Case | Reason |
|---|---|
| A missing current | `input_missing` |
| Current only in another sample of the payload | `input_not_co_sampled` |
| Current only in a separate payload with an overlapping receipt-bounded interval | `input_not_co_sampled` |
| Only older inputs available | `input_missing` |
| A voltage out of range | `input_invalid` |
| Two samples at the same instant | `input_ambiguous` |
| No nameplate | `context_missing` |
| A nameplate in kW, or a declared input in kV | `unit_mismatch` |

Other engine properties:
- The tolerance boundary is exact: 250 W against 225.0 V x 1.00 A + 25 W is CONSISTENT with margin 0. At 0.99 A it is
  CONTRADICTED by 2.25 W.
- Assessment ids are identical across separate worlds and after `rebuild_into` a fresh database.
- Reopened without the CW-3 adapter, the kernel restores derivations unverified. The assessments keep their outcomes and add
  `derivation_unverified`.

### Withheld validation

**Pre-registration.**
- **Authoring.** A separate agent authored 68 cases, with 168 PWR-bearing samples, blind to the implementation (see
  `tests/fixtures/exp02_withheld/AUTHORING.md`).
- **Hash first.** Their sha256 (`c23cc095...`) was committed in `9d78371` before any was run.
- **Harness.** The harness (`tests/exp02_support.py`, `a44e699`) was committed before the cases existed.
- **Changes after the first run.** All are disclosed here, and none changed an outcome:
  - `80ae03e` added the explanation of the one disagreement (IV-06, below). It changed the pass criterion of the report tool
    and the tests so that an investigated discrepancy is accepted. The pre-registered tool at `9d78371` exits 1 on IV-06.
  - `bfbc588` contains the review fixes. All 168 outcomes are unchanged.
  - `76fa79a` and later re-tabulate under owner decision 5. Only labels changed; every outcome is the same.

**Contract conformance.** 167 of 168 samples received exactly the outcome and reasons the author had worked out by hand from
the declaration. The one disagreement is explained below.

**Detection against ground truth.** Rows are samples; "wrong" means some meaning (of PWR, current, voltage or the nameplate
context) differs from what the mapping and context state. Two tabulations of the **same outcomes** follow.
- **The first, as first reported, is preserved unchanged.** Its per-sample record is
  `docs/experiments/02-withheld-first-run.json`, and a test checks that the current code reproduces every outcome and label
  in it.
- **The second follows owner decision 5.**

**1. As first reported (preserved):**

| Category | Rows | TP | FP | FP outside applicability | FN | FN unidentifiable by declaration | TN | Unevaluable (wrong / correct) |
|---|---|---|---|---|---|---|---|---|
| control | 20 | 0 | 0 | 0 | 0 | 0 | 20 | 0 / 0 |
| near_limit_correct | 10 | 0 | 0 | 1 | 0 | 0 | 9 | 0 / 0 |
| near_tolerance_violation | 18 | 7 | 0 | 2 | 0 | 4 | 4 | 1 / 0 |
| missing | 8 | 0 | 0 | 0 | 0 | 0 | 2 | 0 / 6 |
| stale | 17 | 0 | 0 | 0 | 0 | 0 | 11 | 1 / 5 |
| delayed | 19 | 0 | 0 | 0 | 0 | 0 | 15 | 0 / 4 |
| invalid | 29 | 0 | 0 | 0 | 0 | 0 | 4 | 8 / 11 (+6 with no assessment: quarantined frames, saturated PWR, IV-06) |
| non_overlapping | 7 | 0 | 0 | 0 | 0 | 0 | 0 | 0 / 7 |
| correlated_same_device | 14 | 3 | 0 | 0 | 0 | 11 | 0 | 0 / 0 |
| downward_drift | 14 | 0 | 0 | 0 | 0 | 14 | 0 | 0 / 0 |
| context | 12 | 1 | 0 | 0 | 0 | 1 | 4 | 1 / 5 |
| **all** | **168** | **11** | **0** | **3** | **0** | **30** | **69** | **11 / 38** |

**2. In scope, with known error-budget violations reported separately (owner decision 5).** The first tabulation treated
11 samples with a known measurement-error violation as ordinary applicable evidence:
- 4 were counted as true negatives;
- 7 calibration drifts were counted as misses that the declaration cannot see.

Here they get their own rows. The rule is mechanical, applied to the pre-registered truth alone (`known_violation` in
`tests/exp02_support.py`). A sample is a known `error_budget` violation if either:
- the truth states a device measurement error above 25 W, in either direction (the generator writes this, with both values,
  whenever it injects one); or
- every meaning is right, yet the author places the sample outside the declared applicability.

| | Contradicted | Consistent | No assessment | Samples |
|---|---|---|---|---|
| **Known `error_budget` violations** | 3 (NL-04@24, NT-04@24, NT-07@0) | 11 (NL-04@0, NL-05@0, NT-04@48, NT-05@0; DD-02 x5, DD-04 x2) | 1 (IV-09, saturated PWR) | 15 |

| In scope (all other samples) | TP | FP | FN | FN unidentifiable by declaration | TN | Unevaluable (wrong / correct) | No assessment |
|---|---|---|---|---|---|---|---|
| **all** | **11** | **0** | **0** | **23** | **65** | **11 / 38** | 5 |

`python3 tools/exp02_report.py` prints the per-category version.

**19 samples break a declared *meaning* assumption** (`approved_scalings` or `nameplate_context`): a changed current scaling,
or a nameplate the device has but the context does not. They are annotated, and they stay in the detection counts (6 TP, 13
unidentifiable), because finding a wrong meaning is what the expectation is for.

**In scope, the check produced 0 false positives and 0 false negatives it could see.** What it missed, and what it flagged
outside its declared applicability, was all declared in advance. Those cases are as important as the hits:

- **The known error-budget violations, 14 assessed.** None counts as a false positive, a true negative or a miss.
  - **Upward errors (7).** Device measurement errors of 35 to 56 W high. NT-05@0 is the exception: 15 W, which with rounding
    makes 26 W in total.
    - 3 are CONTRADICTED, all at a power factor near 1: this is the declared limit of an absolute 25 W allowance.
    - 2 pass because a power factor of 0.85 to 0.86 leaves about 300 W of margin (NL-04@0, NL-05@0).
    - 2 pass exactly at the bound, with margin 0 (NT-04@48, NT-05@0).
  - **Downward calibration drifts (7).** DD-02 and DD-04 read 38 to 324 W low. An upper bound cannot see them, and they pass
    with 380 to 580 W of margin.
- **23 in-scope misses that the declaration cannot see by construction:**
  - **7 downward changes of meaning:** W to kW (DD-01, the B-F2-2 case again), and kW read as % (DD-03);
  - **6 common-mode faults that scale both sides:** a current-sensor ratio error, x0.8 or x1.25 (CX-01, CX-02); and current
    and PWR changing meaning together (CX-04);
  - **2 silent changes masked** by a simultaneous change of the current's meaning (CX-07);
  - **2 with a nameplate re-programmed *higher*** on the device than the context says (CX-06);
  - **6 upward faults that stay within the bound:**
    - PWR silently reporting *apparent* power (NT-06, 2 samples);
    - three exact-boundary samples at margin 0 (NT-01@24 and CN-05@24, a device NP lower than the context; NT-03@24, a 2 W
      standby reading at a power factor of 0.08);
    - the idle sample of CX-03, where only the current's meaning changed (margin 6.5 W).
- **Detection is not diagnosis, shown by the data:**
  - **CX-03's running sample is CONTRADICTED although PWR is right.** Only the current changed meaning. The assessment
    implicates all three inputs and lists "current understated" among the explanations it cannot tell apart. A rule that
    blamed PWR would have been wrong.
  - **CX-05 is CONTRADICTED because the declared nameplate is wrong.** The device's nameplate was re-programmed lower. "The
    declared nameplate context higher than the NP programmed in the device" is listed.
- **11 wrong samples were unevaluable.** Without valid co-sampled inputs nothing can be detected. ST-04 is the instructive
  one: a silent-change sample arrives without current and voltage. Pairing it with the previous frame's values would have
  "detected" the change. The engine refuses, by the declared alignment rule.

**The one disagreement (IV-06):**
- The author expected `input_invalid` for PWR from a device nobody registered.
- The harness applies the expectation to the two registered compressors only, so no assessment exists.
- Applied to that device's resource, the engine gives exactly `input_invalid` (`target_not_authorized`). A test checks this.

It is a scope choice, now stated in the contract: **an assessment exists only for a resource an expectation is applied to.**
Evidence about other resources stays the kernel's (invalid, or quarantined). The harness's evaluation code was not changed
after the run. Its pass criterion was changed, to accept this one investigated discrepancy (`80ae03e`; see "Changes after the
first run").

### Internal adversarial review, and the amendments it caused

**Who reviewed.** Four reviewers worked independently, each with one lens:
- fidelity to your requirements;
- attacks on the engine with hand-built frames;
- physics and metrology;
- test teeth: 66 hand-written mutants.

A skeptic then re-ran every finding.

**Findings.** 42 in total: 3 major, 20 minor, 17 nits, 2 refuted. None was a blocker. B-F2-1 and B-F2-2 held under every
attack, and every mutant on the detection path was killed.

**Fixed in code** (`bfbc588`):

| Finding | Fix |
|---|---|
| **A second reading of the subject for the same sample** (major, found twice). A PWR-only record at the instant of a full one borrowed that record's V and I, and could pass while the sample was ambiguous. | The subject's own co-sampled readings are counted. More than one gives `input_ambiguous`. |
| **The fixed 25 W allowance under any nameplate** (major). At NP 6000 W a correct idle reading was contradicted. | The % binding is declared for NP from 1 to 2500 W, and the engine enforces the range (`context_invalid`). |
| **Unvalidated context.** 0 W or a negative NP fabricated a pass; a float broke exact arithmetic; None or text crashed. | A context must be an exact number in range, or the assessment is `context_invalid`. |
| **Duplicate records shared one identity.** | Each observation carries its claim ordinal, so standings and ids stay distinct. |
| **Smaller defects.** | An evaluation time before the evidence's receipt is refused. For undeclared targets, only each raw's latest interpretation is kept. Declarations refuse two inputs bound to one property, and inexact coefficients. |
| **Untested guards.** | New tests cover: one payload never corroborating, even under a two-sided relation; a revoked meaning; uncertainty carried from non-subject inputs; standing precedence; overlap edges; identity fields; the canonical record; knowledge-time clamping; recorded mapping revisions 2 to 4; literal assumption and explanation lists; and a LIMIT test pinning that contradicted current and voltage stay actionable in the kernel (B-F2-5). |

**Corrected in this document:**
- assumption bases: the averaging window is assumed, not stated by the vendor;
- the `single_phase` consequence;
- the nameplate's meaning: it is the device's programmed NP;
- the allowance rationale: at least 11.8 W suffices; the ground-truth excess is rounding;
- the idle margin, which is small, not large;
- the reproducibility claim, which also depends on context and verification state;
- the wording of UNCORROBORATED.

**Refuted:**
- "Withheld results are claimed but not committed": they were committed after the review started.
- "Staleness is not handled": per sample, a stale partner is never paired, which gives `input_missing`.

**Declaration version 1 was amended once, before first review.**
- First-run digests: `13487524...` (% binding) and `e658092f...` (W binding).
- Amended digests: `f0de905d...` and `8335d156...`.
- A test now pins each version to its digest. From this PR on, any change is a new version.

**The withheld cases, run again after the amendments:** 168 of 168 outcomes and reason codes are identical to the first run,
including IV-06. Why the amendments changed no outcome:
- every case's nameplate is at most 2500 W;
- no case has a PWR-only duplicate record.

In IV-10 and IV-11 the subject is now also listed as ambiguous. The set of reason codes compared stays
`{input_ambiguous}`. The first-run record (`docs/experiments/02-withheld-first-run.json`) was produced under the first-run
declaration digests (`13487524...`, `e658092f...`).

### Final independent verification (before final review)

**Who verified.** Five agents:
- one reproduced every number from a fresh clone, using only the documented commands;
- one audited the experiment discipline (fixtures, pre-registration, the first-run record, scope);
- one attacked the commits made after the first review;
- one reviewed the CI workflow;
- a skeptic re-ran every finding.

**Findings.** 41 in total: 0 blockers, and 2 refuted. All the numbers above were reproduced. They included one real
inconsistency: the calibration drifts were counted as in-scope misses, while upward measurement errors were reported
separately.

**Fixed in this PR:**
- that inconsistency;
- the reserved CORROBORATED can no longer be reached by passing a value outside the declared vocabularies;
- a context's provenance must be stated (`context_invalid` otherwise);
- the no-kernel-change test now fails when `git diff` fails, instead of passing on its empty output;
- the report tool now checks evaluated and unevaluable controls separately, and compares first-run labels as well as
  outcomes;
- the wording above (error ranges, the breakdown of misses, CX-03, the changes after the first run, how to reproduce).

**Fixed in PR #3:** see its description.

**Recorded as limits below:** undeclared targets; small nameplates; same-age split samples.

### Verification

| Check | Result |
|---|---|
| Tests | **968 passed**, 0 skipped (with the local freeze tag). The same under `PYTHONHASHSEED` 0, 1 and 2. pyflakes clean. Milestone A's 902 tests unchanged. |
| Expectation tests | `tests/expectations`: B-F2-1 and B-F2-2 (10), engine (40), boundaries (8), withheld (8) |
| Mutation (Experiment 02 catalogue) | 26 mutants (E01–E26) of the expectation contract, engine, evidence reader and declaration, re-run on the final code: **26 of 26 killed**, 0 survived. E24 is first caught by the digest pin and is also killed by four behavioural tests with the pin test removed. Run: `python3 tools/mutation_check.py --only expectations: domains:`. Milestone A's 183 mutants (172 of the kernel, 11 of the CW-3 adapter) were not re-run, because neither changed. |
| Kernel | `git diff 14955bf -- src/guppi/kernel` is empty, and so is the committed patch. **No central change.** |
| Regression fixture | Unchanged; B-F2-6 (`test_F2_regression_fixture_for_the_silent_PWR_change_is_unchanged`) passes |
| Report tool | `python3 tools/exp02_report.py` exits 0 |

## What this slice does not show (limits)

- **Same-device consistency is not corroboration.** Nothing here can establish that a meaning is right. B-F2-3 needs an
  independent source and a two-sided relation.
- **Upward changes that stay under `V x I` pass.** A device reporting apparent power instead of real power is the cleanest
  example. So does anything that lowers the reading or scales both sides.
- **The allowance is absolute.**
  - It is right for this synthetic device's operating points.
  - It is wrong where relative measurement error at a power factor near 1 can exceed 25 W. The withheld samples with a known
    error-budget violation show this, and they are reported separately.
  - A real deployment needs a declared accuracy class and a relative term. That would be a new expectation version.
- **The nameplate is an operator-declared context.**
  - The kernel keeps the device's own NP claim unauthorised.
  - A silently changed NP can cause a contradiction or hide one; both happened in the withheld cases.
- **A sample without a subject gets no assessment.** A missing PWR, or a saturated PWR=255, which the adapter withholds,
  produces no assessment. A saturated reading is a lower bound and could in principle be checked against an upper-bound law.
  Flagging absent evidence is the job of a later missing-event expectation.
- **The device's own arithmetic limits what can be seen.** If PWR is computed on the device from the same sensed V and I,
  then `P <= V x I` holds by construction, whatever the wiring. The check then detects inconsistent *interpretations*
  (scalings, meanings, context), not physical faults. Wiring and phase errors pass silently.
- **Assessments are per sample and are not persisted.** No "when did it start" summary exists yet (B-F2-4). A contradiction
  does not change the kernel's `actionable` flag. The silent-change samples are non-actionable only because Milestone A
  marks PWR `requires_corroboration`. A field without that mark that is contradicted would still be actionable today
  (B-F2-5).
- **Undeclared targets.** For a device nobody registered, the kernel cannot say which interpretations are current or
  revoked, so the reader keeps each raw's latest one. Every such observation is invalid (`target_not_authorized`), so these
  assessments are always UNEVALUABLE. They are never a pass.
- **Small nameplates.** The % binding's context range starts at 1 W, which only excludes non-physical values. Below about
  10 W the bound can never be violated, so a pass there carries no information. A later version should declare a plausible
  lower bound.
- **Same-age split samples.** Two sample items with the same age in one payload, one carrying PWR and the other only V and
  I, are paired. Under the declared alignment they are the same sample: same payload, identical event time, one reading of
  each input. Only more than one reading of an input makes a sample ambiguous.
- **Scope.** The withheld cases were authored by another instance of the same model family, from the same declaration.
  Blind authoring removes tuning to the data, but not shared blind spots in reading the contract.

## Central-change ledger (Experiment 02)

| # | Commit | Kernel change | Why the existing interfaces were insufficient |
|---|---|---|---|
| none | | | |

The kernel diff since the Milestone B baseline (`git diff 14955bf -- src/guppi/kernel`) is committed as
`docs/experiments/02-kernel-diff-since-milestone-a.patch` and kept equal by a test. It is empty.

## Repository maintenance: CI (not part of this experiment)

`main` had **no GitHub Actions CI**, so every number here comes from local runs. Owner decision 4 approved a separate, minimal
maintenance PR ([bnjmnsmith6/guppi#3](https://github.com/bnjmnsmith6/guppi/pull/3)), kept out of this experiment. It adds only `.github/workflows/tests.yml`, which:
- runs on `ubuntu-latest` with Python 3.11;
- uses `actions/checkout` with `fetch-depth: 0`, because the kernel-diff tests compare against `2c65b46` and `14955bf`;
- installs `pytest` and `pyflakes`;
- runs `pyflakes src tests tools`, then `python3 -m pytest -q -p no:cacheprovider`;
- has read-only permissions (`contents: read`), no secrets and no credentials.

## Next slices

Each step stops for review.

1. **B-F2-5: the eligibility gate (approved, owner decision 2).** *Built in PR #4 after this one was merged, and complete as a
   synthetic research slice (merged 2026-10-04); see
   `02-eligibility-gate.md`, which records the owner's refined invariants (2026-10-04) and how each is met. There, "the same
   evaluation context" is implemented as the same horizon, declaration and declared context: at a fixed horizon an assessment's
   content does not depend on its evaluation time, and requiring equal times made the limit case untestable. Rule-9 lifts are
   denied unconditionally (decision 10).* The specification as first recorded:
   - **Form.** A pure, read-only function outside the kernel over one projection and the assessments of the observations it
     rests on.
   - **Monotonic.** `eligible` can be true only if the kernel's `actionable` is true.
   - **Denies on:**
     - a relevant unresolved contradiction;
     - a missing or unevaluable required assessment;
     - an interpretation that still requires corroboration.
   - **Never on unrelated resources.** An anomaly on one target never denies another.
   - **Same horizon.** The projection and its assessments must share the knowledge horizon (`upto_seq`) and evaluation time.
     A stale or mismatched assessment is not current evidence.
   - **Typed output.** It returns typed reasons and provenance for each decision. It is a research signal with no consumer.
   - **Tests:**
     - the contradicted-current-and-voltage LIMIT case;
     - a property test that it never turns a kernel denial into permission.
2. **B-F2-3: independent corroboration (owner decision 3).**
   - It stays outside the kernel.
   - Corroboration may improve Standing only. It never lifts `actionable = false` through the gate.
   - Not implemented. The proposal is delivered for review outside this PR, which stays limited to B-F2-1 and B-F2-2. It
     covers the independent-source requirements and, separately, the eventual authorization-boundary decision.

   **Open question for the B-F2-5 review, found while writing that proposal:**
   - Milestone A's projection rule 9 already lets an agreeing source *without* the corroboration mark, on the same
     (resource, property), remove `meaning_uncorroborated` and make the answer actionable. That source's independence is
     only a different `source_id`.
   - To deny "interpretations that still require corroboration", the gate would therefore read the mark on each supporting
     observation, not only on the projection.
   - Whether rule-9 lifts are denied unconditionally is put to you as decision 10 of the proposal.
3. **B-F2-4: change-point bracket and a proposed split.**
   - Per (expectation, resource, mapping revision), order assessments by receipt time.
   - Report the bracket: the last CONSISTENT and the first CONTRADICTED receipt.
   - Emit a typed, unapplied *proposal* of the mapping split that Milestone A's operator applied by hand: the documented
     meaning up to the bracket, PWR unauthorised inside it, and the gap left explicitly unknown.
   - Test that applying the proposal by hand reproduces Milestone A's split, and that nothing applies it automatically.
   - Decide here whether assessments must be persisted to survive mapping supersession, or whether `upto_seq` is enough.
4. **B-F2-6** already exists (`test_F2_regression_fixture_for_the_silent_PWR_change_is_unchanged`). This slice keeps it
   green, with the fixture unchanged.
5. **The broader contract, in order:**
   - a **threshold** and a **deadline / missing-event** expectation: the first kinds that assess the *absence* of evidence;
   - a **conflict** assessment that wraps the kernel's DISPUTED without re-deciding it;
   - then the two statistical engines behind the same `Assessment` type:
     - a robust **contextual baseline** (median and MAD per declared context, for example compressor state), with learning
       frozen for any target that has a CONTRADICTED standing;
     - a **change-point** engine (CUSUM, or a Bayesian online change point).

   Both statistical engines would be judged on a labelled synthetic anomaly suite, reporting confusion statistics (the
   research gate M1 asks for at least 27 of 30). Whether to depend on `ruptures` or PyOD, or stay standard-library-only, is
   your call. I would start standard-library-only.

