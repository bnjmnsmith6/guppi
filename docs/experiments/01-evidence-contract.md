# Experiment 01 - the evidence contract

**Status:** Milestone A closed. The owner accepted round 4 as the final Milestone A research report, subject to normal PR
review; nothing is merged without the owner's approval. **This is a synthetic-data research prototype, not a production-ready
or authenticated evidence system** (see "Milestone A close-out" below). Stage 1 (kernel) and stage 2 (unfamiliar source) are
done. The central-change ledger below records every kernel change since the freeze:
- #1 fixed a defect (F3);
- #2 and #3 were the reviewer-approved F1 and F2 changes;
- #4 and #5 are the two corrections an independent review required. Rows 6 to 8 record defects in them found by an
  adversarial review of the implementation; row 8 completes #5 (reconciliation at every open);
- #6 to #8 (rows 9 to 11) implement the reviewer's approved round-4 decisions. Rows 12 to 17 record defects in them found
  by the three independent reviews of round 4; row 18 is a performance fix with no change in behaviour. Milestone A's scope
  is now frozen.

Each round has its own section below, newest first; earlier rounds are kept as written, with corrections marked.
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
| 4 | `67107de` (`CENTRAL CHANGE #4`, review finding 1) | `src/guppi/kernel/interpret.py`, `src/guppi/kernel/kernel.py` | **Approval with partial evidence.** A three-target mapping was approved on evidence for one target: conformance checked each case, never that the cases cover the mapping. Now every allow-listed target, and every accepted unit of a numeric target, must be exercised by a reproduced independently known value (a numeric unit not only at zero); gaps are conformance failures, recorded in the denial. Approval and denial events carry a coverage map. An adapter's pinned identity now includes its configuration, so a re-routed instance cannot inherit an approval its evidence never covered. |
| 5 | `140bafe` (`CENTRAL CHANGE #5`, review finding 2) | `src/guppi/kernel/interpret.py`, `src/guppi/kernel/kernel.py`, `src/guppi/kernel/project.py`, `src/guppi/kernel/store.py` | **Derived state authoritative after a restart.** An observation edited in the file was served as KNOWN and actionable after reopening, while the ledger verified. Now derived tables are per-connection (TEMP), never persisted as tables, and restored at every open from `derivation` records (the full content of each derivation, appended in the same transaction; these records are persisted derived content, see row 8). Opening refuses a file that fails `integrity_check`, whose schema differs from the installed one, or whose chain is broken, and refuses malformed or misplaced records. A running kernel refuses to write after a foreign append, and re-checks raw bytes it reads back. `rebuild_into` re-derives every record from the evidence (recorded adapter fingerprints and skew make it faithful) and is all-or-nothing. Projections surface received-but-uninterpreted payloads. Store schema 3 -> 4. *[Not sufficient on its own: see row 8.]* |
| 6 | `1bd3176` (`CENTRAL CHANGE #5`, review fixes) | `src/guppi/kernel/contract.py`, `src/guppi/kernel/interpret.py`, `src/guppi/kernel/kernel.py`, `src/guppi/kernel/project.py`, `src/guppi/kernel/store.py` | **Defects in #4/#5 found by the adversarial implementation review.** A second kernel on one file answered from derived state frozen at open while claiming the newer horizon (now: verified catch-up before every read, and a kernel that has seen another writer only reads); the schema check's ANALYZE exemption matched any object named like `sqlite_stat*` (now: the four statistics tables, by exact name); a raw rewritten with recomputed hashes passed read-back (now: the successor's link is checked *[bypassable; replaced in row 8]*); reconciliation could not use an older adapter version (now: `archived_adapters`, by fingerprint); `repr()` made untyped invalid values unreproducible (now: canonical JSON or a type name); text SQLite cannot store crashed derivation after the raw committed (now: ADAPTER_ERROR / no declared version); rule 8 counted superseded observations, hiding a payload reinterpreted into quarantine. |
| 7 | `03d6d92` (`CENTRAL CHANGE #4`, review fixes) | `src/guppi/kernel/contract.py`, `src/guppi/kernel/interpret.py`, `src/guppi/kernel/kernel.py` | **Defects in #4 found by the implementation review.** A unit that converts with an offset was approved on one reading (a wrong Fahrenheit conversion passed), and the zero rule refused a valid 0 F reference (now: an offset unit needs two distinct values, a scaled unit one non-zero value). The adapter identity missed the class (a different class from the same module inherited the approval), inherited code, slot-held configuration and order (now: class, every module in the hierarchy, all instance attributes, typed and ordered; unencodable configuration is refused). An adapter that changed its own state while being exercised was approved and then quarantined everything (now: denied). |
| 8 | `3e6387c` (`CENTRAL CHANGE #5`, completed: reconciliation at open) | `src/guppi/kernel/contract.py`, `src/guppi/kernel/kernel.py`, `src/guppi/kernel/project.py`, `src/guppi/kernel/store.py` | **#5 did not meet finding 2.** Two reviewers reproduced the reviewer's attack one level down: edit the value inside its derivation record, recompute the unkeyed chain, reopen, and the false value was KNOWN and actionable again, because open restored records verbatim and only the opt-in `rebuild_into` re-derived them. Now every open re-derives each restored derivation from its raw payload, with the governance in force at its own event, and requires equality (a mismatch refuses the open). One whose adapter is not installed stays unverified, and projections resting on it carry the new uncertainty `DERIVATION_UNVERIFIED`, which blocks `actionable`; `install_adapter` reconciles it (a mismatch stops the kernel). Also: a derivation that reproduces only under its record's (unauthenticated) skew setting stays unverified; restored rows must name their event, raw, the raw's source and receipt time, and a mapping of that source (no backdating, no misattribution); read-back compares with the row hash verified at open; `store.append` checks the row is there afterwards. Not expressible outside the kernel: verification state is part of what a projection may claim. |
| 9 | `b531b05` (`CENTRAL CHANGE #6`, decision 1) | `src/guppi/kernel/contract.py`, `src/guppi/kernel/interpret.py`, `src/guppi/kernel/kernel.py`, `src/guppi/kernel/project.py`, `src/guppi/kernel/store.py` | **Only explicitly validated boolean and enum values are trusted** (reviewer-approved decision). Approval needs evidence for both boolean states and every consequential enum meaning (`PropertySpec.consequential_values`, all by default), per target; documented device codes are decoded by a versioned code table in the mapping (`TargetSpec.codes`), each code validated on its own, unknown codes kept invalid (`CODE_NOT_IN_TABLE`); the approval records the validated values and any other value is `VALUE_NOT_VALIDATED`, which blocks `actionable`. Store schema 4 -> 5. Not expressible outside the kernel: what an approval validated, and what ingest may trust, are kernel judgements. |
| 10 | `88f9d95` (`CENTRAL CHANGE #7`, decisions 3, 2, 4) | `src/guppi/kernel/kernel.py`, `src/guppi/kernel/project.py`, `src/guppi/kernel/store.py` | **Evidence the kernel cannot read or vouch for blocks exactly the actions it could affect** (reviewer-approved decisions). A quarantined or never-interpreted payload from a source mapped to the target, newer than its latest evidence, now blocks `actionable`; an unverified derivation blocks only while relevant. Relevance is judged from verified receipt time and skew bounds: irrelevant only when provably superseded by verified, newer, already-happened evidence from the same source, or provably expired. Before, any unverified row of a target blocked it forever, and uninterpreted payloads were only reported. |
| 11 | `1521669` (`CENTRAL CHANGE #8`, decision 4) | `src/guppi/kernel/interpret.py`, `src/guppi/kernel/kernel.py` | **Adapter versions retained by immutable identifier and restorable** (reviewer-approved decision). The fingerprint is the sha256 of a recorded identity (class hierarchy, per-module source hashes, full configuration); every proposal records the identity; older versions can be supplied at open or later (`archived_adapters`, `install_archived_adapter`), matched by fingerprint and used only to re-derive history; `adapter_versions()` reports what is available and what is waiting. |
| 12 | `7f96d56` (`CENTRAL CHANGES #6, #7`, review fixes) | `src/guppi/kernel/interpret.py`, `src/guppi/kernel/kernel.py`, `src/guppi/kernel/project.py` | **Defects in #6 and #7 found by the independent review of round 4.** #7's relevance test is rewritten as one rule. A payload is unreadable for a target if its source has a mapping approved (as of the horizon) for that target, and its latest interpretation is missing, quarantined, under a mapping no longer approved, or unverified. It blocks until verified bounds prove it superseded or expired. An answer that would differ without the observations restored from unverified records is flagged `DERIVATION_UNVERIFIED`. Fixed in #7: lost payloads were dropped by ledger order (a delayed older sample, or a forged adapter-absence record over the newest reading, left the answer actionable); excluded rows superseded unverified history; an unverified record that omitted the target was invisible; payloads read only under a revoked revision never blocked; unmapped and decommissioned sources blocked. Fixed in #6: `VALUE_NOT_VALIDATED` and `MEANING_UNCORROBORATED` sources vouched for each other; an undefined newest code dropped out silently; failing cases validated values; joined target names could collide; an unencodable value raised after its raw committed. |
| 13 | `a820534` (`CENTRAL CHANGE #8`, review fixes) | `src/guppi/kernel/interpret.py`, `src/guppi/kernel/kernel.py`, `src/guppi/kernel/project.py` | **Defects in #8 found by the same review.** Identity hashed the source of whatever module held the class's name, so an older code version could not be restored beside the current one. It now reads the module that defined each class, found through the class's own functions. Also: archived versions are re-fingerprinted before each use; only missing versions count as waiting; a recorded identity must hash to its fingerprint (checked at open); an unusable archived version fails before anything is written. |
| 14 | `e9dc80f` (`CENTRAL CHANGE #8`, review fixes, completed) | `src/guppi/kernel/interpret.py` | **The identity followed the file on disk, not the loaded code.** The source text found for each class is compiled (never executed), and must equal the loaded code of every function the module compiled for the class. A file edited after loading makes the instance unidentifiable: it is never run, and it cannot be proposed or archived. A class without functions of its own is identified by name only if its module holds that very class. The contract-stability rule allows exactly this one `compile()` and forbids constructing functions or code objects. |
| 15 | `7901a7e` (`CENTRAL CHANGES #6-#8`, final review fixes) | `src/guppi/kernel/interpret.py`, `src/guppi/kernel/kernel.py`, `src/guppi/kernel/project.py`, `src/guppi/kernel/store.py` | **Defects found by the final review of round 4, in rows 12 to 14.** (a) The counterfactual compared only the answer's fields, so a forged unverified row could lift a blocking uncertainty (an undefined code's `VALUE_NOT_VALIDATED`, `ORDER_UNCERTAIN`) and make the answer actionable: it now also compares uncertainties and actionability. (b) A record saying an approved candidate's adapter was absent could resolve an ambiguity the kernel refuses to guess: gate 3 now quarantines whenever an approved meaning valid for the payload cannot run (store schema 5 -> 6). (c) Reports at one instant collapsed whatever their marks (order-dependent permission); an undefined label or a value of the wrong type did not block like an undefined code; an unencodable conformance value escaped as an exception. (d) Row 14's module selection could pick a helper of another module held first, so the adapter's own code was never hashed: the module now comes from the functions compiled in the class body; every class in the hierarchy is checked, with properties, decorated functions and the module functions the class calls; a class is identified once, when the kernel is given it; retained files are read as `inspect` reads them. Values edited between import and identification remain undetected (documented). |
| 16 | `fde6f0a` (`CENTRAL CHANGES #7, #5`, final review fixes) | `src/guppi/kernel/kernel.py`, `src/guppi/kernel/project.py` | **A restored record whose values do not decode** was accepted at open and then failed every projection, unrelated verified ones included: it is now refused as malformed. Also: the docstring's rule 9 states decision 1's source-level corroboration. The rest of the commit is tests for mechanisms the review found unpinned. |
| 17 | `e306244` (`CENTRAL CHANGES #5, #7, #8`, last review fixes) | `src/guppi/kernel/interpret.py`, `src/guppi/kernel/kernel.py`, `src/guppi/kernel/project.py` | **Defects found by the third review of round 4, in rows 15 and 16.** A later record (forged or not) could narrow the relevance window an earlier derivation of the same payload opened, making the answer actionable: the bound is now the largest skew allowance of any derivation of the payload. Restored records are checked by type, not only by parse (canonical value text, integer times and TTLs, known reasons, a valid value that fits its property), so no projection can fail on one. A value in an unaccepted unit blocks like the other values without a meaning; reports differing in TTL or basis are not repeats; a gate-3 quarantine is re-derived without adapter code. Adapter identity: container-held configuration is included; the cache is identity-keyed, weak, re-checked against the code a class reaches (reload), and one loaded module has one text. |
| 18 | `1367352` (`CENTRAL CHANGE #5`, performance) | `src/guppi/kernel/kernel.py` | **Open-time cost of row 17.** The type check of restored records parsed the resource spec again for every restored observation: opening a 10,007-row ledger without adapters took 1.95 s (0.79 s in round 3). Each resource is now looked up once per open, since specs are immutable once registered, and the open takes 1.23 s. No change in behaviour. |


---

# Milestone A close-out: the owner's decisions, scoped future work, and requirements for live use

**What this is.** A research prototype of an evidence contract, exercised only on synthetic data:
- two synthetic sources;
- one blind, synthetic "unfamiliar" source (CW-3);
- a fake clock.

It is **not a production-ready or authenticated evidence system**:
- it talks to no real device and has no live integration;
- its ledger is not authenticated;
- its `actionable` flag is a research signal, consumed by nothing.

The owner accepted round 4 as the final Milestone A research report, subject to normal PR review. Milestone B has not been started.
Nothing below is implemented in PR #1 unless it says so.

## The owner's decisions after round 4

| Decision | Status in PR #1 |
|---|---|
| **Keep gate 3 strict.** Replacing an adapter must preserve the explicit mapping lifecycle and authorization boundaries. | **In effect** (row 15). To retire or upgrade an adapter, the operator first ends its meaning's validity, or revokes it, and approves the replacement through the normal path. |
| **Numeric targets.** A current, relevant invalid report from an approved source must prevent consequential action until the uncertainty is resolved, superseded or expired. Other valid evidence is preserved, and unrelated resources are not blocked. | **Decided, not implemented** (FW-1). Today only boolean and enum targets block on such a report. For a numeric target, a source whose newest report is invalid contributes nothing, and another source's answer stays actionable. |
| **Two distinct calibration points** for scaled numeric units. | **Approved, not implemented** (FW-2). Today one non-zero point suffices. |
| **Atomic mapping supersession**, as separate follow-up work. | **Approved, not implemented** (FW-3). |
| **Retain `estimated`.** | **In effect** (rank-free, as before). |
| **Defer cleanup of triggers on rebuildable tables.** | **Deferred. Nothing to clean up in the current code:** since round 3 the rebuildable tables are per-connection TEMP tables without triggers; only the ledger has triggers. Revisit if derived tables are ever persisted again. |
| **CW-3's 120 s delivery bound stays provisional** until independently validated. | **Recorded** (FW-9). The bound is the author's reading of the vendor document plus a transit allowance, not a measurement. |
| **B-F2-1 to B-F2-6** remain the proposed Milestone B criteria, pending review of their exact assertions. | **Recorded.** Not started; see "Round 2", Milestone B acceptance tests. |

## Scoped future work (outside PR #1)

Each item names its scope and acceptance, and whether live consequential use depends on it.

| ID | Work | Scope and acceptance | Required before live consequential use? |
|---|---|---|---|
| FW-1 | **Numeric invalid-report rule** (decided above) | Extend the per-target block of rule 3 to numeric targets. A possibly-newest, still-current invalid report from a source with an approved mapping for the target blocks `actionable` until that source's newer valid report supersedes it, or it expires. Its value is not used, other valid evidence stays in the answer, and other targets are untouched. Tests per invalid reason (range, finiteness, unit, type, time defects), supersession and expiry, no blocking of unrelated targets, the CW-3 regression, and mutants. | **Yes** (safe actionability under uncertainty). |
| FW-2 | **Two calibration points per scaled numeric unit** | Conformance requires two distinct reproduced reported values for every accepted unit, scaled or offset. The synthetic and CW-3 approvals need a second reference case each. | Yes, as part of verified meaning. |
| FW-3 | **Atomic mapping supersession** | `approve_mapping(..., supersedes=)`: revoke-and-approve as one ledger event, so there is no gap and no overlap when a meaning is replaced. | No; operational convenience and safety. |
| FW-4 | **Resource revisions** (round 3, item 3; approved) | Append-only `resource_revised` events with a stable resource id; revisions only add properties; re-judging old payloads is an explicit reinterpret. | No. |
| FW-5 | **Verified mapping-validity bounds** (round 3, item 4; approved) | Every finite validity bound records its basis: measured, bracketed or asserted. An asserted-only bound adds an action-blocking uncertainty. | **Yes.** Until then, observations under a bounded mapping can be actionable on an operator's assertion alone. |
| FW-6 | **Authenticated ingestion** (decision 2) | A separate design: source authentication at the transport; protected integrity anchors (a keyed MAC over the chain head, or a head hash held outside the file, checked at open); key management (generation, storage, rotation, revocation); recovery when an anchor does not match. | **Yes.** |
| FW-7 | **Immutable adapter deployment** | Adapters are deployed from content-addressed artifacts and never changed under a running process. Identity is then established from the artifact, not from a static comparison of loaded code with its text. Today's check does not see edited values or indirectly reached code (round 4). | **Yes.** |
| FW-8 | **Scaling** | Verified, anchored checkpoints, so that startup does not re-derive everything (depends on FW-6), and incremental per-target projection. Measured costs are linear in the ledger (round 4). | Before any long-lived deployment. |
| FW-9 | **Validate the CW-3 delivery bound** | An independent measurement or confirmation of the 120 s bound. Until then it is provisional, and F1 lower bounds derived from it are assumptions. | Yes, for any use of CW-3-style timing. |
| — | **Milestone B** | Cross-signal validation, with B-F2-1 to B-F2-6 as proposed criteria, pending review of their exact assertions. Not started. | Silent in-range semantic drift (F2) is not detectable without it. |

## Requirements for live consequential use (all unmet; none is claimed by PR #1)

1. **Authenticated ingestion** (FW-6). Today a forged payload derived honestly is evidence like any other, and forgery is not
   detected.
2. **Immutable adapter deployment** (FW-7).
3. **Verified mapping-validity bounds** (FW-5).
4. **Safe actionability under uncertainty:**
   - the numeric invalid-report rule (FW-1);
   - two-point calibration (FW-2);
   - detection of silent in-range drift (Milestone B, F2);
   - an action consumer that treats `actionable` as a necessary, not a sufficient, condition. No action consumer exists yet.
5. **A validated CW-3 delivery bound** (FW-9), a pinned SQLite build tested with this suite, and single-writer operation (or a
   design for more).

---

# Round 4 (final Milestone A verification): the approved decisions, and merge readiness

The reviewer approved decisions on round 3's open questions and froze Milestone A's scope. This round implements only those
decisions and the requested verification:
- nothing unrelated was added;
- Milestone B was not started;
- no live system was connected.

The two architecture proposals (items 3 and 4) were approved as separate, bounded follow-up work, so they are not in this PR.

**Merge readiness at a glance.**

| Item | State | Where |
|---|---|---|
| 1. Enum and boolean validation | **Done.** CENTRAL CHANGE #6, `b531b05`; review fixes `7f96d56`, `7901a7e` | "Decision 1" |
| 2. Ledger authentication | **Threat model documented.** Focused tests added. No crypto subsystem. | "Decision 2" |
| 3. Uninterpreted payloads | **Done.** CENTRAL CHANGE #7, `88f9d95`; rewritten after review, `7f96d56`; review fixes `7901a7e`, `fde6f0a`, `e306244` | "Decisions 3 and 4" |
| 4. Adapter history | **Done.** CENTRAL CHANGE #8, `1521669`; review fixes `a820534`, `e9dc80f`, `7901a7e`, `e306244` | "Decisions 3 and 4" |
| 5. Architecture proposals | **Approved, not implemented** (follow-up); behaviour pinned by LIMIT tests | "Decision 5" |
| 6a. Complete test and mutation results | **902 passed**, 0 skipped (also under three hash seeds and SQLite 3.53.4). **Mutation: 183 mutants, 180 killed, 3 documented equivalents, 0 unexpected** | "Test and mutation results" |
| 6b. Authorization of unknown or unverified evidence | Table below | "Decisions 3 and 4" |
| 6c. Genuine restart and process termination | **Done.** 8 SIGKILL tests, hot rollback journals | "Restart and process termination" |
| 6d. SQLite 3.51.3 or later, DELETE journal | **Compatible.** 902 passed on SQLite 3.53.4, DELETE journal | "SQLite" |
| 6e. Startup performance and scaling | Measured; limits listed | "Startup performance" |
| 6f. Outstanding F2 limitations | Listed | "F2" |
| 6g. Independent review of the final changes | **Three reviews, 61 distinct findings.** All fixed, except three left for you (listed) | "Independent review" |

## Decision 1: only explicitly validated boolean and enum values are trusted (CENTRAL CHANGE #6, `b531b05`)

**Approval.** It needs independent evidence, per target, for each of the following:
- both states of every boolean;
- every enum meaning that can influence a consequential decision. `PropertySpec.consequential_values` declares them; by default
  every meaning is consequential, and a domain may narrow the set.

The approval event records exactly which values were validated, per target.

**Code tables.** Finite, documented device codes are decoded by a code table in the mapping (`TargetSpec.codes`). The table is
versioned with the mapping revision and checked at proposal. Each code is a meaning of its own, validated on its own. A code the
table does not define is kept exactly as reported and stored as invalid (`CODE_NOT_IN_TABLE`); it is never guessed. While such
a value - an undefined code, a label the property does not define, or a value of the wrong type or unit - is a source's newest word for a
boolean or enum target and still within its TTL, the answer carries `VALUE_NOT_VALIDATED` even if another source agrees: it could be
the contradiction nobody can read.

**Ingest.** A value the approval's evidence never exercised is accepted but marked `VALUE_NOT_VALIDATED`. The mark blocks
`actionable`, unless another *source* carrying neither this mark nor `MEANING_UNCORROBORATED` supports the same answer: two marked
sources never vouch for each other, and a source never vouches for itself. Approval of a value is never inferred from a correctly
decoded example. That includes another code with the same label (`test_approval_of_a_code_is_never_inferred_...`), even when both
are reported for one instant (they are not exact repeats, so neither collapses into the other). Only cases that reproduced validate
anything, and the validated values are recorded per target (target names that would collide when joined are refused at proposal).

**What it did to existing approvals.**
- **Thermostat (synthetic).** It gains a fan-running reference case.
- **CW-3.** The adapter now reports the device's codes. The mappings carry the vendor's tables, narrowed per compressor to the codes
  measured on it:
  - 2E90B4: idle and running;
  - 7C41D9: running only (no measured frame shows it idle).
- **Not decoded.** Starting, lockout and fault are documented but were never measured, so they are not decoded. This is the
  per-target rule round 3 already applied to devices. End to end, the 948 CW-3 observations are now **833 valid and 115 invalid**,
  of which 29 are state codes kept as reported:
  - 24 idle readings of 7C41D9;
  - 2 faults;
  - 2 lockouts;
  - 1 start.
- **Faults.** A faulted compressor no longer reads as a trusted state. Frame 21's fault is kept as code 7 and the state reads
  INVALID, not actionable.
- **Round-3 LIMIT tests.** The two tests that pinned the old behaviour are now regressions:
  - the constant-fan decoder is refused;
  - a table that decodes fault as "idle" is refused, by code.

**Tests:** `tests/kernel/test_value_validation.py` (23), plus updated CW-3, registration and projection tests. Mutants
M111, M113-M120, M133-M137, M143-M145, M156-M158, M172 and M184 disable each rule; all are killed.

## Decision 2: the MVP threat model (documented, no cryptographic subsystem)

**What the ledger protects against.** It is append-only (triggers), hash-chained, and checked at every open: SQLite
`integrity_check`, the schema, the chain, and reconciliation of every derivation from its raw payload. That detects:
- accidental corruption;
- tooling mistakes;
- naive tampering, such as a row edited without recomputing the chain, or a dropped or extra trigger;
- any derived value that does not follow from the stored evidence.

It is **consistency checking**.

**What it does not protect against: an adversary able to rewrite the file.** The chain has no key, so such an adversary can:
- append rows that verify;
- rewrite a payload and recompute the chain after it;
- delete the tail and lower `sqlite_sequence`;
- append a record claiming an adapter was absent.

None of this is detectable from inside the file. Re-deriving catches a forged *derivation* of a genuine payload; a forged *payload*
derived honestly is indistinguishable from evidence (`test_LIMIT_a_forged_payload_appended_with_write_access_is_evidence_like_any_other`).

**Ingestion is not authenticity.**
- **Every payload is preserved.** An unregistered source, an unknown format or a forged payload is kept byte-exact, because
  discarding evidence would be worse.
- **Being in the ledger proves only receipt.** It proves that GUPPI received these bytes, claiming to come from this `source_id`,
  at this receipt time. It does not prove who sent them, or that they are true. `source_id` is a claim (P2).
- **The ledger is for records, not attestation.** Its integrity check says the record is self-consistent. It does not say the
  record is genuine.

**What the kernel guarantees anyway.** Forged records are not detected, but none of them can make an action permissible:
- **A forged "adapter absent" record** can hide a genuine reading. The hidden payload is evidence the answer may be missing, so it
  blocks action (`test_a_forged_adapter_absence_record_cannot_make_an_action_permissible`, with and without adapters installed;
  `test_a_forged_adapter_absence_record_cannot_promote_a_delayed_older_sample`).
- **A forged "adapter present, produced nothing" record** is unverified when the version that ran is missing, and an unverified
  latest derivation blocks whatever it claims to contain (`test_an_unverified_record_blocks_even_if_it_says_nothing_about_the_target`).
- **A forged record that times its own claim later, drops `TARGET_NOT_AUTHORIZED` from it, joins an answer, or lifts an
  uncertainty that blocks action** is caught by the second line: an answer that would differ without the rows restored from
  unverified records - in value, evidence, uncertainties or actionability - rests on them, and is flagged `DERIVATION_UNVERIFIED`
  (`test_an_unverified_record_cannot_promote_itself_by_the_time_it_claims`,
  `test_an_unverified_record_cannot_authorise_its_own_claim_for_a_target_its_source_was_never_mapped_to`,
  `test_an_unverified_record_that_joins_an_answer_is_flagged`, `test_an_unverified_record_cannot_lift_an_uncertainty_that_blocks_action`).
- **A forged record claiming an approved meaning's adapter was absent** can no longer resolve an ambiguity: whenever an approved
  meaning valid for the payload cannot run, the payload is quarantined, honestly or not, so such a record does not reproduce
  (`test_a_forged_absence_record_cannot_resolve_an_ambiguity`).
- **A forged record that re-derives a payload under a narrower skew allowance** cannot narrow the window in which the payload
  could matter (`test_a_later_record_can_never_narrow_the_window_an_earlier_derivation_opened`).
- **A forged record whose values a projection could not use** (wrong type, non-canonical text, unknown reason) is refused at open
  as malformed, instead of failing every projection.
- **Unverified or unvalidated evidence never makes an answer actionable** (decisions 1, 3 and 4).
- **A forged payload derived honestly** remains evidence like any other. Only authenticated ingestion can address that (below).

**Required before any live consequential action** (not started, by decision). A separate design for:
- authenticated ingestion (source authentication at the transport, so that `source_id` is no longer only a claim);
- protected integrity anchors (a keyed MAC over the chain head, or a head hash held outside the file, checked at open);
- key management (generation, storage, rotation, revocation);
- recovery (what to do when an anchor does not match: keep the file as evidence, rebuild from a trusted copy, re-attest).

## Decisions 3 and 4: authorization of unknown or unverified evidence (CENTRAL CHANGE #7, `88f9d95`, rewritten in `7f96d56`; #8, `1521669`)

`actionable` is the permission a consequential action needs. **Revised behaviour, by kind of evidence:**

| Evidence the answer could depend on | Effect on the answer | Effect on `actionable` |
|---|---|---|
| A boolean or enum value the approval's evidence never exercised | shown, `VALUE_NOT_VALIDATED` | blocked, unless another source with neither `VALUE_NOT_VALIDATED` nor `MEANING_UNCORROBORATED` agrees |
| A device code the table does not define, or a label, type or unit nobody gave a meaning (boolean or enum target) | stored invalid (`CODE_NOT_IN_TABLE`, `ENUM_NOT_ALLOWED`, ...), as reported | that source contributes nothing (INVALID if it is alone); while the code is its newest word and within TTL, any answer is marked `VALUE_NOT_VALIDATED` (blocked) |
| A meaning declared unverifiable (`requires_corroboration`) | shown, `MEANING_UNCORROBORATED` | blocked, unless another source with neither mark agrees |
| A target the mapping does not authorise | stored invalid (`TARGET_NOT_AUTHORIZED`) | never contributes |
| A payload from a source with a mapping approved for this target that is quarantined (including outside every validity period), never interpreted, or read only under a mapping no longer approved | answer from what can be read; the payload listed in `quarantined_raw_seqs` | **blocked** (`QUARANTINED_PAYLOADS_FROM_MAPPED_SOURCE`) until proven superseded or expired |
| A payload from such a source whose latest derivation was restored but not re-derived (its adapter version is missing, or it reproduces only under its record's skew), whatever the record says it contains | shown as recorded | **blocked** (`DERIVATION_UNVERIFIED`) until proven superseded or expired |
| Any answer that would differ without the rows restored from unverified records, from any source | shown | **blocked** (`DERIVATION_UNVERIFIED`) |
| A payload from a source with no approved mapping for this target (never mapped, only proposed, or revoked without replacement) | none | none: unrelated verified operations are not blocked |
| A payload of a source one of whose approved meanings, valid for it, cannot run here (adapter absent or changed) | quarantined (`ADAPTER_UNAVAILABLE` / `ADAPTER_CODE_CHANGED`): that meaning might also claim it, so the others do not guess. To retire or upgrade an adapter, the operator first ends its meaning's validity (or revokes it) | blocked, as above, while relevant |
| An unregistered source, or one with no approved mapping at all | quarantined, never evidence | none |

**Relevance.** The content of unreadable evidence cannot be read, so its relevance is judged only from what is verified: the
payload's receipt time R, and the largest S of this kernel's skew allowance and those of every derivation of the payload so far.
No claim it carries can be timed later than R + S, and a later record, forged or not, can never narrow that window. It stops blocking only when one of two things is proven:
- **superseded:** the same source has evidence for this target that is verified, live in the projection (latest interpretation,
  mapping approved, authorised), has already happened at the query instant, and whose *earliest* possible time is strictly after
  R + S;
- **expired:** even R + S has outlived the property's longest TTL.

Otherwise, as decided, relevance cannot be established and the action is denied pending clarification: an operator reinterprets,
or installs or restores the adapter version. `test_unreadable_evidence_stops_mattering_only_when_verified_bounds_prove_it` pins
each bound (13 cases, including a report exactly at R + S, a receipt-bounded report straddling it, and one that may not have
happened yet).

**Second line: the counterfactual.** Rows restored from unverified records carry recorded times and reasons that are themselves
unverified. So the answer is also computed without them; if it differs - in its value, its evidence, its uncertainties or whether it
permits action - the answer rests on unverified content and is flagged `DERIVATION_UNVERIFIED`, whatever those rows claim.

**Adapter versions: retention and restore** (decision 4, CENTRAL CHANGE #8).
- **Identifier.** An adapter version's immutable identifier is the sha256 of its identity: its class hierarchy, the sha256 of the
  source text of each module that defined one of those classes, and its full configuration, typed and ordered. Every
  `mapping_proposed` event records the identity itself, checked at every open to hash to the recorded fingerprint, so the ledger
  says exactly which version each approval pinned and how it was configured. `adapter_versions()` lists every pinned version,
  whether it is installed or archived here, and how many derivations are waiting for it.
- **The identity is that of the code that runs, as far as a static check can tell.** Each class's module is the one its
  class-body functions were compiled in, not the module that holds its name now, so an older version loaded beside the current
  one is identified by its own text. That text is compiled (never executed), and the loaded code of every method of every class
  in the hierarchy - properties and decorated functions included - and of every module function they name must equal it;
  otherwise the instance has no identity, so it is never run (`ADAPTER_CODE_CHANGED`), proposed or archived. One loaded module is
  identified by one text, as soon as the kernel is given an adapter (open, install, archive): a later edit of the file changes
  nothing, while a reload, which changes the code a class reaches, makes it identified again. Container-held configuration
  (a NamedTuple, a dict subclass) is part of the identity.
- **Not detected (documented, `tests/kernel/test_identity.py` pins what is):** between import and identification, an edit of
  values (constants, class attributes, default arguments) or of code reached in other ways (a module function held as a method,
  wrappers, nested or helper classes, dispatch tables, metaclasses). The check is a tripwire, not a proof: adapter code must not
  change under a running process, and the proper control - adapters deployed from immutable, content-addressed artifacts - belongs
  with the authenticated-ingestion design.
- **Retention.** Keep every version an approved mapping pinned for as long as the history it derived is kept:
  - the source text of each module named in its identity, keyed by the recorded sha256. The repository's history is such a store:
    `git show <commit>:<path>`, then check the sha256;
  - the configuration, which the ledger itself records.
- **Restore.** Load each retained text as a module under its recorded name (it need not replace the current one in
  `sys.modules`), construct the class with the recorded configuration, and supply the instance as `archived_adapters=[...]` at open,
  or call `install_archived_adapter()`. The kernel accepts it only if its fingerprint matches a pinned one, re-checks it before every
  use, and uses it only to re-derive history, never on new evidence. `rebuild_into` keeps the archive.
  `test_an_older_code_version_restored_from_retained_source_verifies_its_history` does exactly this in one process.
- **Missing versions.** A missing version leaves exactly its dependent derivations unverified, and they block only where they could
  still affect an answer: an upgraded adapter's old history stops blocking once newer verified readings exist. One subtlety, pinned
  by `test_a_version_that_still_probes_every_payload_...`: while an older mapping is still approved, its adapter probes every
  payload of that source (which version does it declare?), so newer history depends on it too. Without it, gate 3 quarantines
  that source's new payloads: an operator retiring a version first ends its meaning's validity (`bound_firmware_1` in the tests).

## Decision 5: the architecture proposals (approved, follow-up work, not in this PR)

- **Item 3, append-only resource revisions.** The proposal in round 3 stands as approved. `test_LIMIT_a_registered_resource_cannot_gain_a_property`
  still pins today's behaviour.
- **Item 4, measured, bracketed and asserted bases for validity bounds.** Approved, with asserted-only bounds insufficient for
  consequential actions. `test_LIMIT_a_meaning_can_be_approved_for_a_period_using_evidence_from_outside_it` still pins today's
  behaviour.

Neither change was strictly necessary to prevent a defect in this prototype. `actionable` is its only path to consequence, and
no action consumer exists yet.

The gap stays open until item 4 lands. Observations interpreted under a bounded mapping (e.g. the F2 operator response's revisions)
can be actionable today on bounds that rest only on the operator's assertion. Item 4 will change that, and it must land before
live consequential use.

## Restart and process termination (genuine)

`tests/test_process_kill.py` (8 tests) runs the kernel in a separate Python process (`tests/kill_worker.py`) and kills it with
SIGKILL: no cleanup, no exception handler. It kills it at four kinds of point:
- after a raw payload committed;
- inside the derivation transaction, after its record was written;
- inside a revocation;
- at five arbitrary moments of a continuous ingest loop.

**Hot journals.** The worker shrinks SQLite's page cache to one page, so an open transaction writes into the database file before
committing. The in-transaction kills are checked to leave a *hot* rollback journal: valid header, original pages recorded.

**First attempt.** It killed transactions that were still entirely in cache, which left only stale, harmless journals. That was
found by checking the journal header, and corrected.

**Recovery, in a fresh process each time.**
- The file opens: integrity, schema, chain, and reconciliation of every derivation.
- The hot journal is rolled back, and no hot journal remains. A journal whose header was never synced can be left behind;
  SQLite ignores it. Nothing committed is lost and nothing uncommitted half-exists (the cut-off derivation record and the cut-off
  revocation are both gone).
- Every raw payload is either derived or visibly uninterpreted, and the uninterpreted one blocks action on its source's targets
  until an explicit reinterpret.
- The whole history still reconciles (`rebuild_into`), and the kernel writes again.

The journal mode is DELETE throughout, as before. These tests also pass against SQLite 3.53.4 (next section). The second
review checked that the kills are genuine: an OS SIGKILL of a separate process, return code -9. It also checked that the
mid-transaction kills leave a synced hot journal: opening the file without that journal shows a corrupt index, or the
uncommitted revocation.

**Not tested:**
- power loss or OS crash, as opposed to process death;
- storage that lies about `fsync`;
- `synchronous` below FULL;
- concurrent writers (a second writer is refused).

## SQLite 3.51.3 or later, with the tested journal mode

**Result: compatible.** The whole suite passes against **SQLite 3.53.4**, with the journal mode the store always uses: DELETE, which the store sets at
every open (`test_wal_is_never_used_even_if_the_file_was_created_in_wal_mode`). That includes the genuine process-kill tests, the hot-journal recovery checks and
the startup reconciliation. Result: 902 passed against 3.53.4, as against the system's 3.45.1.

**How it was run.** The container's system library is SQLite 3.45.1, which Python's `sqlite3` module links by default. SQLite
3.53.4 was built from the official amalgamation (`sqlite-amalgamation-3530400.zip`, sha256
`1e71ddf93849c6a6ecf58b827c0692073d2dd7ee40196158068f7b29f422e87d`) as a shared library, with the Debian/Ubuntu-style compile
options (`THREADSAFE=1`, `SECURE_DELETE`, FTS3/4/5, RTREE, `DBSTAT_VTAB` and so on; no journal-mode or synchronous changes:
`DEFAULT_SYNCHRONOUS=2`, i.e. FULL). The suite was then run with `LD_LIBRARY_PATH` pointing at it. Inside the test process
`sqlite3.sqlite_version` reports `3.53.4`.

```
gcc -O2 -fPIC -shared -Wl,-soname,libsqlite3.so.0 -DSQLITE_THREADSAFE=1 -DSQLITE_SECURE_DELETE -DSQLITE_ENABLE_COLUMN_METADATA \
    -DSQLITE_ENABLE_FTS3 -DSQLITE_ENABLE_FTS3_PARENTHESIS -DSQLITE_ENABLE_FTS3_TOKENIZER -DSQLITE_ENABLE_FTS4 -DSQLITE_ENABLE_FTS5 \
    -DSQLITE_ENABLE_RTREE -DSQLITE_SOUNDEX -DSQLITE_ENABLE_UNLOCK_NOTIFY -DSQLITE_ENABLE_DBSTAT_VTAB -DSQLITE_ENABLE_UPDATE_DELETE_LIMIT \
    -DSQLITE_ENABLE_PREUPDATE_HOOK -DSQLITE_ENABLE_SESSION -DSQLITE_ENABLE_STMTVTAB -DSQLITE_ENABLE_MATH_FUNCTIONS \
    -DSQLITE_LIKE_DOESNT_MATCH_BLOBS -DSQLITE_USE_URI=1 -DSQLITE_MAX_SCHEMA_RETRY=25 -DSQLITE_MAX_VARIABLE_NUMBER=250000 \
    -DHAVE_USLEEP=1 -DHAVE_FDATASYNC=1 -DHAVE_LOCALTIME_R=1 -DHAVE_GMTIME_R=1 -DHAVE_ISNAN=1 \
    -o lib/libsqlite3.so.0 sqlite-amalgamation-3530400/sqlite3.c -lpthread -ldl -lm
LD_LIBRARY_PATH=$PWD/lib python3 -m pytest -q -p no:cacheprovider
```

**What this does and does not establish.**
- The kernel's SQL (triggers with `recursive_triggers`, the `seq` guard, TEMP derived tables, `integrity_check`, the schema
  check against `sqlite_master`) behaves identically on 3.45.1 and 3.53.4.
- The WAL-reset defect fixed in 3.51.3 (round 2's precondition) does not apply to this store, which never uses WAL; it was not
  reproduced here.
- Not tested: other platforms' builds (macOS, Windows), a distribution package of 3.51.3 or later, or a different
  `synchronous` setting. A deployment should pin its SQLite build and run this suite against it.

## Startup performance and known scaling limits

**Measured** on this container: 4-CPU Intel Xeon @ 2.80 GHz, Python 3.11.15, SQLite 3.45.1. The history is synthetic
thermostat and zone-sensor readings, two ledger rows per ingest (`exp8.py` in the review scratch, reproduced in the commands below).

| Ingests (ledger rows, file) | Open, no adapters | Install adapters (reconciles all) | Open with adapters | `rebuild_into` | Project one target | `project_all` |
|---|---:|---:|---:|---:|---:|---:|
| 1,000 (2,007; 2.1 MB) | 0.24 s | 0.65 s | 0.70 s | 0.76 s | 25 ms | 50 ms |
| 5,000 (10,007; 10.6 MB) | 1.23 s | 2.93 s | 3.39 s | 3.63 s | 121 ms | 236 ms |
| 20,000 (40,007; 42.3 MB) | 5.90 s | 12.08 s | 14.12 s | 16.16 s | 532 ms | 961 ms |

Every cost is linear in the size of the ledger. Against round 3 at 5,000 ingests (0.79 s, 3.1 s, 3.4 s, 3.4 s), opening without
adapters is slower: 1.23 s. That is the open-time type check of every restored record (rows 16 and 17). Opening with adapters
is unchanged.

**Known scaling limits:**
- **Startup re-derives everything.** Every derivation is re-derived at every open, about 0.7 ms per ingest here. A year of
  one reading a minute from two sources (about 1 M ingests) would take on the order of 12 minutes to open. Bounding this needs a
  verified checkpoint, and a checkpoint is only trustworthy with the integrity anchors of decision 2.
- **Projections re-read their target's history.** A projection decodes every observation of its target, about 25 µs each:
  0.5 s at 20,000 ingests. The relevance check of this round adds a scan of the mapped sources' payloads (about 36 ms of a
  276 ms projection at 5,000). Fixing this needs incremental, per-target state, which is not part of Milestone A.
- **Memory.** All derived state lives in memory (TEMP tables), plus one remembered row hash per ledger row.
- **File size.** About 2.1 KB per ingest; derivation records dominate.
- **One writer, one process.**

## F2: outstanding semantic-drift limitations (unchanged by this round)

- **Silent in-range changes are admitted.** A change of meaning that keeps values in range and leaves the version marker alone
  cannot be detected from the payloads. The 7 wrong idle CW-3 power readings are still admitted. They are non-actionable only
  because the operator declared PWR `requires_corroboration`. A field nobody marks has no protection: today the CW-3's current,
  voltage and temperatures.
- **Validity windows detect nothing.** They record a finding made by other means, and the gap between the last good and the first
  bad measurement stays explicitly unknown. Item 4's approved follow-up records how each bound is established; it still detects
  nothing.
- **Corroboration is like-for-like only.** It needs a second source for the same (resource, property). Relating different
  properties (% of nameplate × nameplate = W, or power ≤ V × I) is Milestone B: acceptance tests B-F2-1 to B-F2-6, round 2.
- **Some changes need an independent instrument.** A change that alters all related fields consistently, or that lowers values
  (W to kW), defeats cross-signal checks too.
- **Decision 1 helps, but only for enums.** Code tables and per-value validation prevent an enum's *unmeasured* meanings from being
  trusted. They do not detect a measured code silently changing meaning later.

## Independent review of the final changes

Three independent reviews ran, each by separate agents with one lens each. Every finding was re-run by a second agent told to
refute it. A finding counts only if a script reproduced it against the code under review.

| Review | Of | Lenses | Findings (distinct) | After the skeptics | Fixed in |
|---|---|---|---|---|---|
| 1 | #6 to #8 as first implemented (`b531b05`, `88f9d95`, `1521669`) | values, authorization, retention, tests and claims | 33 (24) | all confirmed: 6 blocker, 4 major, 14 minor | `7f96d56`, `a820534`, `e9dc80f`, `a1480e8` (rows 12 to 14) |
| 2 | review 1's fixes | the same four | 28 (21) | all confirmed: 2 blocker, 4 major, 15 minor | `7901a7e`, `fde6f0a` (rows 15, 16) |
| 3 | review 2's fixes | gates and authorization, adapter identity | 16 | 15 confirmed (4 major, 11 minor), 1 refuted as a documented limitation | `e306244` (row 17) |

**The blockers, all fixed.** Each is a case where something unverified or unvalidated could become actionable:
- an unvalidated value and an uncorroborated meaning vouched for each other;
- lost payloads were dropped by ledger order;
- excluded rows superseded unverified history;
- a forged "interpreted, nothing for this target" record hid a reading;
- an older adapter code version could not be told apart from the current one;
- validated values leaked between targets whose names collide when joined;
- the counterfactual check ignored uncertainties;
- adapter identity hashed the module of a helper held first.

**Not fixed, by decision or by nature (listed under remaining limitations):**
- **Adapter identity is a static check.** Review 3 showed shapes of code it does not see: a module function held as a method,
  wrappers, nested classes, dispatch tables, metaclasses. Values edited between import and identification are not seen either.
  The docstring and tests now say exactly what is checked. The real control, immutable deployment of adapter code, belongs
  with authenticated ingestion.
- **Gate 3 is strict.** An approved meaning valid for a payload that cannot run quarantines the payload, so retiring or
  upgrading an adapter requires ending its meaning's validity first. Review 3 called this over-blocking (verified as minor). The
  alternative, letting an archived version's version probe decide ambiguity, needs its use recorded as a gate input; it is
  left for your decision.
- **An adapter with `assert`s, defined in a pytest-rewritten test module,** is refused (its loaded code is not its text).

**The trend.** Each round found real defects in the previous round's fixes, with falling severity: 6 blockers, then 2, then
none. They concentrate in two places, both resting on what the kernel cannot establish from inside the file and the process:
- what a forged ledger record can do (the ledger is not authenticated);
- whether the loaded adapter code is the approved code.

A fourth review was not run. The trend suggests it would find further edge cases in those two areas, rather than in the
evidence rules.

## Test and mutation results

```
python3 -m pyflakes src tests tools                                   # clean
python3 -m pytest -q -p no:cacheprovider                              # 902 passed, 0 skipped, 0 xfailed (about 53 s)
for s in 0 1 2; do PYTHONHASHSEED=$s python3 -m pytest -q -p no:cacheprovider; done   # 902 passed under each seed
LD_LIBRARY_PATH=<SQLite 3.53.4 lib> python3 -m pytest -q -p no:cacheprovider          # 902 passed
python3 tools/mutation_check.py --jobs 3                              # 183 mutants: 180 killed, 3 equivalent (M46, M165, M178), 0 unexpected
```

| Focus | Tests | Result |
|---|---|---|
| Decision 1: `tests/kernel/test_value_validation.py` (plus CW-3, registration and projection updates) | 23 | pass |
| Decisions 2 to 4: `tests/kernel/test_authorization.py` | 110 | pass |
| Decision 4, adapter identity: `tests/kernel/test_identity.py` | 17 | pass |
| Genuine process termination: `tests/test_process_kill.py` | 8 | pass |
| Whole suite (723 at the end of round 3) | 902 | pass |

**Mutation testing.** The whole catalogue (183 mutants, M01 to M186 with gaps) ran against the final commit `1367352`. A container restart interrupted the single run, so it ran again in six resumable chunks. Result: 180 killed, 0 unexpected, and 3 documented equivalents, each surviving as the tool requires. M46 (round 2): a KNOWN answer never carries `FRESHNESS_UNCERTAIN`. M165: once one loaded module has one text, the per-class identity cache only spares recompiling the module at every fingerprint. M178: the number-text pattern only spares the cost of parsing a huge exponent form; the canonical round trip refuses the same texts. This round added M111 to M186: each disables one mechanism of decisions 1 to 4, or of a
review fix. Entries whose code was rewritten were re-targeted. Each entry must apply exactly once, or the tool refuses to run.
The catalogue is still chosen by the code's author. The three reviews' skeptics ran their own mutants; every one that
survived is now in the catalogue and killed.

**Kernel size and diff.** The kernel is 2,663 lines, 1,870 of them code (excluding comments, docstrings and blank lines), up
from 2,237 (1,664) after round 3.

```
since the freeze (2c65b46): 6 files, +1433 -286        since round 3 (8e62da5): 5 files, +598 -172
 contract.py  121       interpret.py 436                 contract.py   35       interpret.py 301
 kernel.py    631       project.py   361                 kernel.py    224       project.py   202
 store.py     166       __init__.py    4                 store.py       8
```

The exact diff since the freeze is `docs/experiments/01-kernel-diff-since-freeze.patch`, which a test keeps equal to
`git diff 2c65b46 -- src/guppi/kernel`.

## Remaining blockers and limitations

**No known blocker within Milestone A's frozen scope.** Every finding of the three reviews is fixed, except the three below,
which are by design or for you to decide. This is not a claim that none remain: each review round found defects in the
previous round's fixes, though with falling severity.

**Before any live consequential use** (by the reviewer's own decisions, not started):
1. **Authenticated ingestion, protected integrity anchors, key management and recovery** (decision 2), as a separate design.
   Until then a forged ledger record cannot make an action permissible by any route the three reviews found, but forgery is
   not detected, and a forged *payload* derived honestly is evidence like any other.
2. **Immutable deployment of adapter code.** Adapter identity is a static check (above). It must be backed by adapters
   deployed from content-addressed artifacts, never changed under a running process. This belongs with item 1.
3. **Item 3 (resource revisions) and item 4 (validity-bound bases)**: approved, not implemented. Until item 4 lands,
   observations interpreted under a bounded mapping can be actionable on bounds that rest only on the operator's assertion.

**For your decision:** *[Close-out: all decided; see "Milestone A close-out" above.]*
- **Gate 3's strictness.** An approved meaning that is valid for a payload but cannot run quarantines it, so retiring or
  upgrading an adapter requires ending its meaning's validity first (or revoking it). The alternative is to let an archived
  version's version probe rule out ambiguity, which would also need that use recorded as a gate input. Keep the strict rule, or
  plan the alternative?
- **Numeric targets.** A source whose newest numeric report is invalid (out of range, unaccepted unit) contributes nothing, and
  another source's answer stays actionable (`LATEST_INVALID` is a reason, not an uncertainty). For boolean and enum targets this
  round made such a report block. Should numeric targets follow?
- **Atomic mapping supersession** (round 3, item 7) and **two points for every scaled numeric unit** (round 3, item 2) are
  still open.

**Still true:**
- **Unauthenticated sources and actors.**
- **One writer, one process.** Startup and projection costs are linear in the ledger (see "Startup performance").
- **One unfamiliar source (n = 1).** One author wrote the kernel, tests, oracle and mutation catalogue; the reviews were
  independent agents, not independent people.
- **F2 (above).**
- **Round 2's open decisions:** the cut list, the CW-3 delivery bound and the Milestone B acceptance tests.

---

# Round 3 (independent review): two required corrections, two proposals

An independent review of the repository ZIP reproduced the suite and found two defects that must be corrected before merge,
plus two architectural questions to answer with proposals. Both defects were reproduced here first, exactly as described:

- a three-target thermostat mapping was approved on a case that exercised only the temperature;
- an observation edited in the file (`DROP TRIGGER observation_no_update; UPDATE observation ...`) came back after a reopen as
  KNOWN and actionable while `verify_chain()` passed.

Before writing code, the design for both corrections went to an adversarial critique by four independent critics, each with a
different lens. Several objections were reproduced in scratch experiments and changed the design (see correction 2).

After implementation, a second panel reviewed the code and a skeptic tried to refute each finding. Its outcome is in "Review of
the implementation" below. Its most important result: correction 2 as first committed (`140bafe`) was not enough. The
reviewer's attack still worked through the ledger's own derivation records, and `3e6387c` completes the correction by
reconciling at every open.

**In one paragraph.**
- **Correction 1.** A mapping is approved only when independent evidence covers every target and every accepted unit it
  authorises.
- **Correction 2.** After a restart, a derived value is actionable only once this process has re-derived it from the raw
  evidence. Until then it is shown but marked `DERIVATION_UNVERIFIED`, and a derivation that does not reproduce refuses the
  open.
- **Proposals.** Items 3 and 4 are proposals with acceptance tests; nothing was built for them.
- **Further reading.** The focused test report and the remaining decisions close this round's section.

## Correction 1: approval requires conformance coverage of every target (CENTRAL CHANGE #4, `67107de`)

**The rule.** `run_conformance` still requires each case to reproduce exactly its expected observations. Together, the cases
must now **cover** the mapping:

- every `(resource, property)` in its allow-list must be exercised by at least one reproduced, independently known value;
- every accepted unit of a numeric target must be exercised. Each unit is its own declared conversion; a missing unit on the
  wire counts as the unitless unit, as validation treats it.
- a unit that converts with an offset (Fahrenheit, the CW-3 temperatures) needs two distinct reported values, because one
  reading cannot fix both scale and offset. A purely scaled unit needs one non-zero value, because zero checks no scale. The
  first version of this rule had both halves wrong; the implementation review caught it.

A gap is a conformance failure. Approval is refused, and the denial, listing every gap, is recorded in the ledger. Approval and
denial events now carry a **coverage map**: for each target, the cases that exercised it and the distinct values seen per unit.

**Adapter identity covers what decides its behaviour.** The critique found that coverage could be voided after approval.
Re-installing the same adapter code configured differently (e.g. routing a zone to another resource) kept the same fingerprint,
so it inherited an approval its evidence never covered.

The pinned fingerprint now hashes:
- the adapter's class (module and qualified name);
- the source of every module defining a class in its hierarchy;
- every instance attribute, including slots, encoded with types and in order.

Configuration it cannot encode is refused, never skipped. A re-routed or swapped instance is never run
(`ADAPTER_CODE_CHANGED`), and approval re-checks the fingerprint after the conformance run, so an adapter that changes its own
state while being exercised is denied. Not covered: helper modules an adapter merely imports, and globals mutated at runtime.

**What the rule did to existing approvals.** Measured before the change on all 3,465 approvals the suite performs:

- **Target coverage.** Only the CW-3 failed it:
  - no independently measured frame (6, 7, 8, 12, 19, 27, 31) contains an alarm or a reset reason;
  - the only measured firmware-2 frame (19) carries no nameplate;
  - the firmware-2 mapping listed device 2E90B4, which never ran firmware 2.
- **Unit coverage.** The zone sensor's `C` unit was approved but never exercised. The synthetic onboarding now adds a Celsius
  reference case, and a second Fahrenheit case, because Fahrenheit converts with an offset.
- **The zero rule.** It affected no approval.

The CW-3 mappings are now narrowed to what evidence covers. Firmware 2 is approved for 7C41D9 only, and the alarm cause, reset
reason and firmware-2 nameplate are not approved. Their claims are kept exactly as reported, as unauthorised observations. The
CW-3 tests check that nothing is lost and nothing is trusted. End to end, the 948 CW-3 observations are now 858 valid and
90 invalid:
- 62 claims with a clock months ahead;
- 23 values out of range;
- 5 unauthorised claims: 2 alarm causes, 2 reset reasons and 1 nameplate.

**Tests** (`tests/kernel/test_registration.py`, `test_ingest.py`):
- the reviewer's case, refused with both gaps named and recorded;
- coverage pooled across partial cases;
- an unexercised unit;
- a second device in the same mapping;
- a unitless reading;
- a zero-only conversion with a wrong scale;
- re-routing an approved adapter;
- the coverage map in approval and denial events.

**Not done, and why.**
- **Explicit per-target approval.** The critique showed that the round-3 design note's rationale ("same downstream effect as
  narrowing") was wrong. Widening a narrowed mapping later means revoke, then approve, then reinterpret. Between those steps,
  observations under the old revision read `MAPPING_REVOKED` and live frames read `NO_APPROVED_MAPPING`.
  - Strict refusal is still the smaller change.
  - The outage is documented here.
  - An atomic `approve_mapping(..., supersedes=old_id)` is a follow-up proposal.
- **Enum and boolean meanings.** A boolean or enum target is approved on the values it was exercised with; values never seen
  are trusted on the adapter's word. Two tests pin this:
  - `test_LIMIT_one_exercised_value_does_not_validate_a_boolean_or_enum_meaning`: a decoder that always reports the fan off is
    approved;
  - `test_LIMIT_an_enum_meaning_is_approved_on_the_labels_it_was_exercised_with`: on the CW-3's own measured frames, which
    show the compressors running and idle but never faulted, a decoder that reads a fault as "idle" is approved, and frame
    21's faulted compressor projects KNOWN "idle", actionable.

  **Decision for you**, between two options:
  - (a) Trust only exercised labels. Any other label is stored as unauthorised. Cheap, but it cannot catch a wrong code that
    maps onto an exercised label.
  - (b) Move code tables (wire code to label) into the mapping as data, so each code is checked like a unit conversion, with
    unexercised codes unauthorised. Principled, and a moderate change to the contract, the CW-3 adapter and the tests.

  Numeric units already need two distinct values when they convert with an offset; a purely scaled unit is validated at one
  non-zero point. That assumes the true relation has no offset; requiring two points everywhere is part of the same decision.

## Correction 2: derived state cannot become authoritative after a restart (CENTRAL CHANGE #5, `140bafe`; completed in `3e6387c`)

**The rule.** After a restart, a derived value is actionable only if this process has re-derived it from the raw evidence.
Anything restored that has not been re-derived yet is shown, marked `DERIVATION_UNVERIFIED`, and authorises nothing. A restored
derivation that does not reproduce refuses the open.

**Mechanism.**
- **Only the ledger is persisted.** Resources, sources, mappings and their status, interpretations and observations are
  per-connection `TEMP` tables. They are never written to the file as tables, and other connections and processes cannot see
  them.
- **Every derivation is recorded in the ledger.** An ingest or a reinterpret appends, in the same transaction, a `derivation`
  record with:
  - the full content of what was derived;
  - the adapter fingerprints the gates saw;
  - the skew setting.

  These records *are* persisted derived content, protected only as well as the rest of the ledger. So they are not trusted as
  restored.
- **Opening refuses a file it cannot trust** (`LedgerTampered`, listing every problem). That covers a file:
  - that fails `PRAGMA integrity_check`, e.g. an index that disagrees with its table, which the critique reproduced;
  - whose schema differs from what the kernel installs, e.g. a dropped append-only trigger, or an extra trigger that would
    fire on the kernel's own writes; only `ANALYZE`'s statistics tables are ignored, by exact name;
  - whose hash chain is broken.
- **Opening restores, then checks everything it can without adapter code** (`DerivedStateMismatch` otherwise). A record must:
  - directly follow the payload or reinterpretation it derives;
  - cover exactly that event's raws;
  - be well formed, gate inputs included;
  - name, in every restored row, its event, its raw, the raw's source and receipt time, and a mapping proposed for that
    source before the event.

  A forger therefore cannot backdate a derivation into an earlier knowledge horizon or attribute it to another source, even
  where it cannot yet be re-derived.
- **Opening reconciles.** Each restored derivation whose adapters are installed is re-derived from its raw payload and must
  equal its record. Re-derivation uses:
  - the governance in force at the derivation's own event: mappings, their status, resources and source registration are read
    as of that ledger position, so a mapping revoked since is still applied to what it derived;
  - the adapters that ran, matched by fingerprint;
  - the record's gate inputs.

  A mismatch refuses the open. A derivation whose adapter is not installed stays restored but unverified. Any projection
  resting on it carries `DERIVATION_UNVERIFIED`, which blocks `actionable`. "Resting on it" means an observation of the target,
  or a surfaced quarantine, since a false quarantine record could be hiding a reading. `unverified_derivations()` lists what is
  pending.
- **Installing an adapter reconciles** what it can now re-derive. A derivation that does not reproduce raises, and the kernel
  then refuses to answer or write: its ledger holds a false record.
- **Gate inputs are not trusted to admit anything.**
  - A record's skew setting is unauthenticated. A derivation that reproduces only under the record's setting, and would be
    decided differently under the kernel's own, stays unverified.
  - A record claiming an adapter was absent or changed reproduces without running code. Such a forgery can suppress a reading,
    never invent a value, and the suppressed payload is surfaced by rule 8 (pinned, see limits).
- **While the kernel runs:**
  - it refuses to write if anyone else appended to the ledger since its last write;
  - before every read it catches up with rows another connection appended, verifying and reconciling each, and from then on
    only reads;
  - raw bytes it reads back are compared with the row hash it verified when it opened the file or wrote the row, not with the
    file's own digests, which a forger can recompute;
  - an append that a trigger planted after open silently discards is noticed;
  - another process cannot reach the governance tables the kernel derives with, so it cannot launder a false derivation into
    a genuine record. The critique reproduced exactly that attack against the earlier digest design.
- **`rebuild_into` is the same reconciliation into a fresh database, with every derivation required to reproduce.**
  - It copies only rows this kernel verified.
  - It accepts older adapter versions by fingerprint (`archived_adapters`).
  - It is all-or-nothing: on any problem it lists every one, keeps nothing, and removes a target file it created.
  - `rebuild_into(':memory:')` is a dry run.
- **Projections surface payloads received but never interpreted** (a derivation that did not commit) under the existing
  quarantine reason, so the remaining older answer is not silently the newest word. Whether such payloads should also block
  `actionable` is **a decision for you**. Today only the reason is added.
- **A bug the existing tests caught while building this.** The TEMP schema has its own `sqlite_sequence`. Read unqualified,
  it shadowed the ledger's and silently disabled tail-truncation detection. It is now read as `main.sqlite_sequence`, and
  mutant M78 guards it.

**How the design got here.**
- **Digests in the ledger, rejected.** The first design kept derived tables on disk, with digests in the ledger, and verified
  them at open. The design critique broke it, with reproductions, in four ways:
  - the kernel's own records could launder tampering done while it ran;
  - index corruption passed every table-level check;
  - autoincrement-id tricks made recovery impossible;
  - recovery needed every historical adapter version.
- **Records without reconciliation at open (`140bafe`), not enough.** The second design stored full derivation content and
  restored it at open. The implementation review then showed that the reviewer's attack still worked one level down:
  1. edit the value inside its derivation record;
  2. recompute the unkeyed chain;
  3. reopen.

  The false value came back KNOWN and actionable. Re-deriving was available only on request.
- **Reconciliation at every open (`3e6387c`).** This closes that attack. Re-deriving needs the adapter, and adapters are often
  installed after construction. "Unverified until re-derived" is what keeps a missing adapter from either refusing the file or
  trusting it.

**Tests** (`tests/kernel/test_startup_integrity.py`, 94 cases, plus changes in `test_replay`, `test_store`, `test_invariants`):
- **The reviewer's attack.**
  - Its literal form finds nothing to edit, and the truth survives a restart.
  - Carried into the ledger with the chain recomputed, it is refused at open.
  - Without the adapter it is served only as unverified, and installing the adapter stops the kernel.
- **Forged records.**
  - A forged appended derivation is refused at open.
  - 11 kinds of record inconsistent with the evidence it names are refused with no adapter installed.
- **Unverified state.**
  - A genuine history reopened without adapters is not actionable, then is verified once they are installed.
  - Derived state restored at open equals what was derived, actionability included, once reconciled; tested on a history with
    every status, every quarantine, a supersession and a revocation.
  - An unverified quarantine blocks action.
  - A reading admitted only under a laxer skew setting is not actionable for a stricter kernel.
- **The file itself.**
  - A dropped trigger, an extra trigger (including the `sqlite_stat`-named ones) and an index corruption are each refused.
  - `ANALYZE` is harmless.
  - A trigger planted after open that swallows appends is caught.
- **While the kernel runs.**
  - Other connections cannot see derived tables.
  - A foreign append stops the next write.
  - A reader follows the writer, reconciles what it follows, and stops at a false record.
  - A raw rewritten with its own hashes, its successor's link, or the whole chain to the tail recomputed is refused on
    read-back.
  - A rebuild copies only rows the kernel verified.
- **Histories that must still reconcile.**
  - A restart before the adapters were installed.
  - A different skew setting.
  - Older adapter versions supplied by fingerprint.
  - Opaque adapter values, recorded deterministically.
  - A rebuild with changed adapter code fails loudly and leaves no file.
- **Crashes.** A crashed derivation stays visible through a rebuild until an explicit reinterpret.

**Costs** (measured at 5,000 ingests = 10,007 ledger rows, 10.6 MB, on this 4-CPU container):

| Operation | Time |
|---|---:|
| open without adapters (restore and structural checks; 5,000 derivations left unverified) | 0.8 s |
| installing the two adapters (reconciles all 5,000) | 3.1 s |
| open with adapters (restore + reconcile) | 3.4 s |
| `rebuild_into(':memory:')` | 3.4 s |

- **Ledger size.** Two rows per ingest. Derivation records are about 91 % of the ledger's bytes in the CW-3 history (288 KB of
  316 KB).
- **Memory.** All derived state is in memory, plus one remembered row hash per ledger row.
- **Schema.** Schema version 3 -> 4; older files are refused, not migrated.

**Limits that remain (finding 2).**
- **The ledger is not authenticated.** Whoever can write the file can:
  - append a forged *payload* and derive it honestly, or rewrite a payload together with its record and recompute the chain.
    That is forged evidence, and nothing in the file can tell
    (`test_LIMIT_a_forged_payload_appended_with_write_access_is_evidence_like_any_other`);
  - suppress a genuine reading with a record claiming its adapter was absent. It reproduces, and the projection surfaces the
    payload as quarantined, but nothing blocks action (`test_LIMIT_reconciliation_trusts_the_gate_inputs_a_record_carries`);
  - delete the tail together with lowering `sqlite_sequence`, undetectably. Round 1's claim that the chain detects tail
    deletion holds only against a naive delete.

  Closing these needs a key or a head hash anchored outside the file. **Decision for you**; not started.
- **Verification needs the adapters that ran.** Each one needs the same code and configuration (the same fingerprint). An
  adapter upgraded in place under the same reference leaves older derivations unverified at open, and not actionable, until
  the older version is supplied (`rebuild_into(..., archived_adapters=...)`). That is visible, never silent.
- **One writer.** Readers each reconcile their own copy of the derived state.
- **Cost.** Reconciliation at open is linear in the ledger. A persisted, authenticated checkpoint is the obvious next step at
  scale; without authentication a checkpoint would reintroduce the problem this correction removes.

## Review of the implementation

Five reviewers each took a distinct lens and attacked commits `67107de` and `140bafe`:
- bypassing the safeguard with file access;
- replay determinism;
- the coverage rule and adapter identity;
- whether the tests have teeth;
- accuracy of the claims.

They worked in scratch copies and reproduced what they reported. A skeptic per lens then tried to refute each finding.
Everything confirmed is fixed in `1bd3176`, `03d6d92` and `3e6387c`, with a regression test and a mutant per item, unless
marked *decision*.

| Finding | Severity | Outcome |
|---|---|---|
| **The reviewer's attack still worked one level down.** Edit the value inside its derivation record, recompute the unkeyed chain, reopen: KNOWN and actionable, `verify_chain()` clean. Open restored records verbatim; only the opt-in `rebuild_into` re-derived them. Two reviewers found it independently. | blocker (reviewers); confirmed. The claims skeptic graded it minor, since in-file checks cannot stop a forger who rewrites the payload too. | **Fixed in `3e6387c`: reconciliation at every open.** Unverified derivations block action. The payload-rewriting forger is pinned as a LIMIT (ledger authentication, *decision*). |
| The open-time record check did not tie a record's content to its position. An appended record changed answers at *past* knowledge horizons and attributed claims to an unregistered source. | major | Fixed in `3e6387c`: every restored row must name its event, raw, the raw's source and receipt time, and a mapping of that source proposed before the event |
| A `RAISE(IGNORE)` trigger (planted with the `sqlite_stat` loophole, or after open) silently discarded the kernel's appends. Receipts were issued for evidence never written, and a revocation vanished at restart. | major | Fixed: the exemption is exact (`1bd3176`), and `store.append` checks the row is there afterwards (`3e6387c`) |
| A second kernel on one file answered from derived state frozen at open while stamping the file's newer horizon, and reported the writer's committed work as never interpreted (a regression introduced by #5) | major | Fixed: every read first catches up with rows another connection appended (each verified; all or nothing), and a kernel that has seen another writer refuses to write |
| The schema check's `ANALYZE` exemption matched any object named like `sqlite_stat%` (`_` is a wildcard): a trigger `sqliteXstat_evil`, plain DDL, survived open and could stop derivation records being written | major | Fixed: only the four statistics *tables*, by exact name |
| A unit that converts with an offset was approved on one reading: a wrong Fahrenheit conversion passed, and 32 F was then served as -19.2 C, actionable | major | Fixed: two distinct values for an offset unit, one non-zero value for a scaled unit (the zero rule had also wrongly refused a 0 F reference) |
| Adapter identity was the module text plus `__dict__`. A different class from the same module, changed inherited code, slot-held configuration, or a reordered routing table all inherited the approval | major | Fixed: class, every module in the hierarchy, all instance attributes typed and ordered; unencodable configuration is refused |
| Reconciliation takes the gate inputs (installed adapters, skew) from the record it checks. A forged skew admitted a reading 1 h ahead as KNOWN 35, actionable; a forged "adapter absent" suppressed a genuine reading. | major | Partly fixed in `3e6387c`: a skew setting can no longer admit anything (such a derivation stays unverified). A forged "adapter absent" can still *suppress* a reading, never invent one, and the payload is surfaced as quarantined; pinned (`test_LIMIT_reconciliation_trusts_the_gate_inputs_a_record_carries`). Closing it needs ledger authentication (*decision*) |
| Enum and boolean targets are approved on one exercised label: on the CW-3's own measured frames, a decoder that reads a fault as "idle" is approved, and frame 21 projects KNOWN "idle", actionable | major | **Decision**, pinned (`test_LIMIT_an_enum_meaning_is_approved_on_the_labels_it_was_exercised_with`). Options: trust only exercised labels, or move code tables into mappings as data so each code is checked |
| Conformance ignores the mapping's validity period | refuted by the skeptic as a defect of these commits | This is review item 4; deliberately a proposal (below), pinned since `ebdd6ae` |
| `read_verified` did not check the successor's link: a raw rewritten with its own hashes recomputed was re-derived by a running kernel | minor | The first fix (check the successor's link) was shown bypassable by the claims skeptic. Fixed in `3e6387c`: read-back is compared with the row hash this kernel verified at open or append, and a rebuild copies only such rows |
| Reconciliation could not use an older adapter version, so the prescribed path after `ADAPTER_CODE_CHANGED` made a ledger unreconcilable | minor | Fixed: `rebuild_into(..., archived_adapters=[...])`, matched by fingerprint |
| Untyped invalid values were stored via `repr()` (memory addresses), making records unreproducible | minor | Fixed: canonical JSON, else the type name |
| Text SQLite cannot store (a lone surrogate from a payload) crashed derivation after the raw committed and poisoned reinterpret batches | minor (pre-existing) | Fixed: malformed claim / no declared version (quarantine) |
| Rule 8 counted observations of superseded interpretations, so a payload reinterpreted into quarantine silently emptied the answer | minor (pre-existing) | Fixed |
| An adapter that mutates its own state was approved, then quarantined every payload | minor | Fixed: approval re-checks the fingerprint after the conformance run |
| `Fraction` or set configuration could not be fingerprinted | minor | Fixed (typed encoding) |
| A record with malformed gate inputs (fingerprints not a mapping) opened, then crashed `rebuild_into` with a bare `AttributeError` | minor | Fixed: gate inputs are type-checked at open |
| Two advertised record checks (version; "covers exactly its raws") had no test, and the placement check compared only labels | minor | Fixed: parametrised tests; mutants M101, M108 and M109 |
| The scenario-1 regression tests were confounded by the overlap gate | refuted: the skeptic found the assertions still discriminate | Tightened anyway: the approved revision is revoked first, so only coverage can refuse |
| Documentation and docstrings overclaimed. Examples: "there is nothing on disk to edit"; the store docstring had dropped the rechain disclosure; status, counts, diff and size figures were stale. | minor | Fixed in this report and the docstrings; round-2 statements carry *[Round 3]* marks |

**Not fixed, by decision.**
- Enum and boolean coverage (above): a decision for you.
- The validity period: review item 4, proposed below.
- Anything that needs ledger authentication: a decision for you.

## Proposal for review item 3: append-only resource-schema evolution (not implemented)

**Today.** `register_resource` refuses any spec that differs from the registered one ("identity is immutable"). A device that
gains a sensor therefore needs a new resource identity, which breaks continuity of everything keyed by the old one.
`test_LIMIT_a_registered_resource_cannot_gain_a_property` pins this.

**Proposal.** A resource keeps one stable `resource_id`, and its schema evolves only by appending revisions.

1. **New ledger event.** `resource_revised` carries `{resource_id, revision: n + 1, add: {property: PropertySpec}, rationale, actor}`.
   - The first registration is revision 1.
   - Revisions are append-only and numbered without gaps.
   - The resource's identity never changes.
2. **Only additions in this proposal.**
   - An existing property's spec (type, unit, range, tolerance, TTL) is never edited in place.
   - Changing a property's meaning means adding a new property name, and deprecating the old one in a separately approved
     step.
   - Removing a property is never allowed; deprecation stops new claims and keeps all history.
   - Redefining a property in place is deliberately out of scope. It would silently re-judge history.
3. **History keeps its interpretation, bitemporally.**
   - The derived `resource` table keeps one row per revision, with `at_seq`.
   - The spec in effect at knowledge horizon `upto_seq` is the latest revision whose `at_seq <= upto_seq`.
   - A claim is validated against the spec in effect when it is *derived*, which is the event that derived it, ingest or
     reinterpret. Old observations keep their original validation.
   - Re-judging old payloads under a new revision is an explicit, recorded `reinterpret`. The derivation record shows
     which revision was used.
4. **Mappings and approvals.**
   - A mapping may target a property only if it exists at proposal time.
   - Approval needs coverage as today (correction 1). Adding a property to a resource never widens an existing mapping:
     the mapping's allow-list is unchanged until a new revision of the mapping is approved.
5. **Size estimate.** About 40 kernel lines (one event kind, a revision column, spec-at-horizon lookups in `project.py` and
   `interpret.py`) and about 15 tests. It would be CENTRAL CHANGE #6.

**Acceptance tests (proposed).**
- **R-1 Identity and history unchanged.** Adding a property keeps the `resource_id`; every projection at an earlier horizon is
  byte-identical before and after the revision.
- **R-2 No retroactive widening.** A mapping proposed before the revision cannot target the new property; a new mapping
  revision that does needs coverage for it.
- **R-3 In-place edits refused.** Editing or removing an existing property is refused with a reason; deprecation is recorded
  and keeps history.
- **R-4 Reinterpretation is explicit.** A payload received before the revision but reinterpreted after it is judged by the
  revision in effect at the reinterpret event, and its derivation record says so.
- **R-5 Restart and reconciliation.** The revision survives a restart and `rebuild_into` reproduces it.

## Proposal for review item 4: validating a meaning vs attesting when it held (not implemented)

**Today.** Two questions are conflated:

| Question | What answers it today |
|---|---|
| *What does this mapping mean?* (semantic validation) | Conformance cases: independently known values the mapping reproduces |
| *When did that meaning hold?* (temporal validity) | The mapping's `valid_from` / `valid_until`: an operator assertion with no evidence requirement |

As the review found, a period can be approved using only evidence from outside it.
`test_LIMIT_a_meaning_can_be_approved_for_a_period_using_evidence_from_outside_it` pins that today.

It also happens in the F2 operator-response test. The "PWR unknown" revision covering frames 20-30 is validated with frames 19
and 31, both outside its period.

**Proposal.** Keep semantic validation as it is. Add a separate, explicit **validity attestation** for each bound of a
period, recorded in the approval event:

1. **Record which cases fall inside the period.** For each conformance case, the approval event records whether its receipt
   time falls inside the period. This is visible today in the per-case `received_at_us`, but not computed.
2. **Require a basis for every finite bound.** Each `valid_from` and `valid_until` must carry one of three kinds of basis:

   | Basis | What it is | What it needs |
   |---|---|---|
   | `measured` | An in-period conformance case close to the bound | A tolerance for "close", declared by the operator, e.g. the case lies within the period and within N hours of the bound |
   | `bracketed` | A passing measurement on one side and a failing one on the other | The bound sits between them; the record names both cases (e.g. frame 19 passes and frame 31 fails under the old meaning) |
   | `asserted` | An operator statement with provenance | e.g. a firmware rollout record |

3. **Weak bounds are explicit.**
   - An open bound (None) is allowed only with `asserted`.
   - Observations derived under a bound whose basis is only `asserted` carry a new uncertainty, `VALIDITY_ASSERTED`, which
     blocks `actionable`, like `MEANING_UNCORROBORATED`.
   - A gap revision (meaning unknown) needs no attestation for the unknown field, because it authorises nothing for it. It
     still needs one for the fields it does map.
4. **Approval is refused when a period has no in-period evidence and no attestation.** The refusal says which bound lacks a
   basis.

**Acceptance tests (proposed).**
- **V-1 No basis, no approval.** A bounded mapping with no in-period case and no attestation is refused. The denial names the
  bound and the missing basis.
- **V-2 Bracketed bounds are evidence.** The F2 operator response passes with `bracketed` bases: frame 19 measured-good,
  frame 31 measured-bad. Its gap revision's non-PWR fields need an in-period case or an explicit attestation.
- **V-3 Asserted bounds block action.** With only `asserted` bounds, observations in the period carry `VALIDITY_ASSERTED` and
  are not actionable.
- **V-4 The ledger records the basis.** Approval events record each case's in-period flag and each bound's basis. `explain()`
  shows them.
- **V-5 Nothing in the pinned behaviour changes unless it is approved.** The limitation test above is replaced, not deleted
  silently.

**Size estimate.** About 30 kernel lines and about 12 tests, with a new reason code. It would be CENTRAL CHANGE #7. It depends
on no other proposal.

## Focused test report (round 3)

Environment: Python 3.11.15, SQLite 3.45.1, pytest 9.1.1, Linux, 4 CPUs. Every test is deterministic: fake clock, fixed
fixtures, seeded randomness. Commands, run on the head of this branch:

```
python3 -m pyflakes src tests tools                                   # clean
python3 -m pytest -q -p no:cacheprovider                              # 723 passed (0 skipped, 0 xfailed), ~60 s
for s in 0 1 2; do PYTHONHASHSEED=$s python3 -m pytest -q -p no:cacheprovider; done   # 723 passed under each seed
python3 tools/mutation_check.py --jobs 3                              # 107 mutants: 106 killed, 1 equivalent (M46), 0 unexpected (see below)
git diff --stat 2c65b46 -- src/guppi/kernel                           # since the freeze (below)
git diff --stat ddab454 -- src/guppi/kernel                           # since round 2 (below)
```

The 2 skipped tests in a mutation baseline are expected: the mutation tool copies the tree without `.git`, so the two
Git-history checks skip there (as in the reviewer's ZIP).

**Focused: finding 1 (coverage).** 17 tests, 28 cases with both identifier sets, all pass:

| Test | What it shows |
|---|---|
| `test_a_mapping_cannot_be_approved_on_evidence_for_only_some_of_its_targets` | **The reviewer's case.** Three targets, evidence for one: refused, both gaps named, the denial recorded, nothing served |
| `test_coverage_may_be_pooled_across_cases` | Partial cases that together cover the mapping are enough |
| `test_every_accepted_unit_needs_its_own_evidence` | `C` accepted but only `F` exercised: refused |
| `test_a_conversion_with_an_offset_needs_two_distinct_readings` | A wrong Fahrenheit conversion fitted to one reading is refused; the second reading exposes it |
| `test_a_zero_reading_is_valid_evidence_for_a_conversion_with_an_offset` | 0 F counts for an offset unit |
| `test_a_conversion_exercised_only_at_zero_is_not_covered` | Zero checks no scale |
| `test_every_device_in_a_mapping_needs_its_own_evidence` | A second device needs its own evidence |
| `test_a_unitless_reading_covers_its_unitless_conversion` | A missing unit counts as the unitless unit |
| `test_reconfiguring_an_approved_adapter_is_a_change_of_code_identity` | Configuration is part of identity, so a re-routed adapter is not run |
| `test_slotted_configuration_is_part_of_the_identity`, `test_a_different_class_from_the_same_module_is_a_different_adapter`, `test_the_order_and_types_of_configuration_matter`, `test_exact_and_set_valued_configuration_can_be_fingerprinted_but_unknown_objects_cannot`, `test_an_adapter_that_changes_its_own_state_while_being_exercised_is_not_approved` | Adapter identity cannot be sidestepped |
| `test_the_hello_frame_after_the_firmware_update_keeps_the_nameplate_and_reset_reason_but_cannot_trust_them_yet` | CW-3: unevidenced targets are kept, unauthorised |
| `test_LIMIT_one_exercised_value_does_not_validate_a_boolean_or_enum_meaning`, `test_LIMIT_an_enum_meaning_is_approved_on_the_labels_it_was_exercised_with` | Pinned limitation (decision) |

**Focused: finding 2 (restart).** `tests/kernel/test_startup_integrity.py` (94 cases) and `tests/kernel/test_replay.py`
(14), plus 4 store tests and a rule-8 test: 118 cases, all pass. The cases that matter most:

| Test | What it shows |
|---|---|
| `test_the_reviewers_attack_finds_no_derived_state_on_disk_and_the_truth_survives_a_restart` | **The reviewer's attack as described**: no derived table in the file to edit |
| `test_the_reviewers_attack_carried_into_the_ledger_with_the_chain_recomputed_is_refused_at_open` | **The same attack on the derivation record, chain recomputed**: refused at open |
| `test_without_its_adapter_a_rechained_edit_is_served_only_as_unverified_and_installing_the_adapter_stops_the_kernel` | Without the adapter: KNOWN 35 but not actionable, `DERIVATION_UNVERIFIED`; installing the adapter raises and stops the kernel |
| `test_derived_state_restored_at_open_is_unverified_until_re_derived_and_then_equals_what_was_derived` | **No answer is actionable until re-derived.** On a history with every status, with no adapters, the restored rows are identical but no answer is actionable; with adapters, everything equals what was derived |
| `test_a_forged_but_well_formed_appended_derivation_is_refused_at_open` | Forged appended record: refused |
| `test_a_record_inconsistent_with_the_evidence_it_names_is_refused_at_open_without_any_adapter` | 11 record forgeries refused with no adapter: wrong version, wrong coverage, gate-input types, backdating, another source, another receipt time, another mapping |
| `test_a_reading_admitted_only_under_a_laxer_skew_setting_is_not_actionable_for_a_stricter_kernel` | Gate inputs cannot admit a reading |
| `test_an_unverified_quarantine_blocks_action_too_because_it_may_hide_a_reading` | A quarantine that cannot be re-derived blocks action |
| `test_a_reader_reconciles_what_it_follows_and_stops_at_a_false_record` | Readers reconcile what they follow |
| `test_raw_bytes_rewritten_with_their_hashes_recomputed_are_still_refused_when_read_back` | Read-back is refused at three depths of recomputed chain |
| `test_an_append_silently_discarded_by_a_trigger_planted_while_the_kernel_runs_is_refused` | Planted swallowing trigger |
| `test_a_dropped_append_only_trigger_...`, `test_an_extra_trigger_...`, `test_a_trigger_named_like_the_statistics_tables_...`, `test_an_index_that_disagrees_with_its_table_...` | File-level refusals |
| `test_LIMIT_a_forged_payload_appended_with_write_access_is_evidence_like_any_other`, `test_LIMIT_reconciliation_trusts_the_gate_inputs_a_record_carries` | Pinned limitations (ledger authentication, decision) |

**Items 3 and 4 (proposals only).** `test_LIMIT_a_registered_resource_cannot_gain_a_property` and
`test_LIMIT_a_meaning_can_be_approved_for_a_period_using_evidence_from_outside_it` pin today's behaviour (4 cases, pass).
Nothing was implemented for either.

**Tests per module** (723 in total):

| Module | Tests | Module | Tests |
|---|---:|---|---:|
| kernel/test_contract | 51 | kernel/test_registration | 59 |
| kernel/test_ingest | 76 | kernel/test_replay | 14 |
| kernel/test_invariants (oracle) | 61 | kernel/test_startup_integrity | 94 |
| kernel/test_meaning | 38 | kernel/test_store | 32 |
| kernel/test_projection | 91 | kernel/test_time | 54 |
| kernel/test_quarantine | 68 | test_contract_stability | 7 |
| | | test_unfamiliar_source (CW-3) | 78 |

**Mutation testing.** The catalogue is the round-2 catalogue plus every round-3 mutant (round-3 mutants are named
M61-M110). Each round-3 mechanism has at least one mutant that disables it:
- coverage of targets, units, offsets and zero;
- each part of adapter identity;
- each open-time check;
- reconciliation at open, on install and on catch-up;
- as-of governance;
- the skew rule;
- `DERIVATION_UNVERIFIED` blocking action;
- read-back against the remembered hash;
- the append check.

Result, reported as run:

1. **Full run** on the final kernel and tests: baseline 721 passed and 2 skipped; 98 mutants killed; tool exit 1. Nine
   catalogue entries no longer matched the code, because of my own late kernel edits, and the tool refused them as stale
   rather than counting them: M10, M11, M46, M47, M48, M79, M95, M104 and M105.
2. **Rerun of those nine**, re-targeted with only the catalogue text changed: 8 killed, and M46 survived as its documented
   equivalent. Exit 0.

Together, 107 mutants: 106 killed, 1 equivalent, 0 unexpected. All 107 patterns now apply exactly once. A single
uninterrupted full run takes about 80 minutes here and was not repeated after the re-targeting.

Every round-3 mutant (M61-M110) is killed by a behavioural test. Most relevant to the two corrections:

| Mutant | Killed by |
|---|---|
| M61-M64, M80 (coverage of targets, units, offsets, zero) | `test_registration` coverage tests |
| M65, M81-M84 (adapter identity: configuration, class, slots, order, re-check after conformance) | `test_quarantine` identity tests, `test_ingest` reconfiguration |
| M94 (restored derivations trusted without re-deriving) and M95 (no reconciliation at open) | the rechain and unverified-state tests |
| M96-M98 (`DERIVATION_UNVERIFIED` ignored, not looked for, or quarantines not counted) | `test_replay`, `test_an_unverified_quarantine_blocks_action_too_because_it_may_hide_a_reading` |
| M99 (governance read as of now) | `test_derived_state_restored_at_open_..._then_equals_what_was_derived` (a revoked mapping) |
| M100 (a laxer skew setting verified) | `test_a_reading_admitted_only_under_a_laxer_skew_setting_...` |
| M101-M103, M108, M109 (open-time record checks) | `test_a_record_inconsistent_with_the_evidence_it_names_...` |
| M104 and M105 (install does not reconcile; the kernel keeps answering after a false record) | the install tests |
| M90 and M110 (read-back and rebuild trust the file's own hashes) | the read-back and rebuild tests |
| M107 (a discarded append not noticed) | the planted-trigger test |

**The diff.** The full kernel diff since the freeze is `docs/experiments/01-kernel-diff-since-freeze.patch`, kept equal to
`git diff 2c65b46 -- src/guppi/kernel` by a test.

```
since the freeze (2c65b46)                      since round 2 (ddab454)
 src/guppi/kernel/__init__.py  |   4 +-
 src/guppi/kernel/contract.py  |  90 ++++--      src/guppi/kernel/contract.py  |  13 +-
 src/guppi/kernel/interpret.py | 199 ++++++---    src/guppi/kernel/interpret.py | 130 ++++--
 src/guppi/kernel/kernel.py    | 477 ++++++----    src/guppi/kernel/kernel.py    | 447 ++++++----
 src/guppi/kernel/project.py   | 263 ++++++---    src/guppi/kernel/project.py   |  58 ++-
 src/guppi/kernel/store.py     | 162 +++++--     src/guppi/kernel/store.py     | 150 +++++--
 6 files, +958 -237                              5 files, +647 -151
```

| Round-3 commit | Kernel | Tests |
|---|---|---|
| `ebdd6ae` pin items 3 and 4 as LIMIT tests | none | 2 tests |
| `67107de` CENTRAL CHANGE #4 (coverage) | +40 -9 | +205 -35 |
| `140bafe` CENTRAL CHANGE #5 (records, TEMP tables, open checks) | +335 -109 | +309 -40 |
| `1bd3176` review fixes to #4 and #5 (ledger row 6) | +108 -36 | +172 -3 |
| `03d6d92` review fixes to #4 (ledger row 7) | +64 -15 | +150 -10 |
| `3e6387c` reconciliation at open (ledger row 8) | +268 -150 | +285 -59 |

Kernel size: 2,237 lines (1,664 code), up from 1,741 after round 2 and 1,516 at the freeze.

**What was not independently verified here either.**
- The genuine process-kill tests were run by the reviewer, not here: crash tests in this suite raise inside one process.
- No SQLite build at or above 3.51.3 was available.
- The mutation catalogue was chosen by the author of the code. It is evidence that the tests have teeth, not a proof of
  coverage.

## Remaining limitations and decisions (round 3)

| # | Limitation | Pinned by | Decision needed |
|---|---|---|---|
| 1 | A boolean or enum target is approved on the labels it was exercised with. A decoder that reads a fault as "idle" passes on the CW-3's own measured frames. | `test_LIMIT_one_exercised_value_...`, `test_LIMIT_an_enum_meaning_...` | (a) trust only exercised labels, or (b) code tables as mapping data, each code checked |
| 2 | One non-zero point validates a purely scaled unit (assumes no offset) | correction 1 text | Require two points for every numeric unit? (A second reference case for almost every synthetic approval) |
| 3 | The ledger is not authenticated. A forged payload, appended or rewritten with the chain recomputed, is evidence like any other; a forged "adapter absent" record can suppress a reading (surfaced, not blocked); tail deletion with `sqlite_sequence` lowered is undetectable | `test_LIMIT_a_forged_payload_...`, `test_LIMIT_reconciliation_trusts_...` | A key (HMAC) or a head hash anchored outside the file |
| 4 | Verification needs the adapter versions that ran; without them, derivations stay unverified (not actionable) | `test_reconciliation_accepts_older_adapter_versions_by_fingerprint` | Keep old adapter versions archived, or accept unverified history |
| 5 | Payloads received but never interpreted are surfaced as a reason, but do not block action | correction 2 text | Should they block `actionable`? |
| 6 | Widening a narrowed mapping means revoke, approve, reinterpret, with a gap in between | correction 1 text | Approve `approve_mapping(..., supersedes=)` as a follow-up? |
| 7 | Resource schemas cannot evolve | `test_LIMIT_a_registered_resource_cannot_gain_a_property` | Item 3 proposal |
| 8 | A validity period can be approved on evidence from outside it | `test_LIMIT_a_meaning_can_be_approved_for_a_period_...` | Item 4 proposal |
| 9 | Reconciliation at open is linear in the ledger: 3.4 s at 10,000 rows | correction 2 costs | An authenticated checkpoint, if and when scale matters |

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
public type gained fields. *[Round 3: five central changes, with ledger rows 6-8 for defects found in #4 and #5; schema 1 -> 4.]*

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
- **CW-3 frames 23 and 24 (no device clock).** The 20 claims that round 1 stored as invalid are now valid and bounded. *[Round 3:
  19 of the 20. Frame 23's only claim, a reset reason, is now stored as unauthorised, because no independent evidence covers that
  target (correction 1).]* Each window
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
| *[Round 3]* kernel after #4, #5 and review fixes | 2,237 | 1,664 | 247 | 307 |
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
your decision. *[Round 3: item 2 is gone, as a consequence of correction 2, together with the derived tables' foreign keys to
`ledger(seq)`. Restored rows are now tied to their ledger position by the open-time record checks instead.]*

| # | Item | Size | Why it is doubtful |
|---|---|---:|---|
| 1 | The `estimated` status and `Basis` | about 15 kernel lines, about 10 tests | No source in the experiment produces estimates except one synthetic test source; it tests a rule nobody needs yet. |
| 2 | Append-only triggers on the *derived* tables | small code, many test cases | The derived tables are rebuildable from the ledger by design. Protecting them adds triggers and test surface without protecting evidence. *[Round 3: gone. Derived tables are no longer persisted.]* |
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
*[Round 3: the figures below are the round-2 state; the current diff is in the round-3 test report.]*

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
- **Store schema 3 cannot open older ledgers.** *[Round 3: schema 4; versions 1-3 are refused.]* A version-1 or version-2 file is refused, not migrated. That is acceptable for an
  experiment, not for a deployment.
- **Unchanged from round 1:** one unfamiliar source (n = 1); the same author for kernel, tests and oracle; the same model family for
  the blind vendor; unauthenticated actors and source identities; single process; no performance or long-horizon data; a ledger that
  is tamper-evident, not tamper-proof; and mutants I chose, not a coverage proof.

## Decisions for you (round 2)

*[Close-out: decided. The cut list: `estimated` is retained; trigger cleanup on rebuildable tables is deferred (nothing remains to
clean up); items 3-4 were settled by later rounds. The CW-3 delivery bound stays provisional until independently validated
(FW-9). B-F2-1 to B-F2-6 remain proposed Milestone B criteria, pending review. SQLite: tested on 3.53.4 with the DELETE journal
(round 4); WAL is not used. See "Milestone A close-out".]*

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
| Unknown semantics never become trusted state | **Met until meaning was explicitly approved; then see F2.** Before approval: 35/35 frames quarantined, 0 observations. A wrong reading of `PWR` was refused by independently measured values. *[Round 3: weaker than stated. The alarm cause, the reset reason, the firmware-2 nameplate, and firmware 2 for device 2E90B4 were approved with no independent evidence for them; correction 1 refuses that and narrows the mappings.]* |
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
| Explicit, recorded release of the 35 quarantined frames | 33 interpreted, 2 stay quarantined (`adapter_error`: frame 10 truncated, frame 13 fails its CRC); **948 observations: 843 valid, 105 invalid** *[Round 3: 858 valid, 90 invalid; see round 3.]* |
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
  *[Round 3 correction: no rewrite is needed. Anyone who can write the file can APPEND rows that verify, and can delete the tail if
  they also lower `sqlite_sequence`.]*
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
