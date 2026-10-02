# Experiment 01 - the evidence contract

**Status:** complete. Stage 1 (kernel) and stage 2 (unfamiliar source) are done; one central change was required (see the ledger).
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
| 3 | `CENTRAL CHANGE #3` (F2) | `src/guppi/kernel/contract.py`, `src/guppi/kernel/interpret.py`, `src/guppi/kernel/kernel.py`, `src/guppi/kernel/project.py`, `src/guppi/kernel/store.py` | **Finding F2, approved first step.** The frozen contract could not say that a field's meaning is unconfirmed, could not hold two meanings for one schema version over different periods, did not record what an approval rested on, and kept only the interpreted value. Added: the value and unit as reported beside the interpretation; `SourceMapping.revision` (unique per source and schema version) and a receipt-time validity period (gate `OUTSIDE_MAPPING_VALIDITY`; approval refused only for *overlapping* periods; `reinterpret` refused outside the period); required per-case provenance, recorded in approval and denial events; `TargetSpec.requires_corroboration` -> `MEANING_UNCORROBORATED`, which blocks `actionable` unless an agreeing source without the mark supports the answer; conformance judges only what a mapping authorises and refuses a case that expects nothing. Store schema 2 -> 3. **None of this detects a silent change of meaning** (see F2). |


---

# Results (written after stage 2)

## Verdict

**The hypothesis is not satisfied as stated: one change to central kernel logic was required** (CENTRAL CHANGE #1, ten lines in
`project.py`). It is satisfied in every other respect the report lists, with two qualifications that matter more than the verdict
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
| Mutation check | 34 deliberate breaks, each applied to a scratch copy and run against the whole suite: 26 in the kernel, 8 in the S3 adapter/mapping. **33 were killed on the first run; 1 survived** (M33: the terminator check disabled) because my "no terminator" frame test was rejected for a different reason (the slicing happened to eat a CRC digit). I added a case that only the terminator check can refuse (a valid frame ending in a junk byte) and re-ran it: killed. A targeted check also showed that my first batch test did **not** guard CENTRAL CHANGE #1 (equal timestamps hid the difference); fixed and re-verified. Several S3 mutants were killed by the shared onboarding fixture failing, not by an individual assertion. Mutants are ones I chose: this shows the tests notice those breaks, not that coverage is complete. |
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
| Device with no clock (frames 23, 24) | 20 claims stored as invalid (`missing_timestamp`) - see F1 |
| Silent change of `PWR` (frames 30-35) | 23 out-of-range values caught; **7 wrong values admitted as valid** - see F2 |

## Findings

**F1 - receipt-anchored relative time is not expressible (pre-registered as P4; a capability gap, not a defect).**
The vendor says that when a frame has no `TB` the receiver should anchor sample times to its own time of receipt. An adapter is a pure function of
one payload and the contract never invents a time, so those 20 claims are preserved but unusable. This is safe, and it is data the vendor calls good.
It did *not* force a central change (the safe behaviour needed none), so it is not counted in the ledger. A strict `xfail` test pins the gap.
A fix would be central: tell the adapter the receipt instant, or let a mapping declare an explicit time anchor.

**F2 - a silent change of meaning is only partly caught (pre-registered as P1; the report's stated defence does not hold).**
The report's defence against a firmware change of meaning is "schema versioning and rejection of unverified mapping". This vendor redefined `PWR`
(25 W counts, then percent of nameplate, then watts) and the second time did **not** change the firmware marker, so versioning has nothing to key
on. Range validation catches the large running values (1779-1912 against a 0-255 range). It cannot catch the idle values 40-46: those are valid
percentages, they are really watts, and the kernel admits all 7 of them. Right after frame 32 a live consumer sees the compressor "drawing 42 % of
nameplate" with status `known`; the truth is about 1.7 %. The kernel did exactly what its contract promises; the contract promises less than the
report's defence assumes. The honest remedies are outside this milestone: cross-signal plausibility expectations (PWR against IC x VL is
inconsistent by a factor of ~25), or mappings scoped to a window of frames (SQ/time), neither of which the evidence contract has.

**F3 - a defect in the frozen projection rule, exposed only by batched payloads (CENTRAL CHANGE #1).**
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

## Decisions for you

1. **F1:** accept preserved-but-unusable, or authorise a central change (receipt instant to the adapter, or an explicit time anchor in the mapping).
2. **F2:** accept as the known limit of Milestone A and carry it into Milestone B as a requirement (cross-signal expectations), or add mapping validity windows now.
3. **F3:** keep the fix (it is one commit and can be reverted on its own), or revert it and treat F3 as a standing defect.
4. **SQLite:** run this on a build >= 3.51.3 before relying on any durability claim.

## Reproduce and review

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
