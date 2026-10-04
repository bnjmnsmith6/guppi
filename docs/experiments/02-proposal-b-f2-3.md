# B-F2-3 proposal: independent corroboration (not implemented)

> **Decisions recorded since this proposal was delivered (owner, 2026-10-04).** The text below is unchanged.
> - **Decision 1 (placement):** committed here, with the B-F2-5 draft PR, because B-F2-5 depends on its invariants G-1 and G-2.
> - **Decision 10 (rule 9):** B-F2-5 denies rule-9 lifts unconditionally, and carries the G-1 and G-2 property tests.
> - Everything else remains a proposal. Nothing in B-F2-3 is implemented, and independent corroboration needs separate approval.

## 1. Status and binding decisions

**Status.** This is a proposal only. Nothing is implemented, and all data are synthetic. Implementation needs approval and comes
after B-F2-5.

**Placement.** This proposal is delivered for review **outside PR #2**, which stays limited to B-F2-1 and B-F2-2 (owner
decision 5). Where it is committed is decision 1 below.

**Terms used here:**

| Term | Meaning |
|---|---|
| Outcome, Standing | The two levels of the expectation contract (`docs/experiments/02-expectation-contract.md`). An Outcome is the verdict of one assessment; a Standing summarises all assessments of one observation. |
| `upto_seq` | The knowledge horizon: the ledger sequence number up to which evidence is considered |
| mark, `MEANING_UNCORROBORATED` | Milestone A's `requires_corroboration` declaration on a mapping target, and the uncertainty code it puts on observations |
| Rule 9 | Milestone A's projection rule (`src/guppi/kernel/project.py`): a KNOWN answer drops `MEANING_UNCORROBORATED` when any agreeing source without the mark supports it |
| P2, P5 | Milestone A's pre-registered expectations: a `source_id` is a claimed identity (P2); approvals and conformance cases are author-supplied and unauthenticated (P5) |
| FW-1, FW-4 to FW-7, FW-9 | Milestone A's scoped future work: the numeric invalid-report rule; append-only resource revisions; verified mapping-validity bounds; authenticated ingestion; immutable adapter deployment; a validated CW-3 delivery bound |
| `T` | The two-sided tolerance of the cross-source relation (A.2) |
| `s_min` | The smallest rescaling of the subject that must be detectable for agreement to count as corroboration (A.2, "Discrimination") |
| δ, ε | In a separation case: the minimum response of the perturbed source, and the maximum response allowed in the other |
| (decision n) | Item n of section 4 |

**Bound by owner decisions 1, 3 and 5** (Experiment 02 numbering; see the report's "Owner's review decisions"). CONSISTENT is not proof of meaning, and CORROBORATED is reserved for this contract. Corroboration stays outside the kernel and may improve Standing only. It never lifts `actionable = false`, whether through the B-F2-5 gate or any other way. Unevaluable controls and known assumption violations are reported separately.

**Amended criterion** (replaces "corroborates PWR (actionable)"). Take a separately registered meter on the same compressor feed, whose independence is established at `upto_seq`. If it agrees within a declared two-sided tolerance, the subject sample's Standing may become CORROBORATED. If it disagrees, the implicated samples' Standing becomes CONTRADICTED. Neither outcome changes `actionable` or any B-F2-5 output.

## 2. Part A: independent-source requirements

### A.1 Independence

Independence is **established, not declared**. The engine works it out for each assessment from provenance read through `explain`, at that assessment's `upto_seq`. A versioned `IndependenceDeclaration`, whose digest goes into each assessment, can lower the level but never raise it. Checks can only refuse. FW-6 would authenticate where data came from; it would not make the two sources' errors independent.

| # | Requirement | Fails as |
|---|---|---|
| R-1 | A different `source_id` (its separate `source_registered` event is only a sanity check) | `same_source` |
| R-2 | Its own mapping revision, in force at `upto_seq` (the engine filters approvals by seq, which `explain` does not do); derivations verified; adapter classes and module hashes disjoint (different configuration alone is not enough) | `adapter_shared`, `approval_not_in_force`, `derivation_unverified` |
| R-3 | Refusal only: retained conformance cases, checked against the approval's `cases_sha256`, are not the partner's payloads and do not expect the partner's readings at the case times | `circular_calibration` |
| R-4 | Separate current sensor and separate voltage sense, each shown by an in-force separation case | `shared_element:<name>` |
| R-5 | Distinct payload hashes. No input is a conformance or separation sample. Values are not a constant multiple of the partner's (allowing for rounding) within a declared lag. Times are not copied or at a constant offset. Judged on k of the n aligned pairs ending at the subject (fewer than n: `undetermined`), with a stated false-positive rate, including at equal resolutions | `payload_shared`, `calibration_sample`, `values_derived`, `times_derived` |

**Separation cases** are content-addressed files kept outside the ledger, hash-committed before evaluation. Two reasons:
- a new ledger kind would be a central change;
- if ingested, the test perturbations would read as real `current_a`.

How a case works:
- **Reciprocal.** Perturbing one source's element must move that source by at least δ and the other by at most ε. Then the same is done the other way round, so a frozen partner fails. The perturbation must move the matching properties: a CT moves current and power, not voltage.
- **Long enough.** Each perturbation lasts longer than every averaging window plus latency.
- **One case per element.** Any failing case gives `shared_lineage`.
- **Validity ends** at a restart, a firmware change, a mapping revision or a declared maximum age.

**Levels**, weakest first. The weakest level that applies wins, and only `evidenced` can corroborate.

| Level | When |
|---|---|
| `same_payload` | Existing level: the inputs share one payload |
| `same_source` | R-1 fails |
| `shared_lineage` | Any of R-2 to R-5 fails |
| `undetermined` | Evidence a check needs does not verify at `upto_seq` |
| `asserted` | A perturbable element has no in-force case |
| `evidenced` | All checks pass, and every other element is an accepted common mode |

**Accepted common modes** are declared with a rationale for each, included in the digest, and listed on every corroborating assessment:
- firmware, data path and device identity;
- calibration lineage (case provenance is free text);
- adapter helper modules (until FW-7);
- rewiring while a case is still valid;
- a shared environment;
- chance agreement within `s_min`;
- one actor using two names (P5);
- forgery (FW-6).

A shared time source does not harm alignment. The real timing risks, independent clock offsets and copied timestamps, are checked. **A residual that is known to have occurred withholds corroboration and is reported.** For example, matching approval actor strings give `same_actor`.

### A.2 The relation

- **Meter target.** The meter writes its own property, `meter_power_w`, on the compressor resource, in a new world (a registered resource cannot gain a property, FW-4). It is marked `requires_corroboration` as defence in depth. If it wrote the CW-3's `power_w` instead, three things would go wrong:
  - the kernel would show DISPUTED answers, because that property's tolerance is 0 W;
  - every meter reading would get an UNEVALUABLE v1 W-binding assessment;
  - if unmarked, it would trigger rule-9 lifts.
- **Binding constraint.** No B-F2-3 source writes an unmarked target on any (resource, property) that the CW-3 writes.
- **Bindings** (version 1): `P_pct × NP / 100 = P_ref` and `P_w = P_ref`. CONTRADICTED iff `|lhs − rhs| > T`, in exact arithmetic.
- **Contract changes.** These are in the expectation layer, apply to new ids only, and enter the digest:
  - inputs bound by role and source;
  - `within_window(max_skew)` alignment;
  - a tolerance model;
  - a `required_independence` field.

  `corroborates` becomes a whitelist, and `internal_consistency_only` follows the established level, not the declared one. Empty new fields are omitted, so v1 assessment ids still reproduce; one of them is pinned by a test.
- **Assumptions:**
  - `same_measurand`: the compressor feed, not the whole outdoor unit;
  - `same_quantity_definition`: PWR is computed from V, I and phase angle, while a revenue meter measures total active power, and the two differ under distortion;
  - `load_constancy`, `clock_offset_bounds`, `subject_accuracy`, `reference_accuracy`, `reference_meaning` and `nameplate_context`.
- **One error model per instrument**, pinned in the evaluation context. At 2 % CW-3 accuracy, B-F2-1 v1's 25 W budget does not hold at running load (decision 7). Precedence applies only within each expectation's declared applicability.
- **NP context.** Its digest must be committed before the reference readings arrived, and it carries a validity interval. A device NP claim inside that interval that differs from it withholds corroboration and is reported. Like Experiment 02's meaning-assumption cases, it stays in the detection counts. Agreement bounds NP only to within `s_min`.

**Tolerance.** `T` is a worst-case sum, and every term is recorded. Relative terms use the reference reading, so a faulty high subject reading cannot widen `T`. `T` is fixed per pair, including under rescaling.

| Term | At NP 2500 W and 1800 W |
|---|---|
| CW-3 rounding, NP/200 (0.5 W in the W binding) | 12.5 W |
| CW-3 accuracy, assumed (datasheet DS-CW3-07 is not available) | 2 %: 36 W |
| Meter (60 s means, 1 W resolution): half its resolution plus class 0.5 | 9.5 W |
| `load_constancy` | 1 %: 18 W |
| **T** | **76 W (4.2 %)** |

**Discrimination.** Agreement corroborates only if two kinds of wrong reading would have been CONTRADICTED on the same bytes, at the same `T`:
- every rescaling `k × lhs` with `|k − 1| ≥ s_min`;
- every alternative meaning: each CW-3 mapping revision, plus the declared alternatives.

Otherwise the assessment carries `not_discriminating`. At `s_min` = 10 %, only samples above about 200 W can qualify. Alternatives that give the same watts are listed as not excluded; for example, 25 W per count equals 1 % of 2500 W.

### A.3 Alignment and applicability

- **Pairing is by event time only.** Each interval is widened by its declared averaging window (including how the window is anchored) and, for a device clock, by `clock_offset_max`. A pair is aligned iff the worst-case span is at most `max_skew`.
- **UNEVALUABLE** unless exactly one live reference reading falls in the span and the `state` guard is aligned and valid (codes in T-8). An older reading is never borrowed, and no meter spread input is used.
- **No corroboration on receipt-bounded pairs** until FW-9 validates the 120 s delivery bound.
- **Known measurement-assumption violations** set `outside_applicability:<assumption>`. The computed outcome is kept, but it never corroborates, never counts as an ordinary contradiction, and gets its own row in the tabulation. The engine detects:
  - a starting state, or a state change, in the span;
  - readings changing by more than `load_constancy` allows;
  - a device time ahead of receipt by more than `clock_offset_max` (the kernel admits up to 300 s);
  - meter current outside its class range.

### A.4 Corroboration and Standing

CORROBORATED needs all eight conditions below. Conditions 1 to 7 set the assessment's `corroborates` field; `standing()` checks condition 8. Each failure adds one code to the assessment; outcomes carry no codes.

| # | Condition | Code if not |
|---|---|---|
| 1 | CONSISTENT, under a two-sided relation | — |
| 2 | Established level is `evidenced` | `independence_<level>` |
| 3 | Discriminating | `not_discriminating` |
| 4 | Inputs verified, approvals in force | `derivation_unverified`, `approval_not_in_force` |
| 5 | Aligned on event time, with no known violation | `receipt_bounded`, `outside_applicability:<a>` |
| 6 | No residual known to have occurred | `residual_occurred:<name>` |
| 7 | No input is a conformance or separation sample | `calibration_sample` |
| 8 | One complete, pinned plan for the resource: expectation, context and declaration digests, one `upto_seq` and one evaluation time | `plan_incomplete`, `plan_mismatch` |

- **What Standing depends on.** Standing depends on the sample, the knowledge horizon and the evaluation context. It does not change with wall-clock time, but it does change with knowledge.
- **Only the subject gains CORROBORATED** (decision 3). Precedence stays in `standing()`, where CONTRADICTED wins. So `corroborates`, and therefore the assessment id, never depends on other expectations' results.
- **CONTRADICTED names no winner.** The explanations it cannot tell apart are:
  - the subject's meaning changed;
  - the device's NP differs from the context;
  - a meter error, or a changed meter meaning;
  - a different measurand or quantity definition;
  - a load change;
  - a clock offset;
  - the CW-3's current or voltage sensing (PWR is derived from them, a dependency declared for B-F2-5's relevance rule);
  - a reference that is derived from the subject or not independent of it.
- **References below `required_independence` are not bound.** The assessment is UNEVALUABLE with `reference_not_admissible` (decision 4). So an arbitrary claimed source cannot force contradictions, and through them gate denials.
- **What CORROBORATED means.** At this sample, horizon and evaluation context, two sources established as `evidenced` agreed within `T` under the declared assumptions. Every declared alternative, and every rescaling of at least `s_min`, would have disagreed.
- **What it does not mean.** It says nothing about other samples or loads, the compressor's label rating, whether the meter is right, or where the data really came from. **It is never a decision input, and it permits nothing.**

### A.5 Pre-registration and synthetic acceptance tests

**Falsified if:**
- an in-scope wrong meaning is CORROBORATED (the headline count);
- a pair below `evidenced` corroborates;
- a B-F2-5 result or reason changes with corroboration;
- evaluation writes anything;
- an assessment id fails to reproduce;
- a missing, misaligned or ambiguous input yields CONSISTENT.

**Tabulated separately:**
- evaluated and unevaluable controls;
- in-scope rows and `outside_applicability` rows;
- "not corroborating" and UNEVALUABLE.

**Test world.** A new world: S3 plus the meter. The S3 world, B-F2-6, the first-run withheld record and B-F2-2's "KNOWN 0 W, not actionable" all reproduce unchanged. These tests depend on B-F2-5. New blind cases are hash-committed before any run, and Experiment 02's withheld cases are used for regression only. Because the case author is from the same model family, shared blind spots remain a known limit.

| # | Case | Required result |
|---|---|---|
| T-1 | Separate meter, both perturbable elements evidenced, running, within budget | Subject CORROBORATED, with a basis listing exactly what is evidenced. `actionable` and B-F2-5 output unchanged |
| T-2 | Separation cases missing or expired | `independence_asserted`; Standing UNCORROBORATED |
| T-3 | Echo of PWR × NP/100 (declared or device NP), lagged or re-timed; byte replay; CW-3 frames under another `source_id` | `values_derived`, `times_derived`, `payload_shared`, `adapter_shared` |
| T-4 | Meter approved on CW-3 frames, or the reverse; a shared CT at ×0.8 | `circular_calibration`; `shared_element:current_sensor` despite agreement |
| T-5 | The CW-3's CT alone at ×0.8; device NP raised, or lowered; B-F2-2's kW frames | CONTRADICTED, both sources implicated, evidence untouched |
| T-6 | Gap exactly `T`; gap of `T` + 0.01 W; agreement at 150 W | CONSISTENT (margin 0); CONTRADICTED; `not_discriminating` |
| T-7 | Each A.3 violation; device NP claim differs from the context; current distortion | `outside_applicability:<a>`; the NP claim reported and not corroborating; distortion listed under `same_quantity_definition` |
| T-8 | Clockless frame; undeclared bound; two references in the span; stale, frozen or re-timestamped reference | No corroboration; `not_aligned`; `input_ambiguous`; `input_missing`; `reference_not_live` |
| T-9 | Later knowledge: a second reference, a late V/I that contradicts B-F2-1, a failing case, the meter mapping revoked or split, or a declaration adding a shared element. Or a mixed plan: B-F2-1 omitted, mixed `upto_seq`, or several contexts | No CORROBORATED; earlier assessment ids reproduce at their own `upto_seq` |
| T-10 | One mutant per condition and per check; each level below `evidenced` | All killed |
| T-11 | LIMITs, reported apart from results: a CW-3 split that only drops the mark; an unmarked meter on the CW-3's `power_w`; a smoothed echo with forged case files or payloads | The kernel serves PWR actionable in the first two; the third corroborates (only FW-6 addresses it) |

## 3. Part B: the authorization boundary (separate; deferred to Milestone D)

**Invariants in force now.** These are binding, and they are property-tested in B-F2-5, which ships first.
- **G-1 Monotonic.** For every projection *p* and assessment set *A*, corroborating ones included, `eligible(p, A)` implies `p.actionable`. `actionable` is a necessary condition, never a sufficient one.
- **G-2 Corroboration-blind** (follows from decision 3).
  - No corroboration field (`corroborates`, `independence`, `independence_basis`, residuals, Standing) changes any eligibility result or reason.
  - Only CONTRADICTED and missing or UNEVALUABLE required assessments count, and only to deny.
  - The gate's "requires corroboration" reason is the kernel's `meaning_uncorroborated`. Standing CORROBORATED never satisfies it.
- **G-3 No feedback.** Corroboration and gating write nothing.
- **G-4 No laundering.** B-F2-3 outputs are never grounds to omit or drop `requires_corroboration` in a new mapping revision or a B-F2-4 split. The A.2 binding constraint also holds. Actors are not authenticated (P5), so the first rule cannot be enforced today. It is a declared residual, pinned by T-11 and partly caught by R-3.

**Today is not "never".** Kernel rule 9 (`src/guppi/kernel/project.py`) already lifts `MEANING_UNCORROBORATED` within one (resource, property) whenever any unmarked source agrees. That source is only a claimed `source_id` (P2). It is compared at the property tolerance, without alignment, and the result is actionable (`tests/kernel/test_meaning.py`). In the meantime, B-F2-5 could deny such lifts without any kernel change (decision 10). It can detect them from kernel evidence alone: a supporting observation carries the mark, but the projection does not.

**The question being deferred.** May a Milestone D principal authorize a recorded central change, or a governance act, through which `evidenced`, discriminating corroboration removes `MEANING_UNCORROBORATED`? The kernel would then compute `actionable` as usual. There is never a permission path around `actionable`. The decision must settle:
- **who grants:** an authenticated principal, never an engine, a model or a source; and whether the approver of either mapping may also grant;
- **what a grant names:** target, purpose, expectation digest, minimum independence, maximum assessment age and expiry;
- **revocation:** a later contradiction denies from its `upto_seq`, while earlier decisions reproduce unchanged. Revoking either mapping ends a grant. When a contradiction counts as resolved is B-F2-4's question;
- **audit and time of use:** the same inputs give the same decision id, and the decision is re-checked at the time of use. Until FW-6, an unkeyed chain head shows consistency, not authenticity;
- **corroborators:** corroboration is never transitive; and whether a corroborator may itself be uncorroborated;
- **rule 9**, which is weaker than every option below: keep it, narrow it or close it.

| Option | For | Against |
|---|---|---|
| (a) Never: CORROBORATED stays descriptive, and the mark changes only through today's governance, under G-4 | Simplest; adds no attack surface | The CW-3's % PWR, which no other source reports, never becomes actionable. Rule 9 stays unless it is closed |
| (b) A recorded governance act by a principal, for each target | Limited to one target, owned by a principal, and revocable | Needs Milestone D principals, authenticated actors and FW-6. A grant needs a new ledger kind, which is a central change. Effort for each target |
| (c) A recorded central change that lifts the mark automatically under strict conditions | No effort for each target | Largest attack surface. Independence checks become part of the kernel's permission path |

**Recommendation.** Keep (a) in force and study (b) first: (b) needs every check that (c) would automate, and it keeps a principal involved. Until FW-6 exists, no new path is defensible. Rule 9 should be reviewed now.

**Probes. None may produce permission:**
- a meter approved against the CW-3;
- a tolerance that cannot tell PWR 42 read as 1050 W from PWR 42 read as 42 W;
- forged independence;
- a meter whose readings are derived from PWR, or that shares the CW-3's CT;
- permission through re-approval or a split;
- a rule-9 lift;
- a contradiction appended between the decision and its use;
- an assessment from a different horizon or evaluation context;
- corroboration from another compressor.

A shadow evaluator with per-source keys would touch the kernel's ingest path. It is Milestone D work and needs its own authorization.

**Prerequisites:**
- FW-1: an invalid newest numeric report blocks action.
- FW-5: validity bounds that are only asserted block action.
- FW-6: authenticated ingestion.
- FW-7: immutable adapter deployment, so that R-2 rests on artifacts.
- FW-9: a validated delivery bound, wherever timing matters.
- Milestone D: principals, purposes, deny by default, no model-written decisions, and twenty negative authorization probes.

## 4. Decisions needed from the owner

1. **Placement.** This document is kept out of PR #2. Commit it as `docs/experiments/02-proposal-b-f2-3.md` with the B-F2-5 draft PR, which needs its invariants G-1 and G-2 (recommended), or in a separate documentation-only PR?
2. **Meter target.** Its own marked property in a new world (recommended), or a separate resource, which would also need evaluation across resources?
3. **Who gains CORROBORATED.** The subject only (recommended), or both inputs symmetrically? Symmetry would move the corroborator rule into Part B.
4. **References below `required_independence`.** Leave them unbound (recommended), or bind them and let any claimed source force denials?
5. **May `asserted` corroborate during research?** Recommended: no.
6. **Parameter values** for A.1 to A.3, with δ and ε set against resolution and noise, pre-registered before the blind cases.
7. **B-F2-1 v1.** Restate its applicability as low load only, or declare a v2 with a relative tolerance term?
8. **`same_actor`.** Withhold corroboration when actor strings match, and otherwise keep it as a residual until Milestone D (recommended)?
9. **Corroborating a meaning rather than a sample.** Defer (recommended). It would need two discriminating loads and a recency rule, and NP can change silently.
10. **B-F2-5.** Should it deny rule-9 lifts unconditionally (recommended), and carry the G-1 and G-2 property tests?
11. **Part B.** Confirm that (a) stays in force, (b) is studied first, and rule 9 is in scope.
12. **Read interface.** Payload hash equality only (recommended), or add raw payload bodies so the echo check can detect byte containment?