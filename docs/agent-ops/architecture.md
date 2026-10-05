# Agent operations: the engineering feedback loop (architecture)

**Status: version 2, revised after an adversarial design critique; it describes the code in this pull request.** Version 1
was the proposal, committed before any implementation (f672684). Five independent critics reviewed it (first
principles, an untrusted agent as adversary, forensic reconstruction, security, practical integration) and a synthesis
ranked their roughly 85 findings. Section 13 maps every accepted and rejected change to what was built.

**What this is.** It is a development-control layer, so that untrusted coding workers can later help maintain GUPPI. It
lets a worker do six things:
- observe a failure and reproduce it;
- propose and implement a change in isolation;
- have that change independently verified;
- record what happened;
- obtain the owner's approval;
- watch for regressions afterwards.

It can also review its own records for gaps (section 8).

**What this is not.**
- It is not an autonomous coding swarm. Nothing here starts, schedules or coordinates agents.
- It grants no agent merge authority. Approval and merge are the owner's actions on GitHub, and the tooling only checks
  them.
- It touches no household credential and no runtime code. Nothing under `src/` imports it, it imports nothing from
  `guppi`, and the runtime evidence kernel is unchanged (a test and CI check all three).

## 1. The invariant, and the trust model that follows from it

**The invariant.** A task is not complete because code was written, tests ran, CI turned green, or a worker said so.
Completion needs **independent acceptance evidence against explicit criteria**, produced by someone other than the
author of the change, and the owner's verified decision.

**Every record is a claim.** A record says who claims what, how it was obtained, and when. The tooling treats a record as
evidence with a stated basis, never as a fact:

| Basis | Meaning | Can it satisfy a guard? |
|---|---|---|
| `self_reported` | a worker's statement: "all tests pass", a hypothesis, a verdict's reasoning | never on its own |
| `tool_recorded` | written by the recorder while it ran a command: exit code, timings, output hashes, exact JUnit outcomes, the commit and tree it ran against | yes, for runs. It is unauthenticated JSON: it shows that a run was recorded, not that it happened as described, and never that no other run happened |
| `external` | a fact held by an authenticated system and copied with the time it was checked: a GitHub review, a merge, an issue comment, an Actions run | yes, once verified through the API. GitHub's own records may later expire or be deleted |

**The protections, from strongest to weakest.**
1. **The owner's actions on GitHub**, verified through the API: a review by the owner's login on exactly the approved
   candidate, a merge by the owner, and branch rules on `main` that make that review mandatory. This holds only if agents
   act under a GitHub identity that is not the owner's (below).
2. **Re-execution by CI.** CI replays the committed logs, re-runs the acceptance criteria against the base and the
   candidate (`verify.replay_acceptance`), recomputes candidate identity and change classes from git, and checks that
   committed logs only grow. A worker that writes the log by hand passes the state machine, but not these checks.
3. **The verifier's own runs**, made in a fresh export of the candidate with the base's test oracle, isolated from the
   worker's environment (section 4). They are `tool_recorded`: strong against a careless or deceptive implementer, weak
   against a worker that forges JSON.
4. **Separation of duties in the records.** Roles come only from the owner's assignments, and a patch author can never
   verify, release-check, dispose of a finding about its work, or report on it. Against one malicious agent holding
   several identities this catches honest mistakes, not deliberate forgery: identities in records are unauthenticated.

**The tamper evidence is git history, not the hash chain.** Each log is hash-chained, which detects corruption,
reordering and naive edits. Whoever writes a log can rewrite and re-chain all of it. What catches a rewrite is that a
log, once pushed or committed, may only be extended: the records branch refuses non-fast-forward pushes, every reader
checks that each records commit only appends, and CI checks committed logs commit by commit (section 2).

**This repository today (checked read-only on 2026-10-05).**
- The GitHub credential that agent sessions here use authenticates as the owner's login, `bnjmnsmith6`, with admin
  rights.
- `main` has no branch protection and no ruleset.
- Pull requests #1 to #5 were opened and merged under that same login, and #5 has no review.

So **owner approval in this repository is today a convention, not a control**: an agent session could merge, push to
`main` or change settings, and GitHub would attribute it to the owner. The tooling cannot prevent that. It fails closed
instead: in a real (non-synthetic) task, APPROVED and MERGED are refused unless GitHub verification shows an owner review
of a pull request the agent did not open under the owner's login, and branch rules that require it
(`approval_unverified`, `owner_review_not_enforced`). The owner's settings that would make approval a control are listed
in `procedures.md`. The experiment shows both outcomes (`experiment-01.md`, H3 and H4).

## 2. Where it lives

```
docs/agent-ops/                     contracts and reports
  architecture.md                   this document
  event-schema.md                   the event format guppi.agentops.event/1
  state-machine.md                  states, transitions, guards, refusal codes
  roles.md                          role contracts
  procedures.md                     safe operating procedures, what enforces each, the owner's GitHub settings
  gap-report.md                     the Observability Gap Report format
  opentelemetry.md                  the evaluation and recommendation
  grokbot-proposal.md               the worker contract a future worker would use, and how it would be phased in
  experiment-01.md                  the synthetic incident, the attack table, and the results
tools/agent_ops/                    standard library only; nothing in the runtime depends on it
  schema.py                         canonical JSON, event ids, strict parsing
  records.py                        the shared decision path (scan, stale view, guard, refusal), a local store, export
  branchstore.py                    the canonical store: a records branch per task, appended by compare-and-swap pushes
  redact.py                         secret and personal-data detection and scrubbing
  capture.py                        runs a command and records what happened; isolated runs for acceptance
  change.py                         candidate identity, change classes, the oracle-restoring export, merge tree check
  policy.py                         which paths are control plane, oracle, records, persistent state; the owner login
  machine.py                        replay, per-kind checks, transition guards
  audit.py                          detectors evaluated inside the guards
  recorder.py                       how a worker writes: computes every fact a worker must not declare
  verify.py, github.py              CI's independent checks; read-only GitHub verification
  gaps.py, history.py               the Observability Gap Report and the Incident Historian's report
  correlation.py                    the task id and how it travels
  ci.py, cli.py                     'agentops ci-check'; the worker command line
  experiment/                       the sandbox, the scripted world, the scenarios, the runner
tools/agentops.py                   python3 tools/agentops.py ...
dev-records/                        development records only: data, never read by the runtime
  agent-ops/tasks/<task-id>.jsonl   committed task logs (only ever extended)
  agent-ops/experiment-01-results.json
tests/agent_ops/                    the foundation's tests (run by the existing CI)
.github/workflows/tests.yml         hardened gate, and 'agentops ci-check' with the merge base's validator
```

**Where a task's log lives while the task runs.** On a records-only branch, `agent-ops/records/<task-id>`, of the
repository. Every append (`branchstore.py`):
1. fetches the branch into a private cache, refusing it if it no longer extends what this recorder saw before or if any
   commit on it does not only append;
2. validates the log and decides against its tip (the same `records.decide` every store uses);
3. commits one more line, with the trailers `Agent-Task` and `Agent-Log-Head: <seq>:<event_id>`;
4. pushes without force. A lost race re-fetches and decides again.

Code branches never carry records (the recorder refuses such a patch, and `ci-check` fails such a pull request), so
recording never moves a candidate's head, an approval is never part of the change it approves, and the events after a
merge have a home. When a task ends, a records-only pull request brings its log to `dev-records/`. A worker that may only
push its own branch (a fork-only worker) would submit through an inbox and a sequencer: specified in
`grokbot-proposal.md`, not built.

A local store (`records.Store`, under the user's state directory, mode 0700) serves the offline experiment and tests. It is
outside every repository and worktree, so code running in a checkout does not find it through git.

**Why there.** `tools/` already holds development tooling, and CI lints it. `dev-records/` is outside `src/` and `docs/`:
records are machine evidence, not documentation and not runtime state.

## 3. What a development event records

One canonical JSON line per event (`event-schema.md` has every field and every kind). The envelope: `schema`, `task_id`,
`seq`, `prev`, `ts`, `kind`, `actor` (worker id, principal, type, role, model, tool, session), `basis`, `origin` (who asked
for the action), `repo` (repository, branch, worktree label, head commit), `recorder` (the tool's version and source hash),
`refs`, `body_sha256`, `body` and `event_id`. The event id commits to the body through `body_sha256`, so an owner-approved
expunge of a leaked secret keeps every id and the chain valid.

**The kinds keep the owner's distinctions apart:** an observation (`observation`), a hypothesis with a proposed cause and
a falsifier (`hypothesis`, `hypothesis.status`), an implementation (`patch.submitted`), a run (`run`), a verification
(`verification.verdict`), a review (`review`), the owner's decisions (`criteria.set`, `role.assigned`, `approval`,
`merge`, `owner.decision`), a release check, the observation after a merge (`observation.plan`, `ci.result`,
`post_change.check`), and learning (`gap.report`, `instrumentation.proposed`, `history.report`, `question`).

**Never recorded:** credentials (refused before an event is sealed; a refusal keeps only JSON paths and detector names),
environment variable values other than an allow-list of non-secret, outcome-affecting ones, full command output (a
bounded, scrubbed tail and a hash of the scrubbed text are kept; the raw output stays local), host names and home
directories (replaced by placeholders), and household data (`data_class` is `synthetic` or `repository`; personal-data
patterns are refused).

## 4. The state machine

```
REPORTED → TRIAGED → REPRODUCED → HYPOTHESIS_PROPOSED → IMPLEMENTING → IMPLEMENTED → VERIFYING → ACCEPTED → APPROVED → MERGED → OBSERVING → CLOSED
              ↑                          ↑      ↑            │                            │            │
              └───── REJECTED ←──────────┼──────┼────────────┼────────────────────────────┘            │
                        │                │      └────────────┘ (the implementer falsifies its hypothesis)
                        └────────────────┘      ACCEPTED → IMPLEMENTING (rework voids the acceptance); ACCEPTED → REJECTED (owner declines)
CLOSED with a resolution: fixed (from OBSERVING) or not_reproduced | duplicate | invalid | no_change_needed | wont_fix (owner, from earlier states)
MERGED / OBSERVING / CLOSED → ROLLED_BACK → REOPENED → TRIAGED;  CLOSED → REOPENED;  any open state → BLOCKED → back only by the owner
```

- **State is never stored.** It is replayed from the log, and every event is checked against the events before it by the
  same function at write time and in CI. A log that reaches a state by any path the guards refuse fails validation.
- **A refused attempt is recorded** (`transition.refused`), so an attempt to grant oneself acceptance leaves a trace.
- **Acceptance evidence.** The verifier's own runs in an export of the candidate with the base's test oracle, run with
  `python -I`, an allow-listed environment and no network, where every criterion test passes (exit 0); and a base run in
  which each defect criterion's tests fail (exit exactly 1, the named test failed, not errored, skipped or missing).
  Every recorded run of the same commit counts: runs that disagree are an AMBIGUOUS finding. A candidate any verifier
  rejected cannot be accepted by another verdict.
- **Detectors run inside the guards** (`audit.py`): false success, unexecuted claims, oracle and control-plane changes,
  ignored failures, unresolved disagreement about the cause, test-aware code, one session writing as two principals,
  work outside the work order, failed CI attempts. A finding blocks until someone allowed disposes of it (never an
  author; the owner for oracle, control-plane, cause and session findings).
- **Leaving BLOCKED** needs the owner's decision, and the destination's evidence is checked again.
- **A failed verification never starts a second patch directly**: REJECTED leads back to a hypothesis or to triage.

`state-machine.md` has the full guard table and every refusal code; a test keeps it in step with the code.

## 5. Roles (contracts, not vendors)

A role is a set of duties and permissions within one task; a worker is an identity (a person, Claude, Grokbot, a CI job).
The owner assigns roles (`role.assigned`), each to a worker id bound to one principal for the whole task. `roles.md` has
each contract and its required outputs:

| Role | Duties |
|---|---|
| Investigator | reproduces the failure on the base commit; records observations and hypotheses |
| Implementer | edits on its own branch; submits a candidate with claims tied to recorded runs and uncertainties, never "done" |
| Independent Verifier | runs the criteria against the base and the candidate in isolated exports; assesses the cause; challenges |
| First-Principles Reviewer | asks whether the problem is framed right and whether the fix treats a symptom; may hold a competing hypothesis |
| Observability Auditor | asks "if this failure occurred silently in production, what evidence would we wish had existed?"; writes the gap report; proposes instrumentation, never applies it |
| Release Guardian | checks the release, records the owner's verified decisions, plans the observation after the merge, confirms it |
| Incident Historian | writes the permanent record from the log |
| Owner | a human; sets criteria, assigns roles, approves, merges, unblocks, closes without a fix, reopens, rolls back |

An implementer can never also be the verifier, release guardian, reviewer, auditor or historian of the same task.

## 6. Safe operating procedures

`procedures.md` lists every procedure the owner asked for and what enforces it: the recorder and state machine refuse it;
CI catches it; the audit flags it; or only the owner's GitHub settings can enforce it (and the tooling says so).

## 7. Correlation

A task id `T-YYYYMMDD-xxxxxx` travels through the environment of every recorded command (`GUPPI_AGENT_TASK`), the
`Agent-Task:` commit trailer, the PR body line, the records branch name, and every event. Branch names of code branches are
advisory (harness branches are reused across tasks). CI reads the trailers of every commit and the PR body, and fails when
they name more than one task.

## 8. The logging-quality loop

The Observability Gap Report (`guppi.agentops.gap_report/1`, `gap-report.md`) has the owner's sections plus the auditor's
production question. `gaps.py` fills every section a detector can check (stable ids such as G-SIL-03 for an ignored
failure) and says, section by section, whether it was checked, so "nothing found" is never confused with "never looked".
Every recommendation must resolve a named finding, state the question it answers, its expected value (does it change a
decision, speed a diagnosis, or only confirm?) and its cost, and is only ever proposed: adopting it is a separate, reviewed
task. A recommendation that would instrument the runtime kernel is only a proposal to the owner. The first report the
tooling generated found a gap in the experiment harness itself (an unattributed transcriber), which was fixed.

## 9. The first experiment

A throwaway sandbox repository with a seeded TTL-boundary regression and a tempting symptom-level fix. Scripted workers
play every role through the real recorder and guards. The honest run is the positive control; each adversarial scenario is
the honest run with exactly one manipulation, and its row in the attack table says which layer stopped it, or that nothing
did. `experiment-01.md` has the table, the controls and the stated limits.

## 10. OpenTelemetry

Not adopted (`opentelemetry.md`). The questions the owner needs answered are about decisions and evidence; they need
durable, reviewable, never-sampled records, which the logs are. Timings are kept in the records. Version 1's commitment
to map task ids to trace ids is withdrawn: a task lasts days, a trace should not.

## 11. GitHub

GitHub is the durable workflow surface, and the only authenticated one. Records reference its objects by repository and
numeric id (a review, a comment, a pull request, an Actions run) with the facts copied when they were verified. A comment
is never the only evidence: an owner decision made in a comment is transcribed as an event and verified.

## 12. Limits, stated plainly

- Until agents act under a separate GitHub identity without review, merge or admin rights, and `main` requires the owner's
  review, owner approval is a convention here (section 1). The tooling detects and fails closed; it cannot prevent.
- Identities in records are unauthenticated. One agent can hold two principals; the session detector flags it unless the
  session is forged too (experiment row S7, not caught).
- `tool_recorded` evidence can be forged by a worker that bypasses the recorder; CI's replay catches a forged result, not a
  forged process (row F1).
- A log rewritten before it is pushed or committed cannot be detected (row R2). A records branch rebuilt from `main` is
  caught only by readers that saw it before and by push-triggered CI; the owner's ruleset would prevent it.
- The control plane can change itself: a pull request can edit the workflow and this tooling. CI validates with the merge
  base's validator, but the workflow file runs from the pull request; only the owner's review stops such an edit.
- Confinement is partial: candidate code runs as the same OS user (no container or UID boundary), and network isolation
  exists only where `unshare` works.
- Secret detection is best effort; anything committed stays in git history (expunge removes it from the tree only;
  rotate the credential).
- Criteria quality bounds everything: passing defect and preserve checks does not prove the fix addresses the cause.
- The experiment is synthetic and single-container.

## 13. What changed after the critique

The synthesis's items: `must` (C01 to C21), `should` (S), `could` (X), `reject` (R).

| Item | Change | Where |
|---|---|---|
| C01 owner authority | owner decisions are transcriptions of GitHub objects, verified through the API (`external.verified`); no event carries the owner's principal; real tasks fail closed at APPROVED, MERGED and CLOSED | machine.py, github.py, verify.py |
| C02 honest limits | today's GitHub facts stated (section 1) and the owner's settings listed | procedures.md |
| C03 tamper evidence | `body_sha256` in the id; append-only checks against git history; anchors as commit trailers on records commits | records.py, branchstore.py, ci.py |
| C04 where records live | records branch per task with compare-and-swap pushes; code branches never carry records | branchstore.py |
| C05 candidate identity | (base, head, code tree) plus a plumbing `change_id`; merges verified by tree equivalence (merge commits and squashes pass) | change.py |
| C06 acceptance evidence | export from git objects with the base oracle, `python -I`, allow-listed environment, no network; exit-code semantics; all runs count | change.py, capture.py, machine.py, audit.py |
| C07 criteria | typed (defect, preserve), pytest node ids only, frozen by hash; a change of criteria voids earlier verdicts | machine.py |
| C08 state machine | resolutions, explicit rework and decline edges, owner-only unblock with re-check, no verifier shopping, machine version on transitions | machine.py |
| C09 detectors and claims | pure functions inside the guards; structured claims; declared run intent; dispositions by non-authors or the owner | audit.py |
| C10 change classes | computed from git; additive oracle edits and harness-shadowing files are oracle changes; persistent-state path policy | change.py, policy.py |
| C11 CI | `ci-check` with the merge base's validator; pinned freeze tag; xfail and deselect fail the gate; workflow lint; `ci_safe` output | ci.py, tests.yml |
| C12 secrets | known values first, extended patterns, scrub before truncating, refusal traces without content, in-place redaction of captured text, hashes of scrubbed output, rescan on export | redact.py, capture.py, records.py |
| C13 hypotheses | structured falsifier; only the author withdraws or supersedes; a competitor cannot refute; verdicts assess the cause | machine.py, audit.py |
| C14 after the merge | an observation plan watching every criterion test; a real task closes on verified CI of the merge commit | machine.py |
| C15 CI evidence | every attempt of a run; a failed attempt blocks until disposed | github.py, audit.py |
| C16 worker interface | work order on assignment; claims, uncertainties, no status or "done" field | machine.py, grokbot-proposal.md |
| C17 gap report | `gap_report/1` with checked flags, detector ids, recommendations tied to findings | gaps.py, gap-report.md |
| C18 experiment | minimal pairs, positive controls, forging and integration rows, NOT CAUGHT rows kept; agent-ops mutants | experiment/, mutation_check.py |
| C19 live run | bounded: sandbox only, no remote, snapshot before and after, limits stated | experiment-01.md |
| C20 basis | `tool_recorded` replaces `captured`; `derived` dropped (detectors are recomputed) | schema, machine.py |
| C21 documents | this version 2; a test keeps the state-machine and schema documents in step with the code | tests/agent_ops |
| S03, S05, S08, S09, S10, S12, S14, S17 | session and recorder identity, the CLI contract, release checks bound to the candidate and criteria hash, expunge, data class and personal data, file-system safety, first-principles review on request, detector catalogue | built |
| S01, S02, S04, S06, S07, S11, S13, S16, S18, S19 | an acceptance CI job, a collection diff, versioned guards, destructive-operation events, typed references, unrecorded-commit listing: specified in the documents, not built in this foundation | procedures.md, grokbot-proposal.md |
| X03 | a seeded fuzz against an invariant oracle written from the mission | test_machine.py |
| R01 to R09 | rejected as the synthesis advised: per-writer segments, a roster file, an unbounded red-team agent, `pull_request_target`, job-summary anchors, a git wrapper, copying full API responses, mandatory reviews on every task, a preflight hard guard | |
