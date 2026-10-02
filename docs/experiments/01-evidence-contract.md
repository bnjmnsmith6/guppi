# Experiment 01 - the evidence contract

**Status:** round 2 complete (draft PR, awaiting review). Stage 1 (kernel) and stage 2 (unfamiliar source) are done. Three central
changes were made, all in the ledger: #1 fixed a defect (F3); #2 and #3 were the reviewer-approved F1 and F2 changes. Round 2 is
summarised in its own section below.
The sections up to and including "Environment" were committed at the kernel freeze, *before* any of the unfamiliar source's
materials were read, so the expectations can be judged against what actually happened. "Results" onward was written afterwards.

## Hypothesis under test

From `docs/research/GUPPI deep-research-report.md`, "Experiment: the unknown and unreliable source":

> GUPPI's evidence contract can ingest a genuinely unfamiliar source and distinguish valid, stale, conflicting, unknown and
> quarantined information **without changing central kernel logic**.

**Falsified if:** central kernel schemas must be redesigned; contradictory data are overwritten; unknown fields silently acquire
meaning; stale data appear current; or evidence loses provenance. (Report's stop conditions.)

## Protocol

1. **Stage 1 - build the kernel** (`src/guppi/kernel/`) against two known synthetic sources (`src/guppi/sources/thermostat.py`,
   `zone_sensor.py`). The known sources are onboarded through exactly the path any source must take (register, propose, approve
   against independently known values). 406 tests, all deterministic.
2. **Blind unfamiliar source.** Before any kernel code was finished, a separate agent that had no access to this repository or to the
   kernel's data model invented an unfamiliar telemetry device and wrote its vendor spec, payloads and ground truth *outside* the
   repo. Only file names and hashes came back; they are in `s3-blind-manifest.sha256` (committed before this freeze). The implementer
   has not read the content. (Disclosure: the file list shows that two payloads have identical bytes, i.e. one is an exact retransmission.)
3. **Freeze.** Commit `2c65b46` (tag `evidence-kernel-freeze`) marks the kernel as it stood at the end of stage 1. The tag exists in the original session's clone but could not be pushed (the cloud git proxy refused tag refs); recreate it with `git tag evidence-kernel-freeze 2c65b46`.
4. **Stage 2 - accommodate S3.** Write an adapter, a mapping, fixtures and tests for S3, touching only `src/guppi/sources/` and `tests/`.
   Check: `git diff evidence-kernel-freeze -- src/guppi/kernel` must be empty.
   **If S3 cannot be accommodated without a kernel change, the change goes in a separate, labelled commit, gets a row in the ledger below,
   and the hypothesis is reported as falsified as stated. It is not patched quietly.**

## Pre-registered expectations

Written before reading S3. Each is a place I expect the architecture to be weak or the experiment to be limited.

| # | Expectation |
|---|---|
| P1 | A change in a field's meaning that stays in range and carries no version marker cannot be detected by the kernel; only disagreement with another source can reveal it. |
| P2 | `source_id` is a *claimed* identity. There is no transport authentication, so spoofing is out of scope. |
| P3 | A policy-free kernel (never picks a winner between sources) will over-dispute under slow polling; resolution policy must live with consumers. |
| P4 | **A source whose only time base is relative (e.g. uptime) cannot produce valid evidence, because adapters are stateless pure functions of one payload. This is the most likely thing to force a central change and so falsify the hypothesis.** |
| P5 | Conformance cases and approvals are supplied and recorded by an unauthenticated actor; real authority is Milestone D. |
| P6 | The container's SQLite (3.45.1) is older than the report's required 3.51.3; WAL is avoided entirely and the report's fix cannot be confirmed here. |
| P7 | Pinning adapter source hashes makes semantics integrity-checked but brittle to harmless refactors. |
| P8 | "Nothing arrived" and "arrived but quarantined" are distinguishable only through reason codes, not through the status value. |

## Deliberate deviations from the reports' spec

| Spec item | Here | Why |
|---|---|---|
| `confidence` on a state projection | omitted | there is no calibrated basis; a number would be false precision |
| `uncertainty`, `privacy`, `trace_id` on an observation | omitted | nothing in this experiment can use them; OpenTelemetry was excluded as an unneeded dependency |
| `acquisition_error` evidence | not implemented | it changes nothing in a projection (staleness already follows from the validity window) |
| separate `validated` mapping state | folded into approval | conformance against known values is *required to approve*, so there is no approvable-but-unvalidated state |
| PROV-O provenance | an "interpretation" row per derivation (a PROV-style activity) | full PROV-O serialisation adds nothing the chain `observation -> interpretation -> raw -> mapping -> approval` does not already give |
| statuses | all six implemented; `estimated` is *rank-free* | ranking measured above estimated would be a hidden trust winner |
| (not in spec) | hash-chained ledger, `seq` as knowledge time, adapter code pinning, allow-listed targets | found necessary by an independent red-team of the design |

## Environment

Python 3.11.15, SQLite 3.45.1 (below the report's 3.51.3), pytest 9.1.1 (the only dependency, dev-only). No network, no LLM, no live system.

## Central-change ledger

Every change to `src/guppi/kernel/` after the freeze must appear here with its reason. The expected state for this experiment is *no rows*.

| # | Commit | Kernel files changed | Why it was unavoidable |
|---|---|---|---|
| - | (freeze) | none after this point | - |
| 1 | `3ca54e0` (`CENTRAL CHANGE #1`) | `src/guppi/kernel/project.py` | **Finding F3.** Batched payloads (one CW-3 frame carries up to 8 samples) exposed a defect in the projection rule: every invalid observation was ordered by *receipt* time, so one bad early sample in a batch outranked the valid samples taken after it and the target read INVALID until the next frame. Not detectable with single-claim payloads. No adapter-side workaround exists (an adapter must not make trust decisions or drop invalid evidence). Fix: an observation is placed at the instant it claims unless its *timestamp* is the defect (missing / zone-less / ahead of receipt). |
| 2 | `293de46` (`CENTRAL CHANGE #2`, F1) | `src/guppi/kernel/__init__.py`, `src/guppi/kernel/contract.py`, `src/guppi/kernel/interpret.py`, `src/guppi/kernel/kernel.py`, `src/guppi/kernel/project.py`, `src/guppi/kernel/store.py` | **Finding F1, approved fix.** The frozen contract could express an event time only as an instant on the source's clock, so a clockless CW-3 frame was unusable. Added: a receipt-relative claim (`Claim.before_receipt`), a per-mapping `max_delivery_delay_seconds`, an event-time *interval* per observation with an explicit `time_basis` (device_clock / receipt_bounded / none), kept separate from `received_at_us`; the projection reasons over intervals (order only where established, freshness fresh / expired / uncertain, `uncertainties`, `observed_window`, `actionable`). Store schema version 1 -> 2. Not expressible outside the kernel: the receipt instant is kernel-trusted and adapters never see it. |
| 3 | `a7fe532` (`CENTRAL CHANGE #3`, F2) | `src/guppi/kernel/contract.py`, `src/guppi/kernel/interpret.py`, `src/guppi/kernel/kernel.py`, `src/guppi/kernel/project.py`, `src/guppi/kernel/store.py` | **Finding F2, approved first step.** The frozen contract could not say that a field's meaning is unconfirmed, could not hold two meanings for one schema version over different periods, did not record what an approval rested on, and kept only the interpreted value. Added: the value and unit as reported beside the interpretation; `SourceMapping.revision` (unique per source and schema version) and a receipt-time validity period (gate `OUTSIDE_MAPPING_VALIDITY`; approval refused only for *overlapping* periods; `reinterpret` refused outside the period); required per-case provenance, recorded in approval and denial events; `TargetSpec.requires_corroboration` -> `MEANING_UNCORROBORATED`, which blocks `actionable` unless an agreeing source without the mark supports the answer; conformance judges only what a mapping authorises and refuses a case that expects nothing. Store schema 2 -> 3. **None of this detects a silent change of meaning** (see F2). |
| 4 | `CENTRAL CHANGE #4` (review finding 1) | `src/guppi/kernel/interpret.py`, `src/guppi/kernel/kernel.py` | **Approval with partial evidence.** A three-target mapping was approved on evidence for one target: conformance checked each case, never that the cases cover the mapping. Now every allow-listed target, and every accepted unit of a numeric target, must be exercised by a reproduced independently known value (a numeric unit not only at zero); gaps are conformance failures, recorded in the denial. Approval and denial events carry a coverage map. An adapter's pinned identity now includes its configuration, so a re-routed instance cannot inherit an approval its evidence never covered. |
| 5 | `CENTRAL CHANGE #5` (review finding 2) | `src/guppi/kernel/interpret.py`, `src/guppi/kernel/kernel.py`, `src/guppi/kernel/project.py`, `src/guppi/kernel/store.py` | **Derived state authoritative after a restart.** An observation edited in the file was served as KNOWN and actionable after reopening, while the ledger verified. Now nothing derived is persisted: derived tables are per-connection (TEMP) and rebuilt at every open from `derivation` records (the full content of each derivation, appended in the same transaction). Opening refuses a file that fails `integrity_check`, whose schema differs from the installed one, or whose chain is broken, and refuses malformed or misplaced records. A running kernel refuses to write after a foreign append, and re-checks raw bytes it reads back. `rebuild_into` re-derives every record from the evidence (recorded adapter fingerprints and skew make it faithful) and is all-or-nothing. Projections surface received-but-uninterpreted payloads. Store schema 3 -> 4. |
| 6 | `CENTRAL CHANGE #5, review fixes` | `src/guppi/kernel/contract.py`, `src/guppi/kernel/interpret.py`, `src/guppi/kernel/kernel.py`, `src/guppi/kernel/project.py`, `src/guppi/kernel/store.py` | **Defects in #4/#5 found by the adversarial implementation review.** A second kernel on one file answered from derived state frozen at open while claiming the newer horizon (now: verified catch-up before every read, and a kernel that has seen another writer only reads); the schema check's ANALYZE exemption matched any object named like `sqlite_stat*` (now: the four statistics tables, by exact name); a raw rewritten with recomputed hashes passed read-back (now: the successor's link is checked); reconciliation could not use an older adapter version (now: `archived_adapters`, by fingerprint); `repr()` made untyped invalid values unreproducible (now: canonical JSON or a type name); text SQLite cannot store crashed derivation after the raw committed (now: ADAPTER_ERROR / no declared version); rule 8 counted superseded observations, hiding a payload reinterpreted into quarantine. |
| 7 | `CENTRAL CHANGE #4, review fixes` | `src/guppi/kernel/contract.py`, `src/guppi/kernel/interpret.py`, `src/guppi/kernel/kernel.py` | **Defects in #4 found by the implementation review.** A unit that converts with an offset was approved on one reading (a wrong Fahrenheit conversion passed), and the zero rule refused a valid 0 F reference (now: an offset unit needs two distinct values, a scaled unit one non-zero value). The adapter identity missed the class (a different class from the same module inherited the approval), inherited code, slot-held configuration and order (now: class, every module in the hierarchy, all instance attributes, typed and ordered; unencodable configuration is refused). An adapter that changed its own state while being exercised was approved and then quarantined everything (now: denied). |


---

# Round 2 (after review): F1 and F2 changes, F3 review, review items

Written after the reviewer's decisions on round 1: F1, authorise a narrow receipt-time solution; F2, begin addressing semantic drift
without claiming to solve it; F3, keep the fix and show it is general. Round 1's results follow this section unchanged except for
marked corrections.

## Verdict, updated

**The no-change hypothesis is falsified, three times over.** CENTRAL CHANGE #1 (F3) was forced by a defect. #2 (F1) and #3 (F2)
were approved extensions: the frozen contract could not express what the unfamiliar source needed. All three are separate commits
with ledger rows. What survived: the envelope's shape (ledger, interpretation, observation, projection), the governance path, the
quarantine gates, and source-blindness. The kernel still has no source-specific code (AST test). Schema version 1 -> 3, and every
public type gained fields.

## F1: resolved by CENTRAL CHANGE #2 (`293de46`)

- **Two concepts, kept apart.** `received_at_us` is ingestion time on GUPPI's clock: when GUPPI observed the data. A claim's event time
  is now an interval `[observed_earliest_us, observed_latest_us]` with an explicit `time_basis`:
  - `device_clock`: an instant;
  - `receipt_bounded`: the source said only "this long before you received it";
  - `none`: no usable time, so the observation is invalid.

  `observed_at_us` stays NULL for a clockless claim: no physical instant is invented.
- **The bound.** latest = receipt - the source's own offset. earliest = latest - the mapping's declared `max_delivery_delay_seconds`,
  or unknown if no bound is declared.
  - For the CW-3 the bound is 120 s: vendor section 9's retransmission limit (90 s) plus 30 s transit. This is recorded as an
    operator assumption.
  - `test_LIMIT_a_delivery_slower_than_declared...` shows that if delivery took longer, the window is wrong and nothing can reveal it.
- **Order is never invented.** Two reports are ordered only when one's earliest time is after the other's latest, or when both came in
  one payload: one unknown delivery delay shifts both, so the source's own offsets order them. Otherwise, disagreeing reports give
  `ORDER_UNCERTAIN` and the target reads DISPUTED.
- **Freshness is judged on the whole interval.**
  - *Fresh*: even the earliest time is within the TTL.
  - *Expired*: even the latest time is past it.
  - Otherwise `FRESHNESS_UNCERTAIN`: the claim can contradict an answer but never support one.

  A report that may or may not have happened by the query instant (retrospective queries only) is treated the same way, and it cannot
  supersede an older report either.
- **Projections say what they rest on.** `uncertainties` is a subset of {`EVENT_TIME_BOUNDED`, `ORDER_UNCERTAIN`,
  `FRESHNESS_UNCERTAIN`, `MEANING_UNCORROBORATED`}. `observed_window` gives the event-time window the answer rests on.
  `actionable` is true only for KNOWN with no action-blocking uncertainty; a bounded time alone does not block.
- **CW-3 frames 23 and 24 (no device clock).** The 20 claims that round 1 stored as invalid are now valid and bounded. Each window
  contains the ground truth's true sample time, and every value matches the ground truth. Device 2E90B4 reads KNOWN, actionable,
  with `EVENT_TIME_BOUNDED`. Without the declared bound the same frame cannot be ordered against frame 21's clocked readings: the
  target reads DISPUTED, not actionable.
- **Reconciling the expected failure.** Round 1's strict `xfail`
  (`test_vendor_sanctioned_receipt_anchoring_would_make_the_clockless_frame_usable`) asserted that the clockless frame's rows are valid.
  That now holds, but as a bounded interval rather than the exact instant the old test implicitly hoped for, so the `xfail` was deleted,
  not flipped. In its place:
  - `test_F1_clockless_frames_are_usable_with_a_bounded_time_never_an_invented_instant`;
  - `test_F1_each_bounded_window_contains_the_true_sample_time_and_the_values_match_the_ground_truth`;
  - `test_F1_after_a_clockless_frame...`;
  - `test_F1_without_a_declared_delivery_bound...`.

  The `TB=0` test now expects bounded, valid claims. **The suite has no `xfail` left.**
- **Clockless, delayed and batched evidence** has 46 generic tests in `tests/kernel/test_time.py`, not tied to the CW-3. They include a
  **soundness check against every exact-time world**. Each payload's unknown delay is enumerated, including delays that put a sample
  exactly at the query instant. The independent exact-time oracle from round 1 then judges each world.

  The interval projection must:
  - never be actionable unless every world is KNOWN with agreeing values;
  - never say KNOWN if any world is DISPUTED;
  - never say DISPUTED unless some world is DISPUTED or the worlds differ;
  - say UNKNOWN only if every world does.

  This check **found a real defect before the commit**: a report straddling a retrospective query instant was silently dropped, which
  could yield an actionable KNOWN that some consistent world contradicts. Fixed, with tests.

## F2: a first step (CENTRAL CHANGE #3, `a7fe532`), and the limitation that remains

**What was added (kernel):**
1. **Reported value beside interpretation.** The value and unit exactly as reported are stored beside the mapping's interpretation
   (`observation.reported_value` / `reported_unit`). "The device said 42 `PWR_count`" and "the mapping says 42 %" are separate facts.
2. **Explicit mapping revisions.** `SourceMapping.revision` is unique per (source, schema version) and never reused, so a changed
   meaning is a new revision, never an edit. Each observation records its mapping, and through it the revision.
3. **Validity periods on receipt time** (GUPPI's clock, not the device's): `valid_from` / `valid_until`, half-open.
   - A payload is interpreted only by a mapping valid when it was received; otherwise it gets `OUTSIDE_MAPPING_VALIDITY`.
   - Two meanings for one schema version may coexist only over disjoint periods.
   - `reinterpret` refuses to apply a meaning outside its period.
4. **Validation provenance.** Every conformance case must state where its independent values came from. Approval and denial events
   record each case's provenance, payload hash, receipt time and number of expectations, plus the mapping revision; `explain()`
   shows them. Conformance judges only what a mapping authorises, and refuses a case that expects nothing.
5. **`TargetSpec.requires_corroboration`.** This is the operator's declaration that a field's meaning is not independently checked
   while the source runs.
   - Observations from such a target carry `MEANING_UNCORROBORATED`.
   - A KNOWN answer resting only on such observations stays visible, says so, and is **not actionable**.
   - An agreeing source *without* the mark corroborates it. Two marked sources do not corroborate each other.
   - A disagreeing marked source still disputes.

**What it does to the silent change.** The CW-3 power targets are declared `requires_corroboration`, because PWR's meaning has
already changed once.

*Before anyone finds the change*, the kernel still admits the 7 wrong idle readings. Right after frame 32 the target reads
KNOWN 42 % (truly about 1.7 %), but now with `MEANING_UNCORROBORATED` and `actionable = False`. The wrong value is explicit about
its uncertainty and authorises nothing; it is still wrong.

*After an independent measurement finds the change* (frame 31 measured: PWR is watts), the operator can split the history by
receipt time and re-derive it without editing anything:
1. **Up to the last measured-good frame (19):** the documented meaning.
2. **From there until the first measured-bad frame (31):** a revision with PWR left unauthorised. Nobody knows which meaning applied,
   so neither is assigned; the other fields of those frames stay valid.
3. **From frame 31 on:** watts. These are still `MEANING_UNCORROBORATED`, because one measurement does not make a meaning stable.

The record of what was believed before the response is intact (bitemporal query), and the hash chain verifies.
`test_F2_once_found_by_independent_measurement...` runs this end to end.

**Validity windows do not solve this problem.** They encode a finding someone made by other means; they detect nothing and cannot say
when a change happened. The gap between the last good and first bad measurement must stay explicitly unknown, and a window chosen
too wide silently re-admits the error. The corroboration mark depends on an operator declaring it; a field nobody marks has no
protection at all. That is the case today for the CW-3's current, voltage and temperatures.

**Regression fixtures.**
- `tests/fixtures/regression/cw3_pwr_silent_change.json` pins every firmware-2.x PWR sample (64: 34 control, 30 silent change) and the
  kernel's verdict under the documented meaning. For each sample it records: count, true state and watts, documented-meaning watts,
  IC, VL, V x I, and the reported value. A change in it must be deliberate (regenerate with `S.pwr_regression` in
  `tests/s3_support.py`, review, commit).
- `test_F2_minimal_regression_one_count_two_meanings_no_difference_in_the_bytes` reduces the change to its core: the same bytes
  before and after mean 1050 W or 42 W.

**What can and cannot be detected without independent measurements**

| Kind of change | Detectable from the payloads alone? | This kernel today |
|---|---|---|
| Meaning changes and the version marker changes | yes | quarantined (`schema_version_unknown`) until a mapping for the new version is approved |
| Format or unit tag changes | yes | `adapter_error` / `unit_not_accepted` |
| Meaning changes, values leave the declared range | per value only | the 23 running samples: invalid (`value_out_of_range`); nothing says *why* |
| Meaning changes, values stay in range | **no** | the 7 idle samples: admitted; marked `meaning_uncorroborated` and non-actionable only because the operator declared PWR so |
| Meaning changes in a field nobody marked | **no** | admitted silently, exactly as in round 1 |
| *When* the change happened | **no**; at best bracketed between two independent measurements | the operator records the bracket as a validity period with an explicit gap |
| Inconsistency with other fields of the same frame (PWR vs V x I) | in principle, as a **consistency** check; same device, so not independent | not implemented (Milestone B) |
| A change that alters all related fields consistently, or that lowers values (W to kW) | no, not even with cross-signal checks | needs an independent instrument |

**Milestone B acceptance tests carried forward (F2).** These are written so they can be checked against the regression fixture. The
data side of B-F2-1 is already checked (`test_F2_evidence_for_milestone_B_cross_signal_check_on_the_regression_fixture`): one count
(25 W) of quantisation allowance is necessary (without it idle *control* samples false-alarm) and sufficient.

| # | Acceptance test |
|---|---|
| B-F2-1 | A declared cross-signal expectation "real power cannot exceed V x I (+ one PWR count)" evaluated over the fixture flags **all 7** in-range silent-change samples and **none** of the 34 control samples. A flagged interpretation becomes *contradicted* evidence with its own provenance (rule, rule version, signals used), not a silent drop. |
| B-F2-2 | The same expectation is declared to bound only from above. A synthetic downward change (W to kW) passes it, and the system still reports that interpretation as uncorroborated, never as corroborated by the check. |
| B-F2-3 | With an independently registered meter source for the same compressor, agreement within tolerance corroborates PWR (actionable) and disagreement disputes it. This needs a declared relation between different properties (% of nameplate x nameplate = W); today the kernel only compares like with like. |
| B-F2-4 | When a check starts failing, the system reports the change-point bracket on receipt time (last consistent, first inconsistent) and *proposes*, never applies, the split this repo's operator-response test applies by hand. |
| B-F2-5 | Invariant: no interpretation that is contradicted (B-F2-1) or uncorroborated (`MEANING_UNCORROBORATED`) can make a projection `actionable`. |
| B-F2-6 | The regression fixture's kernel verdicts change only by deliberate regeneration (exists: `test_F2_regression_fixture_for_the_silent_PWR_change_is_unchanged`). |

## F3: why CENTRAL CHANGE #1 is general, not CW-3-specific

- **The rule says nothing about any source.** An observation is placed at the time it claims unless that time is itself the defect
  (missing, zone-less, ahead of receipt); then it is placed at receipt. The frozen rule wrongly treated "the *value* is invalid" as
  "the *time* is untrustworthy". The fix separates the two, in source-blind code. The AST stability test shows the kernel has no
  source names, literals or imports.
- **Correction to round 1.** Round 1 said the defect was "exposed only by batched payloads" and could not be shown by single-claim
  sources. That was wrong. Any source triggers it when a value-invalid reading is *delivered late*, after a newer valid one:
  `test_a_value_invalid_late_arrival_is_placed_where_it_was_observed_not_where_it_arrived` does it with the known thermostat S1, one
  claim per payload. Round 1's scenarios simply never delivered an invalid reading late. Batching makes the situation unavoidable,
  since every CW-3 frame delivers old samples late by construction, which is why the CW-3 exposed it first.
- **Tests that kill the pre-change rule (mutant M25) using only the kernel suite** (no CW-3 involved; verified by applying M25 and running
  `pytest tests/kernel`: 22 failing cases):
  - all 10 chunks of the differential oracle over random S1/S2 histories (the oracle was corrected in the same commit; it had encoded
    the same wrong rule, which is why it missed the defect);
  - the two S1/S2 projection tests above;
  - the four soundness-check chunks over random generic batches;
  - the new `test_F3_generality_*` tests, which use a generic batched source with both device-clock and clockless samples, under both
    canonical and permuted identifiers.
- It stays recorded as a **falsification of the no-change hypothesis** (ledger row 1). The regression tests are retained.

## Mutation testing, reproducible from the repository

`tools/mutation_check.py` holds the catalogue and the procedure:

```
python3 tools/mutation_check.py              # every mutant, one worker per CPU
python3 tools/mutation_check.py --only F2    # a subset by name
python3 tools/mutation_check.py --list       # the catalogue
```

**How each mutant is run.**
- It is applied to a temporary copy of the working tree, never the checkout. The unmutated baseline must pass first.
- `.git` is not copied, so the ledger/freeze-diff test skips: each mutant must be killed by a *behavioural* test.
- Each mutant's text must occur exactly once, so a stale catalogue fails loudly instead of silently testing nothing.
- The tool exits non-zero if any mutant survives or fails to apply.

**Result** (`python3 tools/mutation_check.py --jobs 4`; baseline in the scratch copies: 600 passed, 2 skipped, where the two skips
are the git-dependent tests): **59 mutants, 58 killed, 1 equivalent.**

| Group | Mutants | Killed |
|---|---:|---:|
| ledger (store) | 4 | 4 |
| ingest gates and claim validation | 8 | 8 |
| governance | 2 | 2 |
| projection, original rule table (incl. M25, the pre-F3 rule) | 11 | 11 |
| F1, receipt-bounded time | 13 | 12 + 1 equivalent |
| F2, meaning | 10 | 10 |
| CW-3 adapter and mapping | 11 | 11 |

- **M46 is equivalent: it survives, as it should.** It removes `FRESHNESS_UNCERTAIN` from the set of uncertainties that block
  action. That cannot change behaviour, because a KNOWN answer never carries `FRESHNESS_UNCERTAIN`: freshness-uncertain claims
  never support an answer. The tool runs it anyway and fails if it is ever killed (the equivalence claim would then be wrong). The
  soundness check pins the invariant. The unreachable entry is listed under unnecessary complexity below.
- **Round 1's mutant M26** ("time-defective rows keep their claimed time") **no longer exists.** Since F1 the projection never
  sees a defective claimed instant: the store leaves the interval empty for such rows. Every other round-1 mutant was re-targeted
  at the current code.
- **Five of the eleven CW-3 adapter mutants (M27-M29, M31, M32) die by error, not by a specific assertion.** The shared
  onboarding fixture fails, because approval refuses the mutated meaning. That is coarse, but it is a kill.
- **Mutants are chosen, not exhaustive.** A kill shows that a test notices that break, not that coverage is complete.

## Why the kernel grew to about 1,500 lines, and what is unnecessary

Line counts: "code" means lines with executable tokens outside docstrings; DDL and SQL strings count as code.

| | total | code | docstrings | blank |
|---|---:|---:|---:|---:|
| plan estimate | 700-900 | | | |
| kernel at the freeze (`2c65b46`) | 1,516 | 1,143 | 123 | 242 |
| kernel now (after F1, F2) | 1,741 | 1,315 | 146 | 259 |
| sources now (3 adapters + wire helper) | 413 | 284 | 63 | 69 |
| tests now | 3,643 | 2,657 | 157 | 782 |

**Where the 1,143 code lines at the freeze went (approximate):**

| File | Code lines | What they hold |
|---|---:|---|
| `store.py` | 179 | 80 lines of DDL (6 tables, CHECK constraints, append-only triggers on every table, the seq guard), about 45 for the hash chain, about 40 for connect, transactions and diagnostics |
| `contract.py` | 275 | about 70 for enums and about 30 reason codes, about 110 for self-validating declarations, about 70 for exact value encoding and JSON round trips of every declaration |
| `interpret.py` | 213 | gates, claim validation, value checks, conformance, adapter fingerprinting |
| `kernel.py` | 291 | governance about 105, ingest/derive/reinterpret about 85, the read and audit API (events, quarantine, explain, rebuild, diagnostics) about 65 |
| `project.py` | 173 | the rule table about 110, loaders about 50 |

**Why the estimate was low.** It was made before the red-team, and the hardening adopted from it was never re-priced: the hash chain and
REPLACE guard, triggers on every table, adapter code pinning, allow-lists, the conservation check, and typed exact value encoding
(about 250 lines together). Making every refusal explicit, with a reason code and a message, costs about 80 more. Storing every
declaration in the ledger as JSON, so the ledger alone can rebuild everything, costs about 60 more.

**Unnecessary or doubtful complexity, ranked by how confidently I would cut it.** None of it is cut in this PR; it is listed for
your decision.

| # | Item | Size | Why it is doubtful |
|---|---|---:|---|
| 1 | The `estimated` status and `Basis` | about 15 kernel lines, about 10 tests | No source in the experiment produces estimates except one synthetic test source; it tests a rule nobody needs yet. |
| 2 | Append-only triggers on the *derived* tables | small code, many test cases | The derived tables are rebuildable from the ledger by design. Protecting them adds triggers and test surface without protecting evidence. |
| 3 | Adapter code pinning by module sha256 | about 25 lines, two gate reasons | It is refactor-brittle (P7), and it forced the F2 operator response to install a second adapter under a new reference. A declared adapter version string would be simpler; whether code identity is worth enforcing is a Milestone D question. |
| 4 | `may_postdate_now` handling in the projection | about 10 lines and one subtle rule | It exists only for retrospective queries (query instant before a receipt). Forbidding those would remove it, at the cost of a less general `project()`. |
| 5 | `SourceMapping.revision` | about 10 lines | It overlaps with `mapping_id`, which already identifies a meaning immutably. It earns its keep only as a human-readable name and through the never-reuse rule. |
| 6 | `TimeBasis.NONE`, `observed_window`, and `FRESHNESS_UNCERTAIN` in the action-blocking set | about 8 lines | `NONE` is implied by an invalid time, and `observed_window` is presentational. The blocking entry is unreachable: a KNOWN answer never carries that uncertainty. Mutant M46 proves it, and a test pins the invariant. |
| 7 | Test redundancy | | `test_projection` repeats cases the differential oracle already covers. Running every test under both canonical and permuted identifiers doubles runtime, not lines. |

Not doubtful, in my judgement: exact numerics (float broke a tolerance boundary in a spike), the hash chain (the only tamper evidence once
triggers are dropped), `seq` as knowledge time, and the conservation check (it is what makes "nothing is overwritten" checkable).

## SQLite: what was actually tested

- **Runtime:** SQLite **3.45.1** (via Python 3.11.15's `sqlite3`), recorded by `diagnostics()` and asserted by a test.
- **File databases** (about 55 tests use `tmp_path` files): `journal_mode` is forced to **DELETE** on every connect. A test asserts
  this, including for a file that was created in WAL mode. `synchronous` is at the default, `2` (FULL); `foreign_keys` and
  `recursive_triggers` are ON.
- **In-memory databases** (`:memory:`, used by the differential oracle, the soundness check and the CW-3 tests): `journal_mode` is
  **memory**, so durability is not exercised there at all.
- **WAL was never enabled on any database this kernel opened, so nothing about WAL was verified.** In particular the report's
  requirement of SQLite >= 3.51.3 (a WAL-reset fix) is **not verified**: this runtime is older, and WAL is avoided rather than tested.
- **Crashes are simulated, not real.** Crash-safety tests raise exceptions inside a transaction in one process. There is no
  power-loss, kill -9 or filesystem fault testing, and no concurrent writers.

## Kernel diff since the freeze

`docs/experiments/01-kernel-diff-since-freeze.patch` is the exact output of `git diff 2c65b46 -- src/guppi/kernel`.
`test_the_committed_kernel_diff_is_exactly_the_kernel_diff_since_the_freeze` keeps it honest: it must equal the working tree's diff.

```
 src/guppi/kernel/__init__.py  |   4 +-
 src/guppi/kernel/contract.py  |  77 ++++++++++++++--
 src/guppi/kernel/interpret.py |  69 +++++++++++---
 src/guppi/kernel/kernel.py    |  50 +++++++---
 src/guppi/kernel/project.py   | 209 ++++++++++++++++++++++++++++++------------
 src/guppi/kernel/store.py     |  14 ++-
 6 files changed, 324 insertions(+), 99 deletions(-)
```

| Central change | Commit | Files |
|---|---|---|
| #1 F3, defect | `3ca54e0` | `project.py` |
| #2 F1, approved | `293de46` | `__init__.py`, `contract.py`, `interpret.py`, `kernel.py`, `project.py`, `store.py` |
| #3 F2, approved | `a7fe532` | `contract.py`, `interpret.py`, `kernel.py`, `project.py`, `store.py` |

## Commands executed for this round, and results

```
python3 -m pyflakes src tests tools                                   # clean
python3 -m pytest -q -p no:cacheprovider                              # 602 passed (0 skipped, 0 xfailed), ~40 s
for s in 0 1 2; do PYTHONHASHSEED=$s python3 -m pytest -q -p no:cacheprovider; done   # 602 passed, each seed
python3 tools/mutation_check.py --jobs 4                              # 59 mutants: 58 killed, 1 equivalent (M46), exit 0; 7 min 53 s on 4 CPUs
git diff --stat 2c65b46 -- src/guppi/kernel                           # see above
# F3 generality, by hand: apply M25 in a scratch copy, then
python3 -m pytest -q tests/kernel                                     # 22 kernel-only test cases fail (listed in the F3 section)
```

| Module | Tests | Module | Tests |
|---|---:|---|---:|
| kernel/test_contract | 51 | kernel/test_quarantine | 62 |
| kernel/test_ingest | 74 | kernel/test_registration | 39 |
| kernel/test_invariants (oracle) | 61 | kernel/test_replay | 12 |
| kernel/test_meaning (F2) | 36 | kernel/test_store | 40 |
| kernel/test_projection | 89 | kernel/test_time (F1, F3 generality) | 54 |
| test_contract_stability | 7 | test_unfamiliar_source (CW-3) | 77 |

Environment: Python 3.11.15, SQLite 3.45.1, pytest 9.1.1, Linux, 4 CPUs. Every test is deterministic: fake clock, fixed fixtures,
seeded randomness.

## Known limitations (round 2)

- **F2 is not solved.** Seven wrong readings are still admitted; they are marked and non-actionable only because PWR was declared
  uncorroborated. An unmarked field has no protection. Cross-signal checks and independent instruments are Milestone B (above).
- **The F1 lower bound is an assumption.** It is only as good as the declared delivery bound, and is unknown without one. A device clock
  that is wrong but within 300 s of receipt is still trusted as an instant.
- **Corroboration is like-for-like only.** It needs a second source for the same (resource, property); no such source exists for
  compressor power.
- **Store schema 3 cannot open older ledgers.** A version-1 or version-2 file is refused, not migrated. That is acceptable for an
  experiment, not for a deployment.
- **Unchanged from round 1:** one unfamiliar source (n = 1); the same author for kernel, tests and oracle; the same model family for
  the blind vendor; unauthenticated actors and source identities; single process; no performance or long-horizon data; a ledger that
  is tamper-evident, not tamper-proof; and mutants I chose, not a coverage proof.

## Decisions for you (round 2)

1. **Cut list.** Items 1-2 of the table above (`estimated`; triggers on derived tables) I would cut now. Items 3-4 (adapter code
   pinning; retrospective-query handling) need a judgement about Milestone D and about whether `project()` should answer questions
   about instants before a receipt.
2. **CW-3 delivery bound (120 s).** It is my reading of the vendor's section 9 plus a 30 s transit allowance. Confirm it, or supply
   a measured figure.
3. **Milestone B.** Accept or amend acceptance tests B-F2-1 to B-F2-6 as the definition of done for cross-signal validation.
4. **SQLite.** Run on a build >= 3.51.3, and decide whether WAL is wanted at all, before relying on any durability claim.

---

# Round 1 results (written after stage 2; kept as written, corrections marked)

## Verdict

**The hypothesis is not satisfied as stated: one change to central kernel logic was required** (CENTRAL CHANGE #1, ten lines in
`project.py`). *[Round 2: two more central changes, #2 and #3, approved by the reviewer; see "Round 2".]* It is satisfied in every other respect the report lists, with two qualifications that matter more than the verdict
(F1 and F2 below).

| The report's success criterion | Outcome |
|---|---|
| Raw evidence remains intact | **Met.** 35 vendor frames stored byte-exact, including the 2 unreadable ones; the hash chain verifies; the ledger rebuilds identically. |
| Unknown semantics never become trusted state | **Met until meaning was explicitly approved; then see F2.** Before approval: 35/35 frames quarantined, 0 observations. A wrong reading of `PWR` was refused by independently measured values. |
| Stale / conflicting states remain explicit | **Met.** Stale, disputed, invalid and unknown each carry their evidence and a reason code; nothing is overwritten (conservation is checked on every projection). |
| New-source support requires adapter/schema code only | **Not met once** - F3 (below). Otherwise met: one new file under `sources/` plus tests; schema and public API untouched. |
| Every derived state links back to evidence | **Met.** `explain()` walks observation, interpretation, raw bytes, source registration, mapping, approval. |

Against the report's stop conditions: no central schema redesign, no overwritten contradiction, no evidence without provenance.
"Unknown data silently becomes trusted" did **not** happen for unknown *fields*, but a close cousin did for a silent *change of meaning* (F2).

## What was run

| | |
|---|---|
| Tests | **490** (489 pass, 1 expected failure that documents F1). ~24 s. Identical results under `PYTHONHASHSEED` 0, 1 and 2. |
| By module | contract 37 - store 40 - registration 39 - ingest 74 - quarantine 62 - projection 89 - replay 12 - invariants 61 - contract stability 6 - **unfamiliar source 70** |
| Differential oracle | an independent, naive re-implementation of the projection rules vs the kernel over **300 seeded random histories x 3 horizons x 6 query instants = 5,400 comparisons**; every status is reached, so it cannot pass vacuously |
| Replay | rebuilding from the ledger alone reproduces every derived table and **375** (instant x horizon x property) answers; deliberately vandalised derived tables are recovered from the ledger |
| Mutation check | *[Round 1, a scratch script; superseded by `tools/mutation_check.py`, see round 2.]* 34 deliberate breaks, each applied to a scratch copy and run against the whole suite: 26 in the kernel, 8 in the S3 adapter/mapping. **33 were killed on the first run; 1 survived** (M33: the terminator check disabled) because my "no terminator" frame test was rejected for a different reason (the slicing happened to eat a CRC digit). I added a case that only the terminator check can refuse (a valid frame ending in a junk byte) and re-ran it: killed. A targeted check also showed that my first batch test did **not** guard CENTRAL CHANGE #1 (equal timestamps hid the difference); fixed and re-verified. Several S3 mutants were killed by the shared onboarding fixture failing, not by an individual assertion. Mutants are ones I chose: this shows the tests notice those breaks, not that coverage is complete. |
| Code size | kernel 1,522 lines (including docstrings; my plan estimated 700-900), sources 380, tests 2,791 |

## The unfamiliar source, end to end

A separate agent, with no view of this repository, invented the **CompWatch CW-3 compressor monitor**: pipe-delimited ASCII frames with a
CRC-16, batched samples aged in 5-second ticks against a device clock counted from 2016-07-01, no unit tags anywhere, enumerated states,
undocumented extra fields, a firmware change that redefines `PWR`, and a *second* redefinition under an unchanged firmware marker.

| Stage | Result |
|---|---|
| Traffic arrives before anyone understands it | 35/35 frames quarantined `unregistered_source`; 0 observations; bytes preserved; the known sources' state unchanged |
| Identity registered, then a mapping proposed | still quarantined (`no_approved_mapping`): identity is not meaning, a proposal is not approval |
| `PWR` read naively as watts | **refused** by the independently measured frame (frame 6) |
| Approved against measured frames, per firmware generation | v1 on frames 6, 8, 12, 27; v2 on frame 19 |
| The post-change frame (31) offered as proof for v2 | **refused** |
| Explicit, recorded release of the 35 quarantined frames | 33 interpreted, 2 stay quarantined (`adapter_error`: frame 10 truncated, frame 13 fails its CRC); **948 observations: 843 valid, 105 invalid** |
| The 23 intelligible frames | match the vendor's ground truth exactly, after quantising to the device's documented resolution |
| Device clock months ahead (frames 22, 25) | 62 claims stored as invalid (`timestamp_ahead_of_receipt`); the device reads INVALID, not "last good reading" |
| Device with no clock (frames 23, 24) | 20 claims stored as invalid (`missing_timestamp`) - see F1. *[Round 2: valid, with receipt-bounded time.]* |
| Silent change of `PWR` (frames 30-35) | 23 out-of-range values caught; **7 wrong values admitted as valid** - see F2 |

## Findings

**F1 - receipt-anchored relative time is not expressible (pre-registered as P4; a capability gap, not a defect).**
*[Resolved in round 2 by CENTRAL CHANGE #2. The strict `xfail` described here no longer exists.]*
The vendor says that when a frame has no `TB` the receiver should anchor sample times to its own time of receipt. An adapter is a pure function of
one payload and the contract never invents a time, so those 20 claims are preserved but unusable. This is safe, and it is data the vendor calls good.
It did *not* force a central change (the safe behaviour needed none), so it is not counted in the ledger. A strict `xfail` test pins the gap.
A fix would be central: tell the adapter the receipt instant, or let a mapping declare an explicit time anchor.

**F2 - a silent change of meaning is only partly caught (pre-registered as P1; the report's stated defence does not hold).**
*[Round 2: a first step was taken (CENTRAL CHANGE #3). The change is still not detected; the wrong readings are now marked and non-actionable.]*
The report's defence against a firmware change of meaning is "schema versioning and rejection of unverified mapping". This vendor redefined `PWR`
(25 W counts, then percent of nameplate, then watts) and the second time did **not** change the firmware marker, so versioning has nothing to key
on. Range validation catches the large running values (1779-1912 against a 0-255 range). It cannot catch the idle values 40-46: those are valid
percentages, they are really watts, and the kernel admits all 7 of them. Right after frame 32 a live consumer sees the compressor "drawing 42 % of
nameplate" with status `known`; the truth is about 1.7 %. The kernel did exactly what its contract promises; the contract promises less than the
report's defence assumes. The honest remedies are outside this milestone: cross-signal plausibility expectations (PWR against IC x VL is
inconsistent by a factor of ~25), or mappings scoped to a window of frames (SQ/time), neither of which the evidence contract has.

**F3 - a defect in the frozen projection rule, exposed only by batched payloads (CENTRAL CHANGE #1).**
*[Correction, round 2: not only by batched payloads. Any value-invalid reading delivered after a newer valid one triggers it, including
from a single-claim source; see "F3: why CENTRAL CHANGE #1 is general".]*
My own rule ordered every invalid observation by receipt time. For a frame with an out-of-range *oldest* sample and valid *newer* samples, the
target read INVALID until the next frame even though its freshest report was valid. The two known sources send one claim per payload, and my
independent oracle encoded the same rule, so neither could show it; a real batching device did within an hour. No adapter-side workaround exists.
Fixed in a separate commit, declared in the ledger, and guarded by a regression test and a mutant. **Side effect worth knowing: the fix unmasks F2**
- before it, frame 32's early invalid samples hid the wrong idle value as INVALID, by accident.

**M1 - the vendor's materials disagree with themselves (not a kernel issue).** The device-derived assembly time is 6-13 s later than the ground
truth's "measurement instant" and tracks the gateway's receipt time to within about +/-2 s (the retransmission, frame 7, is the exception: same bytes, received
34 s later), which suggests the traffic was generated from receipt time. Either the device clock leads true time by seconds (invisible to the kernel and well inside its 300 s skew bound) or the materials are
inconsistent; I cannot tell which. Conformance *times* therefore follow the vendor's documented formula, and *values* come from ground truth. The
ground truth also says `fault`/`lockout` where the spec says alarm/"call present, no current".

## Assumptions that failed or weakened

| Assumption (source) | Status |
|---|---|
| "Schema versioning and rejection of unverified mapping" defends against a firmware change of meaning (report, simulation Case 6) | **Fails for unversioned changes (F2).** Holds only while the vendor bumps its marker. |
| The kernel's central logic need not change for a new source (the hypothesis) | **Failed once (F3).** The defect was latent in my design; a batching source exposed it. |
| An observation can be derived from one payload by a pure function (the adapter contract) | **Fails for receipt-relative time (F1).** |
| Independently known values suffice to establish a mapping | **Partly.** They caught two wrong meanings at approval, but cannot protect a mapping afterwards; and comparing to a *true* value needs the device's resolution modelled, and the vendor's own ground truth had a clock discrepancy (M1). |
| SQLite >= 3.51.3 is available (report) | **Unmet here (3.45.1).** WAL is avoided entirely; the report's fix could not be confirmed. |
| "A common envelope plus domain adapters is enough" (first-principles H1) | **Supported, with F1-F3 as the price:** schema, API and ledger untouched; one 10-line logic change; one capability gap; one limit. n = 1 source, so this is evidence, not proof. |

## Pre-registered expectations, scored

| # | Expectation | Result |
|---|---|---|
| P1 | in-range semantic drift without a version marker is undetectable | **Confirmed** (F2: 7 readings) |
| P2 | `source_id` is a claimed identity | **Holds, not tested.** Out of scope; one stream carries two devices and the frame's `ID` is the only identity. A device nobody onboarded cannot write (tested); a spoofed *onboarded* ID could. |
| P3 | a policy-free kernel over-disputes under slow polling | **Not exercised** (S3 has one source per target); no contrary evidence either |
| P4 | relative-time-only sources can't produce valid evidence; likely forces a central change | **Half right.** Unusable (F1) but it did not force a change; the central change came from somewhere I did not predict (F3). |
| P5 | approvals are unauthenticated | **Holds, by design** (an `actor` string); Milestone D |
| P6 | SQLite older than required | **Confirmed** |
| P7 | adapter-hash pinning is brittle | **Behaves as designed**; changed code is quarantined, never trusted; the brittleness cost was not felt in this experiment |
| P8 | "nothing arrived" vs "arrived but quarantined" visible only by reason code | **Confirmed**, and the reason code (`quarantined_payloads_from_mapped_source`) works |
| - | *(not predicted)* a latent defect in my own projection rule | **F3** |

## What this experiment cannot tell you

- **One unfamiliar source.** The finding rate (three findings, one central change) is an anecdote, not a rate.
- **Shared blind spots.** I wrote the kernel, its tests and the oracle; the oracle is independent code but not an independent mind, which is exactly how F3 got through.
  The blind author is the same model family. Blindness prevented tailoring, not shared bias.
- **Glimpse disclosure.** The returned file list revealed that two payloads share bytes (the retransmission) before I read anything.
- **Unmeasured:** performance, concurrency (single process, single writer), disk growth, long-horizon behaviour, hostile transport.
- **The ledger is tamper-evident, not tamper-proof.** Anyone who can rewrite the whole file and recompute the chain can forge history.
- **A "killed" mutant proves a test noticed that break, not that coverage is complete.** The mutants are ones I chose.

## Decisions for you (round 1; answered by the reviewer, see round 2)

1. **F1:** accept preserved-but-unusable, or authorise a central change (receipt instant to the adapter, or an explicit time anchor in the mapping).
2. **F2:** accept as the known limit of Milestone A and carry it into Milestone B as a requirement (cross-signal expectations), or add mapping validity windows now.
3. **F3:** keep the fix (it is one commit and can be reverted on its own), or revert it and treat F3 as a standing defect.
4. **SQLite:** run this on a build >= 3.51.3 before relying on any durability claim.

## Reproduce and review (round 1 state; for the current commands see round 2)

```
python3 -m pip install pytest
python3 -m pytest -q                                              # 489 passed, 1 xfailed
for s in 0 1 2; do PYTHONHASHSEED=$s python3 -m pytest -q -p no:cacheprovider; done
git diff --stat 2c65b46 -- src/guppi/kernel                       # kernel vs its freeze: exactly one file, project.py (CENTRAL CHANGE #1)
git tag evidence-kernel-freeze 2c65b46                            # optional: the tag was not pushed; this enables the one test that skips without it
git log --oneline 2c65b46^..                                      # the story, in order
sha256sum -c docs/experiments/s3-blind-manifest.sha256            # run inside tests/fixtures/s3: the blind materials are untouched
```
Suggested reading order: this file, `src/guppi/kernel/project.py` (the rules are in its docstring), `tests/test_unfamiliar_source.py`,
then `src/guppi/sources/compressor_monitor.py`.
