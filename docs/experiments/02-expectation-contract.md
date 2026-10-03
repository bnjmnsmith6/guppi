# Experiment 02: the expectation contract (Milestone B)

**Status: first slice (B-F2-1, B-F2-2), stopped for review.** Synthetic data only. Nothing here talks to a device, a live
integration or a language model, and nothing here can cause an action.

Milestone A (`main` at `14955bf`, report `docs/experiments/01-evidence-contract.md`) is the baseline: an experimental evidence
contract, not a production-certified system.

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
public read interface (`project`, `explain`). It can find the silent in-range PWR change that Milestone A admitted, which no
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
| `UNEVALUABLE` | The relation could not be evaluated. This is not a pass and not a failure. It always carries a reason: `input_missing`, `input_not_co_sampled`, `input_invalid`, `input_ambiguous`, `unit_mismatch` or `context_missing`. |

**Standing:** what all assessments together say about one observation's interpretation. Every input counts, not only the
subject.

| Standing | Meaning |
|---|---|
| `CONTRADICTED` | At least one evaluable assessment that includes it is CONTRADICTED. This is an unresolved anomaly. |
| `UNCORROBORATED` | Not contradicted. At least one assessment is CONSISTENT, but none can corroborate: each is one-sided, or all of its inputs come from one payload. This is the repository's term (`MEANING_UNCORROBORATED`): nothing independent confirms what the value physically means. |
| `UNEVALUABLE` | No assessment that includes it could be evaluated. |
| `CORROBORATED` | Reserved. It requires a CONSISTENT outcome of a **two-sided** relation between **independent** sources (B-F2-3). Nothing in this slice can produce it, by construction. |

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
  - *Context inputs* are declared parameters of one resource, each with a value, unit and provenance. Using one is recorded
    as uncertainty `context_assumed`, because a parameter is an assumption, not evidence.
- **Alignment.** `co_sampled`: every observed input must come from the subject's source, resource, raw payload and current
  interpretation, with an *identical* event-time interval. Nothing else is paired. In particular:
  - nothing from another payload;
  - nothing merely overlapping in time;
  - nothing older.
- **Independence.** `same_payload`: the inputs share one source. Agreement among them establishes internal consistency only,
  so a common-mode failure can pass unseen. Every evaluable assessment carries uncertainty `internal_consistency_only`.

### An assessment

Each assessment is a frozen, typed record. It holds:
- the expectation (id, version, digest);
- the subject and every input, each with its full provenance:
  - raw seq and payload sha256;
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
declaration, evaluation time and `upto_seq` give the same id, also after `rebuild_into` a fresh database.

Assessments are **derived, like projections**. They are computed on demand and are never authoritative; the ledger is. In this
slice they are not persisted, so contradicted evidence stays exactly where it was: in the ledger, in `explain`, and in every
projection's buckets. Whether to persist them is a decision for B-F2-4.

### Rules that bind every later engine

- **Unevaluable is explicit.** Missing, stale, invalid, temporally incompatible or ambiguous input gives UNEVALUABLE with a
  reason. It never gives a pass.
- **Assessments are about a sample, not about now.** An assessment covers its subject's event-time interval. Staleness is a
  property of using it for a present decision. An old CONSISTENT assessment says nothing about the current state.
- **Freeze learning during unresolved anomalies.** No baseline learns in this slice. Any later learning engine must exclude
  observations whose standing is CONTRADICTED, and must suspend updates for an affected target while any contradiction is
  unresolved.
- **Nothing becomes actionable here.** The expectation layer only reads. It cannot set `actionable`. Today, contradicted
  interpretations are kept from action only where the kernel's `MEANING_UNCORROBORATED` already applies. Closing that gap in
  general is B-F2-5.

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

**Tolerance: 25 W**, one PWR count of the documented meaning (1 % of a 2500 W nameplate, or 25 W per count in firmware 1.x).

The tolerance must cover:
- PWR rounding: at most half a count, 12.5 W;
- IC and VL quantisation: at most `V x 5 mA + I x 0.05 V + 5 mA x 0.05 V`, about 1.7 W at 240 V and 10 A;
- measurement disagreement: in the synthetic ground truth, true power exceeds true `V x I` by up to 0.875 W (frame 21).

Milestone A already showed that one count is necessary (without it, idle controls false-alarm) and sufficient on the fixture.

**Assumptions** (recorded in every assessment):

| Code | Assumption | Basis | If false |
|---|---|---|---|
| `single_phase` | The feed is single-phase, so `\|P\| <= V_rms x I_rms` for any waveform (Cauchy-Schwarz) | Vendor section 1: one current leg, voltage at the line terminals | A three-phase feed needs a different bound; this one would false-alarm |
| `same_point_same_window` | P, V and I are measured at the same feed over the same averaging window | Vendor section 4.2: PWR is computed on the device from the sensed current and voltage of the sample | The bound need not hold |
| `rms_quantities` | IC and VL are true RMS values | Vendor section 4.2 | The bound need not hold |
| `approved_scalings` | `current_a` is 10 mA per count and `line_voltage_v` is 0.1 V per count, as approved | Milestone A mapping and conformance | A changed IC or VL meaning is implicated as much as PWR |
| `nameplate_context` (% binding only) | NP is the declared commissioning value | Operator-declared; the device's own NP claim (H frame 15) is kept unauthorised by the kernel, because no independently measured frame carries NP | Vendor section 5: NP can change without any in-band signal; an NP set too high can cause a contradiction, and one set too low can hide one |
| `error_budget` | Rounding, quantisation and measurement error together stay within 25 W | Arithmetic above, plus the synthetic ground truth | Not established for real devices. A relative error of 1 % at 2500 VA and a power factor near 1 already exceeds it. At the fixture's operating points (running PF at least 0.85, idle about 40 VA) the margin is large. |

**Applicability.** Only where all of the following hold:
- the observed inputs are co-sampled;
- the assumptions above hold;
- the error budget holds.

A rule that works on this fixture is not universally valid. Every assessment names the assumptions it relied on.

**Explanations a CONTRADICTED outcome cannot tell apart:**
- real power overstated (for example, PWR's meaning changed);
- current understated;
- voltage understated;
- the nameplate context too high (% binding);
- an assumption (`single_phase`, `same_point_same_window`, `rms_quantities`, `error_budget`) does not hold.

## Test plan

| Criterion | Test |
|---|---|
| B-F2-1 | Over the unchanged regression fixture's world, the % binding flags exactly the 7 in-range silent-change samples. It flags none of the 34 controls: 24 CONSISTENT, and 10 UNEVALUABLE, because the kernel already holds those inputs invalid (`timestamp_ahead_of_receipt`). The 23 out-of-range samples are UNEVALUABLE (`input_invalid`, `value_out_of_range`). Every assessment is joined to its fixture sample by frame and sample age. |
| B-F2-1 provenance | Every CONTRADICTED assessment records the rule, version, digest, all three inputs with their provenance, the nameplate context, the assumptions, the uncertainties and the evaluation time. Each implicated observation is still in the ledger, in `explain`, and in its projection's buckets. |
| B-F2-1, kernel-independent | The same declared relation, as plain arithmetic over the fixture's own columns, flags 30 of 30 silent-change samples and 0 of 34 controls. The engine agrees with it on every evaluable sample. |
| B-F2-2 | After Milestone A's operator split (PWR is watts from frame 31), synthetic frames in which the device silently switches to kW are CONSISTENT under the `power_w` binding. Their standing is UNCORROBORATED, never CORROBORATED. The kernel still reports `MEANING_UNCORROBORATED`, and the projection is not actionable. |
| Bitemporal | At the knowledge time before the split, the 7 contradictions reproduce. After the split, the same bytes are CONSISTENT under watts, and UNEVALUABLE where PWR was left unauthorised. |
| Unevaluable is explicit | Missing, not co-sampled, invalid, ambiguous, wrong-unit and missing-context inputs each give UNEVALUABLE with their reason, never CONSISTENT. |
| Evidence untouched | Ledger length, chain head, every projection and every observation row are identical before and after evaluation. |
| Reproducible | Assessment ids are identical across repeated runs, hash seeds, and `rebuild_into`. |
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

*(Filled in from the actual run; see below.)*

## Central-change ledger (Experiment 02)

| # | Commit | Kernel change | Why the existing interfaces were insufficient |
|---|---|---|---|
| none | | | |

The kernel diff since the Milestone B baseline (`git diff 14955bf -- src/guppi/kernel`) is committed as
`docs/experiments/02-kernel-diff-since-milestone-a.patch` and kept equal by a test. It is empty.
