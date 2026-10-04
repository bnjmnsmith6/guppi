# Experiment 02, B-F2-5: the assessment-aware eligibility gate

**Status: draft, for review. Not merged.** This is the second bounded slice of Experiment 02 (Milestone B). It holds only
B-F2-5, its tests, this document, and the B-F2-3 proposal (`02-proposal-b-f2-3.md`), which is committed here as decided. Nothing in
B-F2-3 is implemented.

**What it is.** A pure, read-only, monotonic **research signal**. It answers one question: *does a kernel projection remain
eligible once the applicable expectation assessments are considered?*
- It can only take eligibility away, never grant it.
- It has no consumer, no live integration, no device command and no language model.
- The kernel is unchanged: `git diff 14955bf -- src/guppi/kernel` is empty.

## 1. The owner's specification

These are binding (owner, 2026-10-04):

| # | Invariant (verbatim, abridged only where marked) | Where it is met |
|---|---|---|
| 1 | **Monotonicity.** "The gate can only remove eligibility. If projection.actionable is false, eligibility must be false regardless of assessments or corroboration." | §3 G-1 |
| 2 | **Rule 9.** "Unconditionally deny eligibility for a projection whose MEANING_UNCORROBORATED restriction was cleared solely through kernel rule 9. Detect this from the supporting observations and their provenance. Do not change the kernel." | §3 Marks |
| 3 | **Relevant contradictions.** "An unresolved contradiction must deny eligibility for every relevant implicated target, including current and voltage in the existing synthetic power experiment. Do not deny unrelated resources." | §3 Relevance, Isolation |
| 4 | **Required evidence.** "A missing, stale, invalid, ambiguous or UNEVALUABLE required assessment cannot be treated as a pass. Apply restrictions according to an explicit, versioned assessment plan." | §3 Requirements, Currency; §4 |
| 5 | **Consistent knowledge.** "Projections and assessments must use the same knowledge horizon and compatible evaluation context. Reject mismatches rather than combining evidence from different states of knowledge." | §3 Currency |
| 6 | **Corroboration-blind.** "CORROBORATED Standing, independence claims and corroboration metadata must never improve eligibility or remove a denial." | §3 G-2 |
| 7 | **No feedback.** "Evaluation must not change the kernel, ledger, projections, mappings or assessments." | §3 No feedback |

The decision must carry eligibility, applicable reasons, evidence provenance, assessment identifiers and the knowledge horizon
(§5). The required tests are in §7.

## 2. What was built (all outside the kernel)

| Path | Role |
|---|---|
| `src/guppi/eligibility/contract.py` | The vocabulary: `AssessmentPlan` and `PlanEntry` (the explicit, versioned plan), `Denial` (ten typed reasons), `Finding`, and the `Eligibility` decision with `record()` and `decision_id` |
| `src/guppi/eligibility/core.py` | `decide` (pure), and `gate` / `gate_all` (read-only: they project, read the evidence and evaluate the plan at one horizon, then call `decide`) |
| `tests/eligibility/`, `tests/bf25_support.py` | 43 tests, the experiment's plan, and the worlds they use: documented, approve-first, after the split, the withheld cases |
| `tools/exp02_report.py` | A B-F2-5 section that recomputes every number below |
| `tools/mutation_check.py` | Mutants G01–G19 |

- **Where it lives.** Nothing under `src/` imports the gate. It reads the kernel only through `project`, `explain` and `last_seq`
  (via `guppi.expectations`), and it calls nothing that writes. Boundary tests check all of this mechanically.
- **Why its own package.** The gate reads `projection.now`. The expectation layer's wall-clock check rejects any attribute
  named `now`, so the gate could not live inside `guppi.expectations`. Its own check is more precise: it rejects *calls* such
  as `.now()`, and imports of `time` or `random`.

## 3. The rules

**G-1: monotonic.**
- `eligible` implies the kernel's `actionable`.
- A projection the kernel does not authorise is denied (`kernel_not_actionable`), whatever any assessment says.
- The `Eligibility` type itself refuses to exist otherwise (a RuntimeError). So the guarantee does not rest on `decide`'s logic
  alone, and a mutant that drops the kernel finding is caught by the type.

**G-2: corroboration-blind** (owner decisions 3 and 6).
- The gate never reads `corroborates`, a Standing, an independence claim, `can_corroborate`, or an assessment's uncertainty
  codes. An AST test checks this.
- It refers to an assessment by an allow-list reference (`assessment_ref`):
  - expectation id, version and digest;
  - resource;
  - outcome;
  - the subject's and inputs' ledger-anchored keys;
  - lhs, rhs, margin, tolerance and unit;
  - the unevaluable reasons;
  - context;
  - horizon.
- Its id is therefore **not** `Assessment.assessment_id`, whose record includes `corroborates`.
- A CONSISTENT outcome lifts nothing. It only counts as the coverage a plan requires. So corroboration can never remove a
  denial.

**Basis.** The answer rests on the projection's *supporting* observations. Each is read with:
- its stored kernel codes;
- its full provenance: raw payload sequence and sha256, interpretation, mapping and revision, adapter, source, values, times;
- its ledger-anchored identity (`observation_key`, with the ordinal `guppi.expectations.evidence.observations` assigns).

**Marks: the precise handling of rule 9.**
- A supporting observation whose stored codes carry `meaning_uncorroborated` denies the answer, as `meaning_uncorroborated`.
  Its mapping declares that its meaning requires corroboration.
- This holds **whether or not the kernel's rule 9 lifted the mark for the answer**. Rule 9 lifts it when another agreeing
  source carrying neither mark supports the same value (`src/guppi/kernel/project.py`, rule 9).
- The finding's detail says which happened:
  - "lifted for the answer by rule 9", naming the agreeing unmarked source(s); or
  - "the kernel still applies it", where the kernel already denies.
- Detection reads only the supporting observations' own stored codes and provenance. The kernel is not changed and not
  re-derived.
- **Beyond the letter, stated openly.** Rule 9 lifts `value_not_validated` (an enum or boolean value no conformance case
  validated) by the same mechanism. The gate denies that lift too, as `value_not_validated`. This only removes eligibility. If
  you want the letter only, delete `Reason.VALUE_NOT_VALIDATED` from `MARKS` in `core.py`; mutant G05 and one test mark that
  change.
- **In the fixture.** The CW-3 worlds contain no rule-9 lift (§6). The synthetic scenarios in
  `tests/eligibility/test_gate_rule9.py` are the evidence: Milestone A's own thermostat scenario (canonical and permuted ids),
  and an enum scenario.

**Currency: one state of knowledge** (invariants 4 and 5).
- An assessment *bears* on an answer if it is about the projection's resource and reads its property.
- Each one that bears is accepted only if all of these hold:
  - it is of a plan entry for its resource: same expectation id, version and digest, and, when evaluable, the entry's declared
    context;
  - it was made at the projection's knowledge horizon (`upto_seq`);
  - it is internally valid:
    - its numbers re-derive from its recorded inputs and the declaration;
    - its outcome follows from its margin;
    - it was not evaluated before its evidence arrived;
    - it describes each supporting observation exactly as the evidence at the horizon does.
- Otherwise it is **rejected with a typed finding, which denies**: `plan_mismatch`, `knowledge_mismatch` or
  `assessment_invalid`. Evidence from different states of knowledge is never combined.
- Two different accepted assessments of one plan entry for one subject observation are `assessment_ambiguous`. Exact duplicates
  collapse.
- **"Compatible evaluation context" means:** the same horizon, the same declaration (id, version, digest) and the same
  declared context. The evaluation time is not compared. At a fixed horizon an assessment's content does not depend on it, and
  a test checks this over more than 300 assessments at five horizons in two worlds.
- For that reason `gate` evaluates each plan entry no earlier than the receipt of every input it could read. The engine
  refuses earlier evaluation times, and the design critique showed that requiring `evaluated_at == now` made the limit case
  impossible to test (§8).

**Relevance: which contradictions deny** (invariant 3).
- An accepted CONTRADICTED assessment denies an answer when it implicates an observation that has:
  - the same resource and property as a supporting observation;
  - the same source;
  - the same mapping;
  - an event time not established to be later than that supporting observation.
- **Why the lineage, not the single observation.** A contradiction implicates every input and every assumption, including the
  mapping's declared meaning (`approved_scalings`). Every later observation under that mapping shares that meaning, so a newer
  sample never resolves a contradiction.
- **What does resolve it:** only the implicated interpretation ceasing to be admissible at the horizon, through a recorded
  reinterpretation (for example Milestone A's operator split) or a revocation.
- There is deliberately no "acknowledge" or "resolve" input.
- **Alternatives considered** (design critique, §8):
  - *Per observation:* only the implicated observation itself denies. Under it the frame-30, -31 and -33 to -35 voltages are
    eligible while their mapping's contradictions are current.
  - *Untimed lineage:* later contradictions also deny earlier answers. Under it every pre-change answer (frames 17 to 28,
    whose own samples are CONSISTENT) is denied.
- B-F2-4's change-point bracket may refine this rule.

**Requirements** (invariant 4).
- For a supporting observation of property `p`, take the plan entries on its resource that list `p` in `required_for`. They
  must cover it:
  - at least one accepted assessment of one of them implicates it, otherwise `required_assessment_missing`;
  - no accepted one that implicates it is UNEVALUABLE, otherwise `required_assessment_unevaluable`, whose detail gives the
    engine's reasons (for example `input_invalid`, `input_ambiguous`, `context_missing`).
- "At least one of them": a voltage reading is co-sampled with the % reading of real power or with the watts reading, not both.
- A missing, stale, invalid, ambiguous or UNEVALUABLE assessment is never a pass:

| Kind | Code |
|---|---|
| Missing | `required_assessment_missing` |
| Stale | `knowledge_mismatch`, or `plan_mismatch` for an old version |
| Invalid | `assessment_invalid` |
| Ambiguous | `assessment_ambiguous`, or `input_ambiguous` inside an unevaluable assessment |
| UNEVALUABLE | `required_assessment_unevaluable` |

**Isolation** (invariant 3).
- Assessments about another resource, or that do not read the answer's property, never bear on it. That includes stale or
  forged ones: a test supplies such assessments about 2E90B4 and the 7C41D9 decision's id is unchanged.
- A contradiction denies only answers in its lineage, which the resource, property, source and mapping all bound.

**No feedback** (invariant 7). `decide` is a function of its arguments. `gate` and `gate_all` only read. A test compares, before
and after gating at several instants and two horizons:
- the ledger head and chain;
- every event;
- every mapping status;
- every table's row count;
- every projection;
- every assessment id.

## 4. The experiment's assessment plan

`tests/bf25_support.py: cw3_plan()`: plan `exp02.cw3.power_law`, version 1, digest `26a5191a3953…`.

| Entry | Resource | Context | Required for |
|---|---|---|---|
| power law, % binding | 7C41D9 | the operator's nameplate (2500 W) | power as % of nameplate, voltage, current |
| power law, W binding | 7C41D9 | none | power in W, voltage, current |
| power law, % binding | 2E90B4 | none (none was declared) | power as % of nameplate, voltage, current |
| power law, W binding | 2E90B4 | none | power in W, voltage, current |

- **Why voltage and current are required, not only power.** Power is already denied by the kernel, because its meaning is marked
  `requires_corroboration`. Requiring power alone would therefore never change a decision. Requiring voltage and current means a
  reading the law could not check is never treated as a pass.
- **The cost.** After the operator's split, the voltage and current of the frames whose PWR the operator declared unknown
  (frames 20 to 30) are denied as `required_assessment_unevaluable`.
- **The plan is policy, and it is versioned.** A decision names the plan (id, version, digest) it was made under. Changing what
  is required changes the plan's digest and every decision's id.

## 5. The decision

`Eligibility` holds:
- **The question and the horizon:** `resource_id`, `property`, the instant asked about (`now`) and the knowledge horizon (`upto_seq`).
- **The plan:** (id, version, digest), and the records of the plan entries that bear on the answer.
- **The kernel's answer, unchanged:** status, `actionable`, uncertainties.
- **`basis`:** each supporting observation's full provenance record, without session handles.
- **`assessments`:** the reference, with its id, of every assessment the decision used or rejected.
- **`findings`:** each a `Finding(code, basis, assessment, implicated, detail)`, sorted.
- **`eligible`:** true exactly when there are no findings.
- **`decision_id`:** the sha256 of the canonical record. Tests show it is identical across two independently built worlds and
  after `rebuild_into`.

## 6. Results

The numbers below come from `python3 tools/exp02_report.py`. They cover every one of 25 targets, asked at each of the 35 frames'
receipt (+1 s), under the plan above.

| World | Answers | Kernel actionable | Eligible | Actionable but denied | Reasons (answers) |
|---|---|---|---|---|---|
| Documented: traffic released after approval | 875 | 188 | 174 | 14 | contradicted 14, required_assessment_unevaluable 12 |
| Approve-first: each frame interpreted on arrival, asked at that horizon | 875 | 293 | 281 | 12 | contradicted 12, required_assessment_unevaluable 10 |
| After the operator's split (head) | 875 | 188 | 174 | 14 | required_assessment_unevaluable 14 |

**The limitation, closed.**
- In the documented world, the kernel serves the frame-32 sample's voltage and current KNOWN and actionable (the first slice's
  LIMIT test, unchanged and still passing).
- The gate denies both, with exactly one reason: `contradicted`.
- The finding names that sample's own contradicted assessment and its observation, and lists every earlier contradiction of the
  same lineage.

**Answers denied while the kernel serves them.**
- Every one is 7C41D9's voltage or current, after the silent change.
- No answer about 2E90B4, and no other property of 7C41D9, is denied beyond its own marks.

**Rule-9 lifts in these worlds:** 0.

**Receipt time.** In the approve-first world, at each post-change frame's own receipt and horizon, the voltage is denied as
`contradicted` (frames 30 to 35). It is eligible before the change (frames 17 to 28).

**Two horizons.**
- At the horizon before the operator's split, the frame-32 voltage is denied as `contradicted`.
- At the head, the recorded reinterpretation (watts from frame 31) resolves it: eligible, resting on mapping revision 4, with
  the W binding CONSISTENT.

## 7. Tests (43, all in `tests/eligibility/`)

| Requirement | Tests |
|---|---|
| The limitation reproduced and closed, for voltage and current | `test_B_F2_5_LIMIT_closed_the_contradicted_samples_voltage_and_current_are_not_eligible` |
| Relevant contradictions; a newer sample does not resolve one | `..._a_newer_sample_under_the_same_meaning_does_not_resolve_a_contradiction`, `..._contradictions_deny_at_the_moment_of_receipt_when_meanings_were_approved_first` |
| Changing knowledge horizons | `..._the_same_question_at_two_knowledge_horizons`, `..._assessments_from_another_horizon_are_rejected_not_combined`, `..._at_one_horizon_an_assessments_content_does_not_depend_on_its_evaluation_time` |
| Unrelated-resource isolation | `..._no_global_denial`, `..._a_contradiction_on_one_compressor_changes_nothing_on_the_other`, `..._assessments_about_another_resource_never_deny_even_when_stale_or_forged` |
| Missing and UNEVALUABLE required assessments; the plan | `..._a_reading_no_required_assessment_covers_is_missing_not_a_pass`, `..._a_misdeclared_plan_is_unevaluable_never_a_pass` (nameplate missing, out of range), `..._consistent_coverage_satisfies_a_requirement`, `..._what_is_required_is_the_plans_to_say`, `..._the_plan_is_explicit_versioned_and_checked` |
| Stale, invalid, ambiguous assessments | `..._assessments_of_another_version_or_context_are_rejected`, `..._an_assessment_whose_record_does_not_follow_from_its_inputs_is_invalid` (7 forgeries), `..._two_different_assessments_of_one_subject_are_ambiguous`, `..._evidence_must_be_the_projections_own` |
| Rule-9 lifts | `test_gate_rule9.py`: a lift denied (meaning, both id permutations); an unlifted mark; two marks; a lift of an unvalidated value |
| G-1 monotonic (property) | `..._G1_no_real_answer_the_kernel_denies_is_ever_eligible` (three worlds, two horizons); `..._G1_holds_on_the_withheld_cases` (every fourth blind case, at each frame); `..._G1_under_random_inputs_to_the_pure_core` (300 seeded trials, perturbed projections, mixed assessments); `..._the_decision_type_refuses_...` |
| G-2 corroboration-blind (property) | `..._G2_flipping_every_corroboration_flag_changes_no_decision` (patched through the evaluator); `..._G2_adding_corroboration_never_removes_a_denial` (corroborating copies and an agreeing two-sided relation, applied by the plan or not); `..._G2_the_gate_names_no_corroboration_field` |
| Read-only (property) | `..._gating_writes_nothing_and_changes_no_projection_mapping_or_assessment` |
| Reproducible | `..._decisions_reproduce_across_worlds_and_a_rebuild`, `..._decide_is_what_gate_does` |
| Boundaries | `test_gate_boundaries.py`: nothing imports the gate; public interfaces only; no writer called; no source or property names; no clock, randomness or dynamic code |

**Regression.** Every Milestone A test and every B-F2-1/B-F2-2 test is unchanged and passes. That includes the kernel LIMIT test
the gate closes: the kernel still behaves as it did.

## 8. Adversarial findings

**Design critique (before any code).** Three independent lenses (specification, attack, simplicity) and a synthesis. It found
three blockers, all resolved in the design:

| # | Finding | Resolution |
|---|---|---|
| 1 | **Requiring `evaluated_at == now` made the limit case untestable.** The engine refuses to evaluate before evidence it would read, and every v2 frame of the documented world is interpreted after the last receipt. | Currency compares the horizon, the declaration and the context. Evaluation time is not compared (a test shows it cannot change content at a fixed horizon). |
| 2 | **Per-observation relevance let the next sample "resolve" a contradiction.** At frame 35, 7 contradictions under the same meaning were current and the voltage was eligible. | Time-bounded lineage (§3). |
| 3 | **`assessment_id` includes `corroborates`,** so any decision keyed on it would break G-2. | The allow-list reference. |

It also led to: the plan's explicitness and validation; the decision recording the plan; requiring voltage and current; the
approve-first world; the evaluation-time test; and the mutant list.

**Implementation review.** See §11. It is filled in from the adversarial review of the code, with each finding verified by a
skeptic.

## 9. Limits

- **A research signal, not an authorization.** Nothing consumes it, and eligibility is necessary, never sufficient.
- **`decide` trusts what it cannot check.** It re-derives every assessment it is handed from that assessment's own recorded inputs, and
  checks each *supporting* observation against the evidence. But it cannot prove that a non-supporting input (for example the
  co-sampled power reading) was read from the ledger. `gate` and `gate_all` evaluate the plan themselves, so they have no such
  gap. Assessments are not persisted, so nothing outside a gate call supplies them today.
- **Resolution only through reinterpretation or revocation.** There is no operator "resolve" act, and no change-point bracket
  yet (B-F2-4).
- **The plan is policy.** Requiring voltage and current denies some answers that are probably right: frames 20 to 30 after the
  split.
- **`value_not_validated` lifts are denied too** (§3). That goes beyond the letter of invariant 2, and it is easy to narrow.
- **No rule-9 lift occurs in the CW-3 fixture.** That behaviour rests on the synthetic tests.
- **Everything is synthetic.** The same model family authored the withheld cases and the engine.

## 10. Central-change ledger (B-F2-5)

None. The kernel is unchanged: `git diff 14955bf -- src/guppi/kernel` is empty, and the first slice's test keeps the committed
patch equal to that empty diff. No exception was needed or proposed.

## 11. Verification

**Implementation review findings:** *(to be completed)*

```
python3 -m pytest -q -p no:cacheprovider tests/eligibility          # the 43 B-F2-5 tests
python3 -m pytest -q -p no:cacheprovider                            # everything
python3 tools/exp02_report.py                                       # exit 0 only if B-F2-1, B-F2-2, the withheld validation and B-F2-5 hold
python3 tools/mutation_check.py --only eligibility:                 # mutants G01-G19
```
