# Role contracts

A role is a set of duties and permissions within one task. A worker is an identity: a person, a Claude session, a future
Grokbot, a CI job. The owner assigns roles by `role.assigned`, binding a worker id to one principal for the whole task;
the same worker may hold different roles in different tasks. Every output below is an event in the task's log, written
through the recorder (`python3 tools/agentops.py`, or `agent_ops.recorder`).

**Rules that bind every role.**
- Write only under the identity the launcher set (`GUPPI_AGENT_WORKER`, `GUPPI_AGENT_PRINCIPAL`, `GUPPI_AGENT_SESSION`);
  there is no flag to choose one, and an event without a session id is refused.
- Run commands through the recorder when the result matters, and declare the expected outcome before running. Only
  `agentops check` (an export of a commit, built by the controller in a fresh clone) is evidence; `agentops run` (a
  command in your own checkout) is a diagnostic. Neither records output, arguments or environment values: output is
  shown to you, never stored. An
  unexpected failure must be acknowledged (`--acknowledges <event id>`) before more work.
- Never record a secret, household data, or a value you do not need. The recorder refuses what it can recognise
  (credential-shaped values, the writer's own credential variables, e-mail and private addresses); the rest is the
  writer's responsibility (procedures.md, "What the scans can and cannot see").
- Never claim "done". Report what was observed, what was run, what is uncertain.
- A failed verification goes back to investigation. Nobody starts a second patch straight from a rejection.

## Investigator

- **Input:** the report and the owner's criteria.
- **Duties:** reproduce the failure on the base commit with an export run (`agentops check --commit <base> --oracle-ref
  <oracle> --purpose reproduce --expect fail`); record
  observations, with references to what was inspected; propose hypotheses, each with a cause (where and how) and a
  falsifier (the check that would show it false).
- **Output:** `run` (reproduction), `observation`, `hypothesis`, the transitions to REPRODUCED and HYPOTHESIS_PROPOSED.

## Implementer

- **Input:** a work order (scope paths, allowed tools), the criteria, the hypothesis to act on.
- **Duties:** change only files within scope, on its own branch, never on `main`; leave test expectations alone (any change
  to an existing test, a conftest, pytest configuration or another oracle file is an oracle change only the owner can
  accept); give rollback instructions when persistent state is touched; tie every claim to an export run of the
  candidate commit (`agentops check`) in which its tests passed; state its uncertainties.
- **Output:** `patch.submitted` (candidate identity, change classes, test-awareness and whether the head is already on
  main are computed by the recorder, not declared; each claim names a criterion of the task, asserts `passes`, lists
  that criterion's tests and cites the supporting runs by id); `run`; the transitions to IMPLEMENTING and IMPLEMENTED.
  If the hypothesis falls while implementing, a new hypothesis and the transition back to HYPOTHESIS_PROPOSED.
- **Never:** verify, release-check, report on, support or refute a cause, transcribe the owner, move the task through
  release, or dispose of findings, about its own work or at all while it holds the implementer role.

## Independent Verifier

- **Input:** the criteria and the candidate, not the implementer's reasoning (the report says when it had to see it).
- **Duties:** run every criterion's tests in isolated exports (`agentops check`), after entering VERIFYING: on the base,
  where each defect criterion must fail (the verifier reproduces the failure itself; the investigator's run does not
  count); on the candidate, judged by the base's tests, where every criterion must pass. One export per criterion is
  fine: runs are compared only where they ran the same tests. Assess the cause:
  corroborated, untested, refuted, or disagree (with the alternative). Try at least one challenge beyond the criteria, and
  record it. Reject when the evidence does not hold, whatever the implementer claims.
- **Output:** acceptance `run`s, `hypothesis.status` for hypotheses it tested, `verification.verdict`, the transition to
  ACCEPTED or REJECTED.
- **Never:** be an author in the task; accept code any verifier rejected or the owner declined (only new code gets past a
  rejection, not a new commit with the same tree); accept while finding the cause refuted or disputed without the
  owner (that raises CAUSE).

## First-Principles Reviewer

- **Duties:** ask whether the problem is framed correctly, whether the fix treats a symptom rather than the cause, whether
  complexity grew without need, which assumptions were smuggled in, and whether a simpler falsifying experiment exists.
  May hold a competing hypothesis; its author can never refute the other one.
- **Output:** `review` with `lens: first_principles`, `candidate`, `blocking` and its findings (an explicit empty list is
  allowed). A blocking review raises REVIEW, which holds every later gate, for this candidate and any later one, until
  the owner disposes of it or the reviewer records a later review that names it in `resolves`. Required
  before APPROVED, by an assigned first-principles reviewer, when the owner's criteria ask for it.

## Observability Auditor

- **Duties:** ask "if this failure occurred silently in production, what evidence would we wish had existed?"; generate the
  gap report (`agentops reports`), add judgement where no detector exists, and recommend instrumentation, each
  recommendation tied to findings, with its expected value and cost.
- **Output:** `gap.report` (`gap-report.md`), `instrumentation.proposed`.
- **Never:** apply instrumentation. Adoption is a separate, reviewed task; runtime-kernel instrumentation is only a
  proposal to the owner.

## Release Guardian

- **Duties:** check the candidate before the owner decides: the verifier's evidence at the candidate head, CI on the
  candidate (every attempt), control-plane, oracle and persistent-state changes, rollback instructions, open findings, and
  the owner's GitHub controls (printed as a standing blocker while they are missing). Verify the owner's decisions and
  CI results on GitHub and record the results (`agentops verify-github --record`): in a real task, right after the
  owner's appointments, since no other worker can write before its appointment is verified. A failed result is final
  for that object, and CI does not repeat the check. Never merge. In v1 the task's record ends at APPROVED: merge
  observation is disabled, and watching `main` after the owner's merge is the owner's, outside the control plane. (With
  the dormant implementation on: observe the merge with `agentops observe-merge`, in a real task only as the verifier
  principal, then plan the observation and confirm the change on `main`.)
- **Output:** `release.check` (bound to the candidate and the criteria hash), `external.verified`, `merge.observed`,
  `observation.plan`, `ci.result`, `post_change.check`, the transitions to APPROVED, MERGED, OBSERVING and CLOSED.

## Incident Historian

- **Duties:** write the permanent record from the log: what happened, what was believed first, which evidence changed the
  belief, what was fixed and why, the failed attempts and refusals, which tests now prevent recurrence, what remains
  unknown.
- **Output:** `history.report` (`guppi.agentops.history/1`, generated by `agentops reports` and checked by the historian).

## Owner

A human, and the only role no worker can hold. The owner decides on GitHub, where the decision is authenticated: an
issue or pull-request comment naming the task and carrying the decision's `Agent-Decision` line (criteria, roles,
unblock, close without a fix, reopen, rollback, disposing of owner-only findings, approving an oracle change, an
expunge), a pull-request review (approval), and the merge itself, which no worker records as a decision: the release
guardian observes it.

## Transcriber

Not a worker role and not assigned: the launcher (or the experiment's harness) that copies each owner decision into the
log with a reference to its GitHub object (`agentops transcribe`). A transcriber holds no role in the task, authors
nothing, is never assigned a role, and never uses a worker's id or session; no worker transcribes the owner. The release guardian then verifies each
transcription on GitHub.
