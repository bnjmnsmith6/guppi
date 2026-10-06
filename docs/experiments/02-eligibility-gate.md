# Experiment 02, B-F2-5: the assessment-aware eligibility gate

**Status: complete, as a synthetic research slice.** Merged into `main` on 2026-10-04 with the owner's approval: PR #4, merge
commit `21d815b`, at head `70dad4d`. The owner's close-out decisions are in §12. This is the second bounded slice of Experiment 02
(Milestone B). It holds only B-F2-5, its tests, this document, and the B-F2-3 proposal (`02-proposal-b-f2-3.md`), which is
committed here as decided and retained as a proposal. Nothing in B-F2-3 is implemented.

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
| `src/guppi/eligibility/contract.py` | The vocabulary: `AssessmentPlan`, `PlanEntry` and `Requirement` (the explicit, versioned plan), `Denial` (ten typed reasons), `Finding`, and the `Eligibility` decision with `record()` and `decision_id` |
| `src/guppi/eligibility/core.py` | `decide` (pure), and `gate` / `gate_all` (read-only: they project, read the evidence and evaluate the plan at one horizon, then call `decide`) |
| `tests/eligibility/`, `tests/bf25_support.py` | 55 tests, the experiment's plan, and the worlds they use: documented, approve-first, after the split, the withheld cases, Milestone A's thermostat world |
| `tools/exp02_report.py` | A B-F2-5 section that recomputes every number below |
| `tools/mutation_check.py` | Mutants G01–G38 |

- **Where it lives.** Nothing under `src/` imports the gate. It reads the kernel only through `project`, `project_all`,
  `explain` and `last_seq` (`explain` via `guppi.expectations`), and it calls nothing that writes. Boundary tests check all
  of this mechanically.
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
  codes (where independence would be claimed). An AST test checks the names, `getattr` strings, and which objects
  `uncertainties` is read on (only supporting observations and the projection).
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
- The tests try exactly that:
  - a two-sided relation wide enough to agree with the contradicted frame-32 sample, applied by the plan and required for
    voltage, its assessments marked corroborating and claiming independence;
  - the same claim on the rule-9 path.
  Both denials survive. Changing any corroboration field (`corroborates`, the uncertainty codes, their explanations, the
  assumptions, the kind), or moving the evaluation time later, changes no decision. Fields outside the reference that
  carry evidence (an input's values, units, quality and receipt time) are still checked, and a defect in them only denies.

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
  - **it is well formed:** its types are right, and its unevaluable reasons are the contract's own;
  - **it is of a plan entry for its resource:** same expectation id, version and digest;
  - **it was evaluated in exactly the context that entry declares.** The gate re-derives, from the entry and the expectation
    contract's rules, which parameters an evaluation uses and which context problems (`context_missing`, `context_invalid`,
    `unit_mismatch`) it must report. It compares both, for every outcome, UNEVALUABLE included.
  - **it was made at the projection's knowledge horizon** (`upto_seq`);
  - **it is internally valid:**
    - its inputs are the declared inputs, as one co-sampled set (the declared alignment), in the declared units, valid when
      the outcome is evaluable;
    - its numbers re-derive from its recorded inputs and the declaration, and its outcome follows from its margin;
    - it was not evaluated before its evidence arrived;
    - it describes each supporting observation exactly as the evidence at the horizon does.
- Otherwise it is **rejected with a typed finding, which denies**: `plan_mismatch`, `knowledge_mismatch` or
  `assessment_invalid`. A malformed record (any field the gate reads of the wrong type, or a time with no defined instant)
  is a finding too, never an exception, and so is an assessment that gives a supporting observation another ordinal than
  the evidence. Evidence from different states of knowledge
  is never combined, in either direction: older and newer assessments are both rejected.
- Two different accepted assessments of one plan entry for one subject observation are `assessment_ambiguous`. A CONTRADICTED
  one among them still denies as `contradicted`. Exact duplicates collapse.
- **"Compatible evaluation context" means:** the same horizon, the same declaration (id, version, digest) and the same
  declared context. The evaluation time is not compared with the projection's instant and is not part of the reference. It
  is checked only for internal validity: it may not precede the receipt of the assessment's inputs. At a fixed horizon an
  assessment's content does not depend on it; a test checks this over more than 300 assessments at five horizons in two
  worlds.
- For that reason `gate` evaluates each plan entry no earlier than the receipt of every input it could read. The engine
  refuses earlier evaluation times, and the design critique showed that requiring `evaluated_at == now` made the limit case
  impossible to test (§8).
- **What `decide` cannot check.** It is a pure function, so it cannot check what it is not given. It takes as given:
  - that `projection` and `evidence` are the kernel's reads at that horizon. A doctored projection, or an evidence ref
    relabelled with a supporting observation's handle, is not detected. It refuses only a missing ref, or one for another
    handle, another target or a later horizon (ValueError);
  - that no assessment was left out: omitting a CONTRADICTED assessment removes its denial;
  - the values of inputs that are not supporting observations.
  `gate` and `gate_all` read and evaluate everything themselves and have none of these gaps.

**Relevance: which contradictions deny** (invariant 3).
- An accepted CONTRADICTED assessment denies an answer when it implicates an observation that has:
  - the same resource and property as a supporting observation;
  - the same source;
  - an event time not established to be later than that supporting observation.
- **Why the lineage, not the single observation.** A contradiction implicates every input and every assumption. That includes
  the mapping's declared meaning (`approved_scalings`) and the device itself: it cannot tell a changed meaning from an
  understated current or voltage. So a newer sample never resolves it.
- **Why not bounded by the mapping.** The source's other approved mapping does not resolve it either. The implementation
  review showed that a mapping bound let a single firmware-1 frame, sent after the change, make the voltage and current
  eligible again while 7 contradictions were current.
- **What does resolve it:** only the implicated interpretation ceasing to be admissible at the horizon. That happens through:
  - a recorded reinterpretation, for example Milestone A's operator split;
  - a revocation, which is a recorded governance act the gate trusts (§9).
  Re-issuing the same meaning and re-deriving the history under it keeps the contradiction, and a test shows this.
- There is deliberately no "acknowledge" or "resolve" input.
- **Alternatives considered** (§8):
  - *Per observation:* only the implicated observation itself denies. Under it, and with a plan that does not require
    voltage, the frame-30, -31 and -33 to -35 voltages are eligible while their mapping's contradictions are current.
  - *Untimed lineage:* later contradictions also deny earlier answers. Under it every pre-change answer is denied, including
    those whose own samples are CONSISTENT.
  - *Mapping-bound lineage:* see above.
- B-F2-4's change-point bracket may refine this rule.

**Requirements** (invariant 4).
- The plan states its requirements explicitly: `Requirement(resource, property, any_of)`.
- For a supporting observation of that property, every requirement on it must be met:
  - at least one accepted assessment of one of its `any_of` expectations implicates the observation, otherwise
    `required_assessment_missing`;
  - no accepted assessment of them that implicates it is UNEVALUABLE, otherwise `required_assessment_unevaluable`, whose detail
    gives the engine's reasons (for example `input_invalid`, `input_ambiguous`, `context_missing`).
- `any_of` lists alternatives, each applying to some samples. A voltage reading is co-sampled with the % reading of real power
  or with the watts reading, not both.
- **Requirements are never pooled.** A plan that requires two checks lists two requirements, and each must be met on its own.
  The implementation review found that the first version pooled every entry that required a property, so a required check
  that produced nothing could pass on another's coverage.
- A missing, stale, invalid, ambiguous or UNEVALUABLE assessment is never a pass:

| Kind | Code |
|---|---|
| Missing | `required_assessment_missing` |
| Stale | `knowledge_mismatch`, or `plan_mismatch` for another version or declaration |
| Invalid | `assessment_invalid` |
| Ambiguous | `assessment_ambiguous`, or `input_ambiguous` inside an unevaluable assessment |
| UNEVALUABLE | `required_assessment_unevaluable` |

**Isolation** (invariant 3).
- Assessments about another resource, or that do not read the answer's property, never bear on it. That includes stale,
  forged and malformed ones: a test supplies such assessments about 2E90B4, and the 7C41D9 decision's id is unchanged.
- A malformed record about the answer's resource is set aside only when both its observation references and the plan
  entry it names show that it does not read the property. Otherwise it denies as `assessment_invalid` (fail closed). A
  test shows that malformed power-law records deny 7C41D9's voltage and current, and leave its discharge temperature and
  state unchanged.
- A contradiction denies only answers in its lineage, which the resource, the property and the source bound.
- A test in Milestone A's thermostat world shows that the zone sensor's contradicted 30 °C does not deny the thermostat's own
  24.5 °C answer, while the thermostat's own later 30 °C is denied.

**No feedback** (invariant 7). `decide` is a function of its arguments. `gate` and `gate_all` only read. A seeded property
test calls all three at random instants, horizons (stale ones included), targets and plans, in a fresh documented world and a
fresh split world. Afterwards these are unchanged:
- the ledger head and chain;
- every event;
- every mapping status;
- every table's row count;
- every projection;
- every assessment id;
- everything handed to `decide` (compared with a deep copy).

## 4. The experiment's assessment plan

`tests/bf25_support.py: cw3_plan()`: plan `exp02.cw3.power_law`, version 1, digest `52fe2eb49c15…`.

| Entry | Resource | Context |
|---|---|---|
| power law, % binding | 7C41D9 | the operator's nameplate (2500 W) |
| power law, W binding | 7C41D9 | none |
| power law, % binding | 2E90B4 | none (none was declared) |
| power law, W binding | 2E90B4 | none |

| Requirement, on each compressor | `any_of` |
|---|---|
| power as % of nameplate | the % binding |
| power in W | the W binding |
| voltage | the % binding or the W binding |
| current | the % binding or the W binding |

- **Why voltage and current are required, not only power.** Power is already denied by the kernel, because its meaning is marked
  `requires_corroboration`. Requiring power alone would therefore never change a decision. Requiring voltage and current means a
  reading the law could not check is never treated as a pass.
- **The cost.** After the operator's split, the voltage and current of the frames whose PWR the operator declared unknown are
  denied as `required_assessment_unevaluable`: revision 3 covers frames 20 to 30.
- **The plan is policy, and it is versioned.** A decision names the plan (id, version, digest) it was made under. The
  requirements are part of the digest, a context value's type is part of the record, and a validated plan cannot be edited in
  place (its context is copied into a read-only mapping).

## 5. The decision

`Eligibility` holds:
- **The question and the horizon:** `resource_id`, `property`, the instant asked about (`now`) and the knowledge horizon (`upto_seq`).
- **The plan:** (id, version, digest), and the records of the plan entries and requirements that bear on the answer.
- **The kernel's answer, unchanged:** status, `actionable`, uncertainties.
- **`basis`:** each supporting observation's full provenance record, without session handles. Only KNOWN and ESTIMATED
  answers have supporting observations. For any other answer the decision records the kernel's status and uncertainties, and
  `kernel_not_actionable`, with an empty basis.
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
`contradicted` (frames 30 to 35). Before the change it is eligible wherever the kernel serves it. The tests check frames 17,
19, 20, 26 and 28; at frames 22 and 25 the kernel itself does not authorise the answer.

**Two horizons.**
- At the horizon before the operator's split, the frame-32 voltage is denied as `contradicted`.
- At the head, the recorded reinterpretation (watts from frame 31) resolves it: eligible, resting on mapping revision 4, with
  the W binding CONSISTENT.

## 7. Tests (55, all in `tests/eligibility/`)

| Requirement | Tests |
|---|---|
| The limitation reproduced and closed, for voltage and current | `test_B_F2_5_LIMIT_closed_the_contradicted_samples_voltage_and_current_are_not_eligible` |
| Relevant contradictions; what resolves one and what does not | `..._a_newer_sample_under_the_same_meaning_does_not_resolve_a_contradiction`; `..._contradictions_deny_at_the_moment_of_receipt_when_meanings_were_approved_first`; `..._a_report_under_another_of_the_sources_mappings_does_not_resolve_a_contradiction`; `..._reissuing_the_same_meaning_and_rederiving_the_history_keeps_the_contradiction`; `..._a_revocation_resolves_a_contradiction_by_governance_not_by_evidence` |
| Changing knowledge horizons | `..._the_same_question_at_two_knowledge_horizons`; `..._assessments_from_another_horizon_are_rejected_not_combined` (older and newer); `..._at_one_horizon_an_assessments_content_does_not_depend_on_its_evaluation_time` |
| Unrelated-resource isolation | `..._no_global_denial`; `..._a_contradiction_on_one_compressor_changes_nothing_on_the_other`; `..._assessments_about_another_resource_never_deny_even_when_stale_or_forged`; `..._a_contradiction_of_one_source_does_not_deny_another_sources_answer` (both id permutations) |
| Missing and UNEVALUABLE required assessments; the plan | `..._a_reading_no_required_assessment_covers_is_missing_not_a_pass`; `..._each_requirement_must_be_met_on_its_own`; `..._an_unevaluable_required_check_denies_even_beside_a_consistent_one`; `..._a_misdeclared_plan_is_unevaluable_never_a_pass` (nameplate missing, out of range); `..._consistent_coverage_satisfies_a_requirement`; `..._what_is_required_is_the_plans_to_say`; `..._the_plan_is_explicit_versioned_checked_and_immutable` |
| Stale, invalid and ambiguous assessments | `..._assessments_of_another_declaration_or_context_are_rejected` (version, same-version restatement, evaluable and UNEVALUABLE context); `..._an_assessment_whose_record_does_not_follow_from_its_inputs_is_invalid` (25 forgeries, malformed ones included, none raising; one is consistent in every respect but the declared alignment); `..._two_different_assessments_of_one_subject_are_ambiguous`; `..._an_ambiguous_contradiction_is_still_a_contradiction`; `..._evidence_must_be_the_projections_own`; `..._a_malformed_record_bears_only_on_what_it_may_read` |
| Rule-9 lifts | `test_gate_rule9.py`: a lift denied (meaning, both id permutations); an unlifted mark; two marks; a lift of an unvalidated value; a corroboration claim on the rule-9 path |
| G-1 monotonic (property) | `..._G1_no_real_answer_the_kernel_denies_is_ever_eligible` (three worlds, two horizons); `..._G1_holds_on_the_withheld_cases` (every fourth blind case, at each frame); `..._G1_under_random_inputs_to_the_pure_core` (400 seeded trials, perturbed projections, mixed assessments; bearing forgeries always deny, non-bearing ones change nothing); `..._the_decision_type_refuses_...` |
| G-2 corroboration-blind (property) | `..._G2_perturbing_every_corroboration_field_changes_no_decision` (corroborates, uncertainty codes, explanations, assumptions, kind, evaluation time, patched through the evaluator); `..._G2_adding_corroboration_never_removes_a_denial` (a genuinely agreeing, required, corroborating two-sided relation); `..._G2_the_gate_names_no_corroboration_field` |
| Read-only (property) | `..._gating_writes_nothing_and_changes_no_projection_mapping_or_assessment` (seeded: random instants, horizons, targets and plans, in two fresh worlds) |
| Reproducible | `..._decisions_reproduce_across_worlds_and_a_rebuild`; `..._decide_is_what_gate_does` |
| Boundaries | `test_gate_boundaries.py`: nothing imports the gate; public interfaces only; no writer called; no source or property names; no clock, randomness or dynamic code |

**Regression.** Every Milestone A test and every B-F2-1/B-F2-2 test is unchanged and passes. That includes the kernel LIMIT test
the gate closes: the kernel still behaves as it did.

## 8. Adversarial findings

**Design critique (before any code).** Three independent lenses (specification, attack, simplicity) and a synthesis. It found
three blockers, all resolved in the design:

| # | Finding | Resolution |
|---|---|---|
| 1 | **Requiring `evaluated_at == now` made the limit case untestable.** The engine refuses to evaluate before evidence it would read, and every v2 frame of the documented world is interpreted after the last receipt. | Currency compares the horizon, the declaration and the context. Evaluation time is not compared (a test shows it cannot change content at a fixed horizon). |
| 2 | **Per-observation relevance let the next sample "resolve" a contradiction.** At frame 35, 7 contradictions under the same meaning were current and the voltage was eligible. | Lineage relevance (§3). |
| 3 | **`assessment_id` includes `corroborates`,** so any decision keyed on it would break G-2. | The allow-list reference. |

It also led to: the plan's explicitness and validation; the decision recording the plan; requiring voltage and current; the
approve-first world; the evaluation-time test; and the mutant list.

**Implementation review (on the first committed version).** Four dimensions: requirements, attack, test adequacy, and
correctness. Each dimension's findings were re-checked by an independent skeptic. These were confirmed and fixed:

| Severity | Finding | Fix |
|---|---|---|
| Blocker | **The lineage was bounded by the mapping.** One firmware-1 frame from 7C41D9 after the change (its other approved mapping) made its voltage and current eligible while 7 contradictions were current. The same happened after a validity split. | Lineage on resource, property and source (§3). Tests: another mapping, a re-issue with re-derivation, a revocation, and two sources. |
| Major | **Requirements were pooled across plan entries.** A required check that produced nothing passed on another's coverage, contrary to the plan's own docstring. | Explicit `Requirement(resource, property, any_of)`, part of the plan's digest, each met on its own. Tests for both directions. |
| Major | **G-2 could not fail.** A gate in which a corroborating CONSISTENT assessment clears a contradiction, or an independence claim clears a rule-9 denial, passed all 43 tests. The "agreeing" relation in the test actually contradicted. | A genuinely agreeing, required, corroborating relation; the rule-9 variant; every corroboration field perturbed; an AST allow-list on `uncertainties` and `getattr`; mutants G20 and G21. |
| Major | **Only older-horizon assessments were tested**, so accepting newer ones went unnoticed. | Both directions tested (mutant G23). |
| Major | **The random G-1 test asserted something false for correct code.** It passed only by the chosen seed. | Forgeries drawn from assessments that bear on the answer, plus the converse property. |
| Minor | `decide` accepted non-co-sampled inputs, an UNEVALUABLE assessment in the wrong context, a non-`Why` reason (it crashed), and malformed records (they raised). | Co-sampling, context re-derivation for every outcome, well-formedness: each a typed finding. |
| Minor | An ambiguous contradiction lost its `contradicted` reason, and an ambiguous cover was reported as missing. | Both fixed and tested. |
| Minor | A validated plan's context could be edited in place, and `2500` and `"2500"` gave the same digest. | Read-only context copy and a type-faithful record. |
| Minor | The read-only test was a fixed example, not a property. | Seeded property over two worlds. |
| Minor | Inaccurate claims: the kernel interface (it also uses `project_all`); "every denial names its basis"; "decide checks, never trusts"; the per-observation alternative's effect; the eligible frames in the approve-first world. | Corrected here and in the code. |
| Minor, refuted | "The evaluation time is recorded but not in the decision" was judged a false claim. | Refuted by the skeptic: the claim was about the assessment. The wording is now explicit. |

Kept as documented choices, not defects:
- revocation resolving a contradiction (a governance act the gate trusts, pinned by a test);
- an empty basis for answers the kernel does not authorise (§5);
- what `decide` cannot check (§3).

**Mutation run on the fixes.** 34 of the 35 mutants were killed. G26 survived: it drops the co-sampling check, and the only
non-co-sampled forgery was also caught by its numbers. A forgery that is consistent in every respect but the declared
alignment now kills it.

**Re-review of the fixes** (on `7d51da3`). Three lenses: lineage and relevance; currency and requirements; G-2, rule 9 and
the documentation. A skeptic tried to refute each finding. No blocker or major finding survived, and none of the surviving
ones lets `gate` make a denied answer eligible. These were confirmed and fixed:

| Severity | Finding | Fix |
|---|---|---|
| Minor | A malformed record about 7C41D9 denied answers about properties it does not read (its state, its discharge temperature), contrary to the isolation rule. | Set aside when its references and its plan entry both show it does not read the property; otherwise it still denies (§3 Isolation). Test added. |
| Minor | Some malformed records raised instead of becoming typed findings: a naive evaluation time, a non-integer version, an input with no receipt time, an input named by a list, a naive event time. | Every field the gate reads is type-checked, and a record that cannot be read is `assessment_invalid`. Six forgeries added (25 in all). |
| Minor | An assessment giving a supporting observation another ordinal made `decide` raise an error blaming the evidence. | A typed `assessment_invalid`, whose detail names the ordinal. Evidence read without ordinals also yields a typed denial now. |
| Minor | `decide`'s docstring said a foreign evidence ref is always refused. An evidence ref relabelled with the supporting observation's handle is accepted. | The docstring and §3 state exactly what is refused, and that `projection` and `evidence` are taken as given (§3, §9). |
| Minor | "The evaluation time is neither compared nor part of the decision" was false: it is checked against the inputs' receipt. | Reworded (§3 and the module docstring). |
| Minor | "Changing every field outside the reference changes no decision" was false for evidence fields. | Reworded to what the property test perturbs (§3 G-2). |

Refuted by the skeptics, and recorded:
- **A device clock running ahead.** A contradicted report whose device clock reads up to 300 s ahead of receipt is, by the
  kernel's own event time, later than a sample received after it, so it starts to deny only from its event time. The gate
  uses the kernel's ordering, and mixing receipt time into it would contradict the kernel's time model. It is recorded as a
  limit (§9).
- **Evidence with its stored codes stripped makes a rule-9 lift eligible.** This holds only for doctored evidence handed to
  `decide`, which trusts its `projection` and `evidence` arguments as it trusts the projection's `actionable`. `gate` reads
  them itself. The trust is now stated in §3 and §9.

## 9. Limits

- **A research signal, not an authorization.** Nothing consumes it, and eligibility is necessary, never sufficient.
- **`decide` takes its arguments as given** (§3): the projection and evidence as the kernel's reads, the completeness of the
  assessments, and non-supporting inputs. `gate` and `gate_all` have none of these gaps.
  Assessments are not persisted, so nothing outside a gate call supplies them today.
- **Governance is trusted.** A revocation ends a contradiction's denials, and re-issuing a meaning *without* re-deriving the
  history therefore resets them. That is a recorded, attributed operator act, but actors are not authenticated until
  Milestone D (Milestone A's P5; the B-F2-3 proposal's G-4 residual).
  - This holds for this synthetic research prototype only (owner decision 3, §12).
  - **Withdrawing a mapping does not establish that the underlying anomaly has been resolved.** It only takes the implicated
    interpretation out of the evidence.
  - **Re-issuing a meaning without re-deriving its history is a known limitation, not an acceptable production recovery
    mechanism.**
- **No resolution act and no bracket.** There is no operator "resolve" act, and no change-point bracket yet (B-F2-4).
- **The lineage uses the kernel's event times.** A source whose device clock runs ahead of receipt, within the kernel's
  300 s allowance, delays its contradiction's denials by up to that skew. Until then, its own later samples, by event
  time, are not denied.
- **Lineage is coarse.** It is bounded by resource, property and source. Every later answer of that source for that property is
  denied until the contradicted interpretation is re-derived or revoked, even when the contradiction came from a meaning that
  later reports no longer use.
- **The plan is policy.** Requiring voltage and current denies some answers that are probably right: frames 20 to 30 after the
  split.
- **`value_not_validated` lifts are denied too** (§3). That goes beyond the letter of invariant 2, and it is easy to narrow.
- **No rule-9 lift occurs in the CW-3 fixture.** That behaviour rests on the synthetic tests.
- **Everything is synthetic.** The same model family authored the withheld cases and the engine.

## 10. Central-change ledger (B-F2-5)

None. The kernel is unchanged: `git diff 14955bf -- src/guppi/kernel` is empty, and the first slice's test keeps the committed
patch equal to that empty diff. No exception was needed or proposed.

## 11. Verification

Local, on the head after the re-review fixes:

| Check | Result |
|---|---|
| Full suite | 1023 passed, 0 skipped (968 before this slice, plus 55); on `7d51da3` 1022 passed under `PYTHONHASHSEED` 0 and 1 |
| pyflakes on `src`, `tests`, `tools` | clean |
| `git diff 14955bf -- src/guppi/kernel` | 0 lines |
| `tools/exp02_report.py` | exit 0; the numbers in §6 |

CI on merged `main` (`8ed4b46`, before this slice): 968 passed, 0 skipped (run 37193221933). CI and mutation results for this
PR's head are recorded in the PR description.

```
python3 -m pytest -q -p no:cacheprovider tests/eligibility          # the 55 B-F2-5 tests
python3 -m pytest -q -p no:cacheprovider                            # everything
python3 tools/exp02_report.py                                       # exit 0 only if B-F2-1, B-F2-2, the withheld validation and B-F2-5 hold
python3 tools/mutation_check.py --only eligibility:                 # mutants G01-G38
```

## 12. Owner decisions at close-out (2026-10-04)

The owner reviewed the close-out report and kept all four current behaviours. No implementation change was requested. The B-F2-3
proposal and every limitation above are retained.

| # | Decision | What it means |
|---|---|---|
| 1 | Keep denying rule-9 lifts of **both** `meaning_uncorroborated` and `value_not_validated`. | `MARKS` in `core.py` stays as it is. The `value_not_validated` denial, beyond the letter of invariant 2, is now the owner's decision. |
| 2 | Keep voltage and current as required checks in the versioned experimental assessment plan. | `exp02.cw3.power_law` v1 stays as it is, and so does its cost: frames 20 to 30 after the split are `required_assessment_unevaluable`. |
| 3 | Accept revocation as ending the gate's contradiction denials, **for this synthetic research prototype only**. | Withdrawing a mapping does not establish that the underlying anomaly has been resolved. Re-issuing a meaning without re-deriving its history remains a known limitation, not an acceptable production recovery mechanism (§9). |
| 4 | Keep the conservative resource/property/source lineage until later change-point and resolution work provides a justified refinement. | A newer reading must not automatically erase an unresolved contradiction. |

**Scope at merge.** B-F2-5 is complete as a synthetic research slice. B-F2-3 is not started, no live system is connected, and
nothing consumes the gate. Each later slice needs its own authorization.
