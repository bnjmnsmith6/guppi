# Experiment 01 - the evidence contract

**Status:** stage 1 complete and the kernel is frozen; stage 2 (the unfamiliar source) has not started.
This document is committed at the freeze, *before* any of the unfamiliar source's materials were read, so that the
expectations below can be judged against what actually happened rather than rewritten afterwards.
Results, failed assumptions and the final central-change ledger are appended after stage 2.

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
3. **Freeze.** Tag `evidence-kernel-freeze` marks the kernel as it stood at the end of stage 1.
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
| 1 | commit titled `CENTRAL CHANGE #1` | `src/guppi/kernel/project.py` | **Finding F3.** Batched payloads (one CW-3 frame carries up to 8 samples) exposed a defect in the projection rule: every invalid observation was ordered by *receipt* time, so one bad early sample in a batch outranked the valid samples taken after it and the target read INVALID until the next frame. Not detectable with single-claim payloads. No adapter-side workaround exists (an adapter must not make trust decisions or drop invalid evidence). Fix: an observation is placed at the instant it claims unless its *timestamp* is the defect (missing / zone-less / ahead of receipt). |
