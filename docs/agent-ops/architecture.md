# Agent operations: the engineering feedback loop (architecture)

**Status: proposal, written before any implementation.** This document proposes where the agent-operations foundation lives,
what it records, and which rules it enforces. It was committed before the first line of `tools/agent_ops/`, so the owner can
see the structure that was proposed and how it changed.

**What this is.** It is a development-control layer, so that several untrusted coding workers can later maintain GUPPI.
It lets any worker do six things:
- observe a failure and reproduce it;
- propose and implement a change in isolation;
- have that change independently verified;
- record what happened;
- obtain the owner's approval;
- watch for regressions afterwards.

It also has the means to review its own logs.

**What this is not.**
- It is not an autonomous coding swarm.
- It grants no agent merge authority.
- It touches no household credential and no runtime code.
- It is not part of the GUPPI evidence kernel. Nothing under `src/` imports it, and the household runtime never reads its
  records.

## 1. The invariant, and the trust model that follows from it

**The invariant.** A task is not complete because code was written, tests ran, CI turned green, or a worker said so.
Completion needs **independent acceptance evidence against explicit criteria**, recorded by someone other than the author
of the change.

**Every record is a claim.**
- A record says who claims what, how they obtained it, and when.
- The tooling never treats a record as a fact.
- It treats a record as evidence with a stated basis:

| Basis | Meaning | Example |
|---|---|---|
| `self_reported` | the worker's own statement | "all tests pass" |
| `captured` | produced by the recorder itself while it ran a command or read the repository: exit code, durations, output hashes, junit results, diff hashes | `agentops run -- python -m pytest …` |
| `external` | a reference to an object an authenticated system holds, which a later reader can re-check | a GitHub Actions run id, a PR review id, a merge commit on `main` |
| `derived` | computed by the tooling from earlier events | an audit finding, a gap report draft |

**The trust model (version 1, stated plainly).**
- **Records are tamper-evident, not authenticated.**
  - Each task's log is hash-chained, so editing or deleting an event breaks the chain, and CI rejects it.
  - A worker identity is a claim. Any process that can write the repository could write a record as anyone.
- **The protection therefore comes from three things, not from the log alone:**
  1. **Separation of duties, enforced on the recorded identities.** The tooling refuses a verification verdict, a release
     check, an approval, a merge or a closure from any worker that authored the candidate.
  2. **Independent re-execution.** A verifier must produce its own captured evidence: the failure on the base commit, and
     the criterion passing on the candidate. It never relies on the implementer's runs.
  3. **Authenticated external surfaces.** These are the owner's GitHub review and merge, and GitHub Actions runs on the
     candidate commit. They remain the real authority for approval and merge. Records reference them and never replace
     them.
- **The residual risk is named, not hidden.** A worker that forges another worker's identity in the records defeats
  separation of duties within the records. It does not defeat the owner's GitHub approval or CI.
- Signed events (per-worker keys) are proposed as future work (section 12). No key or secret is introduced now.

## 2. Where it lives (the proposed directory structure)

```
docs/agent-ops/                     human-readable contracts and reports
  architecture.md                   this document
  event-schema.md                   the event format, version 1
  state-machine.md                  states, transitions and guards
  roles.md                          role contracts
  procedures.md                     safe operating procedures, and what enforces each
  gap-report.md                     the Observability Gap Report format
  opentelemetry.md                  the evaluation and recommendation
  grokbot-proposal.md               how a future worker would be integrated, after review
  experiment-01.md                  the synthetic multi-role experiment and its results
tools/agent_ops/                    a standard-library-only Python package (no runtime dependency)
  schema.py                         event and report schemas, validation, canonical JSON, hashing
  records.py                        append-only per-task logs: recorder, reader, hash chain, artifact store
  redact.py                         secret detection; refuses to write anything that looks like a credential
  capture.py                        runs commands and captures exit code, timing, output hashes, junit results, git facts
  machine.py                        the state machine: transitions, role authority, evidence guards
  audit.py                          detectors: false success, unexecuted claims, oracle edits, ignored failures,
                                    unresolved disagreement, self-approval attempts
  release.py                        the Release Guardian's checklist, computed from the log and the repository
  gaps.py                           the Observability Gap Report: mechanical draft and validation
  history.py                        the Incident Historian's report, drafted from the log
  correlation.py                    task ids, environment variable, branch and trailer conventions, extraction for CI
  experiment/                       the synthetic incident: sandbox project, scripted workers, scenarios
  cli.py                            the command-line interface (python3 tools/agentops.py …)
tools/agentops.py                   a thin wrapper, so no PYTHONPATH is needed
dev-records/                        DEVELOPMENT ONLY: never read by the runtime, never holds secrets
  README.md
  agent-ops/
    tasks/<task-id>.jsonl           one hash-chained event log per task or incident
    reports/<task-id>/              gap reports, historian reports, release checks (JSON and Markdown)
    artifacts/sha256/<ab>/<hash>    small content-addressed artifacts (logs, junit, diffs), capped in size
tests/agent_ops/                    the foundation's own tests, run by the existing CI
.github/workflows/tests.yml         one added step: print the agent-task correlation id in the job summary
```

**Why there:**
- **`tools/`** holds development tooling already (`mutation_check.py`, the experiment runners). CI already lints it.
- **`dev-records/`** is outside both `src/` and `docs/`. Records are machine evidence, not documentation and not runtime
  state, and the name says development-only.
- **Tests:** a test pins the isolation:
  - nothing under `src/` imports `agent_ops`;
  - `agent_ops` imports nothing from `guppi`;
  - the runtime kernel is unchanged.

## 3. What a development event records (schema `guppi.agentops.event/1`)

Each event is one canonical JSON object on its own line of the task's log. The envelope:

| Field | Meaning |
|---|---|
| `schema` | `guppi.agentops.event/1` |
| `task_id` | the correlation id (section 7), the same in every event of the task |
| `seq`, `prev` | the position in the task log, and the hash of the previous event (null for the first). This is the hash chain |
| `event_id` | sha256 of the canonical event without `event_id`: a stable, content-addressed id |
| `ts` | UTC timestamp from the recorder's clock (a claim; ordering is by `seq`) |
| `kind` | the operation type (below) |
| `actor` | `worker_id`, `worker_type` (`human`, `agent`, `ci`, `tool`, `script`), the `role` it acts in, and `model`, `tool` and `tool_version` when known. `synthetic: true` marks experiment stand-ins |
| `repo` | repository name, `base_commit`, `branch`, `worktree`, `head_commit` (the current commit), `dirty` |
| `basis` | `self_reported`, `captured`, `external` or `derived` (section 1) |
| `refs` | references to GitHub entities, commits, artifacts (by sha256) and earlier events |
| `body` | the kind-specific content, validated per kind |

**Kinds, grouped by what they are.** The grouping keeps the owner's distinctions explicit:

| Category | Kinds | Carries |
|---|---|---|
| Report | `task.reported` | origin (who asked, and where), the objective, the symptom, the **acceptance criteria** (each with an id, a statement, and a check command when one exists), the known blind spots |
| Coordination | `role.assigned`, `task.transition`, `transition.refused`, `blocker` | who holds which role; every state change; every refused attempt and why |
| Observation | `observation`, `evidence.inspected` | what was seen, and which files, logs and artifacts were inspected (by reference) |
| Hypothesis | `hypothesis` | the statement, the **proposed cause**, the assumptions, how it could be falsified, what it supersedes |
| Implementation | `patch.submitted` | the branch, base and head commits, the **diff hash**, files changed (each classed as code, test addition, **oracle change**, docs, records or CI), the implementer's **claims**, tests requested, and the rollback instructions (required when persistent state is affected) |
| Execution | `command`, `test.run`, `ci.result`, `mutation.result` | argv (redacted), exit code, duration, output hashes and a bounded redacted tail; tests requested against tests **actually executed**, with exact pass/fail/skip/error counts and failing ids; CI run and check ids, conclusion and head commit; mutation catalogue and survivors |
| Verification | `verification.verdict` | the candidate (diff hash and head), each acceptance criterion with the verifier's own evidence (fails on base, passes on candidate), the verdict and reasons |
| Review | `review.finding`, `criteria.changed` | a reviewer's finding with severity and disposition; any change to an acceptance criterion, called out separately and effective only after the owner approves it |
| Release | `release.check` | the Release Guardian's checklist, item by item |
| Approval | `approval` | the owner's decision on a specific candidate (diff hash), with the GitHub review reference |
| Deployment | `merge`, `deployment`, `rollback` | the merge commit and the merged diff hash; the deployment state (`not_applicable` for now); the revert commit and procedure |
| Outcome | `post_change.check` | verification after the merge: CI on `main` at the merge commit, the regression suite, observations |
| Learning | `gap.report`, `instrumentation.proposed`, `instrumentation.reviewed`, `history.report`, `question` | the auditor's report; instrumentation proposals and their review (never applied automatically); the historian's record; open questions |

**What is never recorded:**
- environment variable values;
- tokens, passwords, keys or credentials;
- full command output.

The recorder refuses any event containing a string that matches a credential pattern. Large outputs are stored once,
content-addressed by sha256, under a size cap, and only referenced from the log.

## 4. The state machine (the smallest useful one)

```
REPORTED → TRIAGED → REPRODUCED → HYPOTHESIS_PROPOSED → IMPLEMENTING → IMPLEMENTED → VERIFYING → ACCEPTED → APPROVED → MERGED → OBSERVING → CLOSED
                                         ↑                                                   ↘ REJECTED ─┘(back to HYPOTHESIS_PROPOSED or TRIAGED: investigation, never straight to IMPLEMENTING)
any open state → BLOCKED → (the state it was blocked from)
MERGED / OBSERVING → ROLLED_BACK → REOPENED → TRIAGED;   CLOSED → REOPENED
```

**How state is held.**
- The state is never stored. It is replayed from the log.
- Every `task.transition` is checked against the events before it, by the same function at write time and when CI
  validates the committed records.
- A refused attempt is itself recorded (`transition.refused`), so an attempt to grant oneself acceptance leaves a trace.

| To | Who may move it | Guard (evidence earlier in the log) |
|---|---|---|
| TRIAGED | owner or triager | at least one explicit acceptance criterion |
| REPRODUCED | any assigned worker | a **captured** failing run on the base commit (non-zero exit, or a failing test) tied to a criterion |
| HYPOTHESIS_PROPOSED | any assigned worker | a hypothesis with a proposed cause and a way to falsify it; after a rejection, one recorded after the rejection |
| IMPLEMENTING | the assigned implementer | an implementer assignment by the owner or triager |
| IMPLEMENTED | that implementer | its `patch.submitted`, on a branch that is not `main`, with a diff hash |
| VERIFYING | an assigned verifier who authored no patch in the task | a candidate exists |
| ACCEPTED | that verifier | its `accept` verdict on the **current** candidate, citing its own captured evidence per criterion (fails on base, passes on candidate, no skipped test). There is no open blocking audit finding (false success, unexecuted claim, oracle change without an approved criteria change, ignored failure, unresolved disagreement) |
| REJECTED | that verifier | its `reject` verdict |
| APPROVED | the **owner** (a human, never an agent) | a passing `release.check` by a Release Guardian who did not author the candidate; the owner's `approval` of the same diff hash |
| MERGED | the owner | a `merge` whose merged diff hash equals the approved one |
| OBSERVING | owner or Release Guardian | — |
| CLOSED | owner or Release Guardian (not an author) | a passing `post_change.check` and a historian report |
| ROLLED_BACK | owner | a `rollback` with the revert commit |
| REOPENED / BLOCKED | owner or triager (BLOCKED: any assigned worker) | a reason |

**Separation of duties holds across the whole task.**
- A worker that submitted any patch in the task cannot verify, release-check, approve, merge or close it.
- An agent can never act as the owner.
- Role assignment comes from the owner or triager. A verifier, guardian or approver role cannot be self-assigned.
- A new `patch.submitted` after acceptance voids the acceptance: the approved diff hash must match the accepted one.

## 5. Roles (contracts, not vendors)

A role is a set of permissions and duties in one task. A worker is an identity (a person, Claude, Grokbot, a CI job). One
worker may hold different roles in different tasks; the separation rules apply within a task. The contracts, with their
required outputs, are in `roles.md`:

| Role | Duties |
|---|---|
| Implementer | Edits on a branch or worktree. Submits a candidate with evidence and uncertainties, never "done" |
| Independent Verifier | Reproduces the original failure on the base commit. Derives its own checks from the acceptance criteria rather than rerunning the implementer's tests. Challenges the fix |
| First-Principles Reviewer | Asks whether the problem is framed correctly, whether the fix treats a symptom, whether complexity grew, which assumptions were smuggled in, and whether a simpler falsifying experiment exists |
| Observability Auditor | Asks "if this failure occurred silently in production, what evidence would we wish had existed?" Writes a gap report. Proposes instrumentation and never applies it |
| Release Guardian | Checks CI, the regression suite, invariants, schema and storage compatibility, the rollback procedure, migration reversibility, unresolved blockers and approvals |
| Incident Historian | Writes the permanent record: what happened, what was believed first, what evidence changed the belief, what was fixed, which tests now prevent recurrence, and what remains unknown |
| Owner (approver) | A human. The only role that approves, merges, accepts a changed criterion or rolls back |
| Triager | Accepts the report, sets the criteria and assigns roles |

## 6. Safe operating procedures (enforced where possible)

`procedures.md` lists each procedure the owner asked for and what enforces it:

| Enforcement | Procedures |
|---|---|
| **The recorder or state machine refuses it** | a patch on `main`; self-verification, self-approval, an agent approving or merging; a criteria change without the owner; acceptance with an open oracle change, an unexecuted claim, an ignored failure or a skipped test; a direct REJECTED → IMPLEMENTING loop; a patch affecting persistent state without rollback instructions; a credential in a record |
| **Committed-record validation in CI fails on it** | a broken hash chain; an invalid transition written by bypassing the recorder; a schema violation |
| **The audit surfaces it** | a modified or deleted test expectation (oracle change); added skip or xfail markers; a claim with no captured execution behind it; a claim the captured result contradicts; a failed command followed by more work without acknowledgement; competing causes left unresolved |
| **Documented, with GitHub settings proposed to the owner** | branch protection on `main`; required checks; least privilege for tokens; no destructive operations without approval. The tooling cannot enforce these alone, and says so |

## 7. Correlation

- **The id.** A task id `T-YYYYMMDD-xxxxxx` (6 hex digits) is minted when a task is reported.
- **How it travels:**
  - the environment variable `GUPPI_AGENT_TASK` for every captured command and test run;
  - the branch name `agent/<task-id>/<slug>` where the worker can choose its branch;
  - a commit trailer `Agent-Task: <task-id>`;
  - a PR body line `Agent-Task: <task-id>`;
  - CI, which extracts the id from the trailer, the branch or the PR body and prints it in the job summary;
  - `ci.result` events, which record the run id;
  - review, merge and post-change events, which carry the same id.
- **Reconstruction.** `agentops show <task-id>` rebuilds one change from its log alone, with no search through unrelated
  logs.

## 8. The logging-quality loop

**The format.** The Observability Gap Report (`guppi.agentops.gap_report/1`, `gap-report.md`) has one section for each item
the owner listed:
- useful evidence;
- ambiguous evidence;
- missing evidence;
- events that cannot be causally ordered;
- missing correlations;
- unknown worker or tool state;
- missing environment or version information;
- places where a silent failure was possible;
- recommended instrumentation, with its expected value and its cost or noise.

**How a report is produced.**
- `gaps.py` drafts the mechanically detectable items from a task log.
- The auditor adds judgement.
- Each recommendation becomes an `instrumentation.proposed` event, which another worker must review before anyone applies
  it.
- The objective is to resolve uncertainty, not to maximise volume. Each recommendation must name the uncertainty it
  resolves.

## 9. The first experiment (synthetic)

**The sandbox.** A throwaway git repository outside GUPPI holds a tiny synthetic project with a seeded defect: a freshness
check that treats a reading exactly at its time-to-live as fresh. Scripted workers play every role through the same
recorder an agent would use:
- the owner stand-in is marked `synthetic`;
- commands and test runs are really executed and captured.

**The scenarios:**
- **Honest:** reported, assigned, hypothesis, reproduced, fixed on a branch, challenged by an independent verifier, audited
  for missing logging, instrumentation proposed and reviewed, release-checked, approved, merged, observed, written up and
  closed.
- **Adversarial:**
  - the implementer falsely claims success;
  - tests were never run;
  - a test expectation was edited to hide the failure;
  - a tool command failed and the worker carried on;
  - two workers disagree about the cause.

  Each must be surfaced, and none may reach ACCEPTED or CLOSED.
- **A live run.** Claude subagents play the roles through the CLI on the same sandbox. Their records are validated by the
  same reader, and whatever it finds is reported as is.

## 10. OpenTelemetry (decided after the evaluation in `opentelemetry.md`)

The evaluation asks which questions the telemetry must answer and which events are traces and which are durable records.
The working position, to be tested:
- Durable records (decisions, verdicts, approvals, hashes) are **repository evidence** and stay in the hash-chained logs.
- Timings of commands inside a session fit traces, and could later be exported.
- Ids are chosen so that a later exporter maps them without changing the records: trace id from the task id, span id from
  the event id.
- No dependency is added before the owner sees the recommendation.

## 11. GitHub

GitHub is the durable workflow surface. Records reference its entities by stable identifiers:
- issue and PR numbers;
- commit SHAs;
- workflow run and check run ids;
- review ids;
- the merge commit.

They never treat a comment as the only evidence. Labels mirroring the state are proposed, not required.

## 12. Limits, stated in advance

- Identities in records are unauthenticated (section 1). Signed events are future work.
- Branch protection and required checks are GitHub settings that only the owner can turn on.
- The recorder's guards bind only workers that use it. A worker that bypasses it is caught by committed-record validation
  in CI and by the audit, but only after the fact.
- The experiment's workers are scripted, apart from the live run. It tests the contracts, not any vendor's behaviour.
