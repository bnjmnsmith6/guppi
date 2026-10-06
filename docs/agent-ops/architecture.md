# Agent operations: the engineering feedback loop (architecture)

**v1 is complete:** merged from pull request #6 at head `8aadf4d` (merge commit `d0937bf`) and closed by the owner on
2026-10-06. v1 ends at APPROVED: merge observation stays disabled, and its dormant implementation, findings and
proposed fixes (section 17) are kept for future work, neither fixed nor re-enabled. S7 and R2 remain residual trust
limits (section 12). No further hardening round is planned; [`handoff.md`](handoff.md) has the owner's decision.

**Status: version 2, revised after an adversarial design critique and, once built, an adversarial implementation
review; it describes the code in this pull request.** Version 1 was the proposal, committed before any implementation
(f672684). Five independent critics reviewed it (first principles, an untrusted agent as adversary, forensic
reconstruction, security, practical integration) and a synthesis ranked their roughly 85 findings; section 13 maps every
accepted and rejected change to what was built. The implementation was then reviewed through four lenses (security,
the state machine as an adversary, record integrity, and whether the documents claim more than the code does), each
finding reproduced by an independent skeptic: 52 findings (12 blockers, 22 major, 18 minor), all confirmed. Section 14
maps each to its fix and its test. A re-review of those fixes, through three lenses, confirmed 34 more (16 major, 18
minor, after the skeptics' regrading); section 15 maps them. A check of the re-review's fixes, through the same three
lenses, confirmed 25 more (1 blocker, 11 major, 13 minor), four of them in the fixes themselves; section 16 maps them
and the verification rounds that followed. After those rounds the owner directed one final structural simplification
(**rules v2**, section 17): agents no longer record merges (a merge is observed), only controller-made exports are
evidence (a worker's checkout is diagnostic), and records keep no command output. Its verification confirmed majors in
merge observation and in what records kept, so under the owner's hard stop **v1 disables merge observation (the control
plane ends at APPROVED) and records no command-line argument or environment value** (section 17, last part).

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
- It grants no agent merge authority, and has no merge action at all. Approval and merge are the owner's actions on
  GitHub; the tooling checks the approval. In v1 it records nothing about the merge: merge observation is disabled and
  the control plane ends at APPROVED (section 17).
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
| `external` | a fact held by an authenticated system and copied with the time it was checked: a GitHub review, an issue comment, an Actions run, or what the verifier observed of a merge | yes, once verified through the API (a merge observation is itself the verifier's reading of the API). GitHub's own records may later expire or be deleted |

**The protections, from strongest to weakest.**
1. **The owner's actions on GitHub**, verified through the API: a review by the owner's login on exactly the approved
   candidate, a merge by the owner (observed, never transcribed), a comment carrying the exact decision it records, and branch rules on `main` that
   make that review mandatory. This holds only if agents act under a GitHub identity that is not the owner's (below).
   The release guardian runs the check (`agentops verify-github`, read-only) and records each result; in a real task
   only the verifier principal named in `policy.py` may, under the worker id of its first appointment, so a later
   decision cannot hand that authority to another worker (a worker that takes the verifier's own identity is row S7).
   In a real task an owner decision has effect only once verified: a worker writes only on a verified appointment, and
   a decision not yet checked, or whose check failed, grants nothing. One owner action on GitHub records one decision:
   an event citing a GitHub object that an earlier decision already cites is refused (`github_object_reused`), so a
   copy can neither replay a decision nor shadow it at a gate. A citation whose check failed does not use the object
   up, so the owner's real action can still be transcribed after a typo or a forgery. The merge is not a decision any
   agent records. In v1 nothing about it is recorded (merge observation is disabled, section 17). With the dormant
   implementation on, the verifier observes it (`merge.observed`, strictly typed at append), an observation uses nothing
   up, and MERGED needs any observation since the acceptance that stands (merged by the owner into main, the merged
   tree exactly the approved change, the head the owner's verified approval names), so a wrong, early or forged one
   is a typed refusal and never blocks the correct one. The gates read only what verified: the latest owner approval
   of the candidate whose check did not fail, and the merge in effect (the latest observation that stands), so neither
   a later event nor a failed one can displace them. A failed result is final for that event; a cited object
   that does not exist fails the check (when the repository itself can be read), while a transport error decides
   nothing; main's controls follow their latest conclusive check. CI runs offline without a token and does not repeat it; a CI job with a read-only token is an owner's option
   (procedures.md).
2. **Re-derivation by CI.** On every pull request and push, CI replays every committed log through the state machine
   with the validator from main's history, checks that committed logs only grow (commit by commit, merges and a pull
   request's own commits included), and rescans `dev-records/`. For a real task whose log the change adds or extends,
   it re-derives the log's claims from git: it re-runs the acceptance criteria against the base and the candidate
   (`verify.replay_acceptance`), recomputes the candidate's identity, classes, files and test-awareness hits, and
   recomputes each merge's tree check. A worker that writes a real task's log by hand passes the state machine, but not
   these checks. A synthetic task's commits live in a throwaway sandbox that CI does not have, so for the experiment's
   logs the same functions run only inside the experiment (the attack table says which rows rely on them).
3. **Controller-made exports.** Every run that counts as evidence (reproduction, claim support, acceptance,
   `no_change_needed`, regression, the synthetic post-change check) is an export: the commits are fetched by id into a
   fresh controller clone (git's default configuration, no worker hooks, attributes, filters, index, sparse state or
   caches; git recomputes every object id on the way), the tree is materialized from its objects with the base's test
   oracle, and the tests run isolated from the worker's environment (section 4). A run in a worker's own checkout is a
   diagnostic. Exports are `tool_recorded`: strong against a careless or deceptive implementer, weak against a worker
   that forges JSON.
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
  change.py                         the controller clone; candidate identity, change classes, the oracle-restoring export, merge tree check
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
1. fetches the branch into a private cache, refusing it if its log no longer extends the log this recorder saw before,
   or if any commit on it is a merge (the recorder never writes one) or does not only append; a branch that no longer
   exists is read from the copy committed on main, and a branch recreated after its records pull request was merged
   (by merge commit, squash or rebase) is followed as long as main carries the log the recorder saw;
2. validates the log and decides against its tip (the same `records.decide` every store uses);
3. commits one more line, with the trailers `Agent-Task` and `Agent-Log-Head: <seq>:<event_id>`;
4. pushes without force. A lost race re-fetches and decides again; a push whose acknowledgement was lost is found by
   its per-attempt nonce and not written twice. Reads take the same lock and move the recorder's view by
   compare-and-swap.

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
`owner.decision`), what was observed of the owner's merge (`merge.observed`), a release check, the observation after a
merge (`observation.plan`, `ci.result`, `post_change.check`), and learning (`gap.report`, `instrumentation.proposed`, `history.report`, `question`).

**Kept out of the records, as far as the scans recognise it** (best effort; section 12): credentials (refused before an
event is sealed; a refusal keeps only detector names and JSON paths made of plain field names, and is itself rescanned);
environment variable values other than an allow-list of outcome-affecting ones (and of those, only short, plain values;
others as a sha256); all command output (only a hash of the scrubbed text, its size and line count are kept; the
output is shown to the worker and never stored); a test id or argv element that looks credential-bearing (replaced
whole); host names and home directories in recorded command lines (replaced by placeholders); and the personal data the patterns recognise (e-mail
addresses, private and link-local addresses, MAC addresses). `data_class` is `synthetic` or `repository`: household
data has no class, and keeping it out is the writer's responsibility.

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
- **Acceptance evidence.** The verifier's own runs, since the task entered VERIFYING, in exports with the base's test
  oracle, run with `python -I`, an allow-listed environment and no network: on the candidate every criterion test passes
  (exit 0); on the base each defect criterion's tests fail (exit exactly 1, the named test failed, not errored, skipped
  or missing). Every recorded run of the same commit that ran a criterion's tests counts: runs that disagree are an
  AMBIGUOUS finding. Code a verifier rejected, or the owner declined, cannot be accepted by another verdict, nor by a new
  commit with the same tree.
- **Evidence belongs to its cycle.** Every guard reads only evidence recorded since the state it depends on was last
  entered, so a rework, a rejection or a rollback never carries an old verdict, approval, merge or check forward.
- **Detectors run inside every gate** (`audit.py`): false success (a run of the candidate in which a claimed test
  failed: an export, or a run the claim cites), unexecuted claims (no cited export of the head in which the claimed
  tests passed), oracle and control-plane changes,
  ignored failures (the transition being attempted counts as further work), unresolved disagreement about the cause,
  a cause in doubt (an acceptance that disputes it, or the candidate's own hypothesis withdrawn or refuted), blocking
  reviews (they outlive resubmissions), test-aware code, one session writing as two principals (transcribers
  included), work outside the work order, failed CI attempts, and a failed export of the merge commit after the merge. A finding
  blocks until a valid disposal names it: by a non-author that holds no implementer role, recorded after the evidence
  it disposes of, or the owner's verified decision; the owner alone for oracle, control-plane, cause, review and session
  findings.
- **Leaving BLOCKED** needs the owner's decision, and the destination's evidence is checked again.
- **A failed verification never starts a second patch directly**: REJECTED leads back to a hypothesis or to triage.

`state-machine.md` has the full guard table and every refusal code; a test keeps it in step with the code.

## 5. Roles (contracts, not vendors)

A role is a set of duties and permissions within one task; a worker is an identity (a person, Claude, Grokbot, a CI job).
The owner assigns roles (`role.assigned`), each to a worker id bound to one principal for the whole task. `roles.md` has
each contract and its required outputs:

| Role | Duties |
|---|---|
| Investigator | reproduces the failure on the base commit (an export); records observations and hypotheses |
| Implementer | edits on its own branch; submits a candidate with claims tied to exports of its head and uncertainties, never "done" |
| Independent Verifier | runs the criteria against the base and the candidate in isolated exports; assesses the cause; challenges |
| First-Principles Reviewer | asks whether the problem is framed right and whether the fix treats a symptom; may hold a competing hypothesis |
| Observability Auditor | asks "if this failure occurred silently in production, what evidence would we wish had existed?"; writes the gap report; proposes instrumentation, never applies it |
| Release Guardian | checks the release, verifies the owner's decisions on GitHub and records the results, observes the owner's merge (never merges), plans the observation after the merge, confirms it |
| Incident Historian | writes the permanent record from the log |
| Transcriber | not a worker: copies the owner's decisions into the log (the launcher, a harness); holds no role and authors nothing |
| Owner | a human; sets criteria, assigns roles, approves, merges (on GitHub; the only merge there is), unblocks, closes without a fix, reopens, rolls back |

An implementer can never also be the verifier, release guardian, reviewer, auditor or historian of the same task.

## 6. Safe operating procedures

`procedures.md` lists every procedure the owner asked for and what enforces it: the recorder and state machine refuse it;
CI catches it; the audit flags it; or only the owner's GitHub settings can enforce it (and the tooling says so).

## 7. Correlation

A task id `T-YYYYMMDD-xxxxxx` travels through the environment of every recorded command (`GUPPI_AGENT_TASK`), the
`Agent-Task:` commit trailer, the PR body line, the records branch name, and every event. Branch names of code branches are
advisory (harness branches are reused across tasks). CI reads the trailers of every commit of the range (a pull
request's own commits included, not only GitHub's test merge) and the PR body, and fails when they name more than one
task.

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
is never the only evidence: an owner decision made in a comment is transcribed as an event and verified, and the
comment must carry that decision's line (`Agent-Decision: <kind> <sha256 of the decision>`), so one comment cannot
verify a different decision.

## 12. Limits, stated plainly

- Until agents act under a separate GitHub identity without review, merge or admin rights, and `main` requires the owner's
  review, owner approval is a convention here (section 1). The tooling detects and fails closed; it cannot prevent.
- Identities in records are unauthenticated. One agent can hold two principals; the session detector flags it unless the
  session is forged too (experiment row S7, not caught: a residual trust limit that only authenticated principals,
  per-worker signing keys or verified separate GitHub identities, would close; not solved in this slice). The same holds for a transcriber: the rule that no worker
  transcribes the owner binds an honest launcher, not an agent that invents a fresh identity; in a real task, GitHub
  verification is what binds a decision to the owner.
- GitHub verifications are recorded by the release guardian, a worker. A failed result is final, but an agent that
  holds the guardian's identity could record a success first. CI does not repeat the check (no token); the owner's
  review of the records pull request, or a CI job with a read-only token (procedures.md), closes that.
- `tool_recorded` evidence can be forged by a worker that bypasses the recorder. For a real task, CI's re-derivation
  catches a forged result, not a forged process. For a synthetic task, nothing in CI can, because the sandbox's commits
  are not in the repository (row F1 is caught by the same function, run inside the experiment).
- A log rewritten before it is pushed or committed cannot be detected (row R2: a residual trust limit that only an
  external, durable integrity anchor the writer cannot rewrite would close; not solved in this slice). A records branch rebuilt from `main`
  with only appending, single-parent commits is caught only by readers that saw it before, and by push CI when the
  previous tip is known; the owner's ruleset would prevent it.
- The control plane can change itself: a pull request can edit the workflow and this tooling. CI validates with the
  validator from main's history, but the workflow file runs from the pull request; only the owner's review stops such an
  edit.
- Confinement is partial: candidate code runs as the same OS user (no container or UID boundary), and network isolation
  exists only where `unshare` works. A worker that can write a shared clone's `.git/config` can define a filter driver
  that runs when another worker's diagnostic run records that checkout's status; evidence is never computed there (the
  controller clone has git's default configuration).
- **v1's control plane ends at APPROVED.** Merge observation, MERGED and everything after it (the observation plan, the
  post-change check, CLOSED as fixed, REGRESSION) are disabled (section 17): the owner merges on GitHub and watches
  `main` outside the control plane, and no merge or post-merge result is recorded. With the dormant implementation on,
  a merge observation's GitHub facts would be the verifier principal's reading of the API, trusted as its
  `external.verified` results are (row S7 if that identity is taken).
- A hand-written log whose event body is not a JSON object (other than `merge.observed`) makes replay raise rather
  than refuse; it never passes CI (section 17).
- Records are structured and secret-minimized; secret detection is defense in depth, not the boundary. No command
  output is recorded (only its sha256, size and line count; the sha256 is of the scrubbed output, so a short,
  low-entropy output could still be guessed from it). No command-line argument and no environment value is recorded
  (section 17), and a test id is recorded only in a plain shape that cannot express an assignment. What remains is
  free text a worker writes itself, scanned at append: a `name=value` pair whose name ends in a credential word
  (`password`, `MYSQL_PWD`) is found whatever the value's shape; where the word is inside a longer name
  (`token_count`), only a credential-shaped value is, and a call, a dotted reference or a complete test id never is. A
  quoted value is taken as it stands only when it holds no quote character and no backslash; anything else after an
  opening quote is ambiguous and is redacted to the end of the line (over-redaction, never a guess); a bare value runs
  to the next whitespace. A value of fewer than six characters is not found, and a password written in prose with no
  name before it ("the password is hunter2") is not found unless it is held in a credential variable of the writer's
  environment. Only records are scanned: a candidate's diff, a code commit, a commit message and a prompt are not
  (GitHub's secret scanning and push protection are the owner's settings). A failed test whose id was redacted counts
  as a contradiction, never as a pass. Anything committed stays in git history (expunge removes a free-text body from
  the tree only, and only free-text kinds can be expunged; rotate the credential).
- A run in a worker's own checkout (`agentops run`) is a diagnostic: no gate or detector counts it as evidence (a claim
  citing it is still contradicted by its failures, and its unexpected failures must be acknowledged). Its
  `subject.worktree` describes the checkout for the record (tracked changes through a private index, untracked and
  ignored files, `clean` unknown when git cannot answer), best effort: the worker's own attributes, filters and
  configuration can still change what git reports there, which is why it is not evidence.
- Household data is not detected beyond e-mail addresses, private and link-local addresses and MAC addresses. Names,
  street addresses, phone numbers, network names or public addresses written by a worker are not refused; keeping
  work synthetic (`data_class`) is the writer's responsibility. Placeholders for the host, home directory and checkout
  apply to recorded command lines and test ids only.
- A records branch is never updated from main: a merge of main into it ("Update branch") is refused by readers and CI,
  so the owner merges records pull requests as they are.
- Criteria quality bounds everything: passing defect and preserve checks does not prove the fix addresses the cause (the
  live run's reviewer showed a mutant that passes all four criterion tests).
- The experiment is synthetic and single-container, and the live run's subagents shared one machine, environment and
  GitHub credential: it tested whether the contract can be followed, not identity separation. The live run was
  recorded under rules v1 (checkout evidence, a transcribed merge, output tails); its log is archived unchanged and is
  not replayed under v2 (section 17).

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

## 14. What changed after the implementation review

Each finding was demonstrated by a probe and reproduced by an independent skeptic. Every fix has a test
(`tests/agent_ops/test_review_fixes.py` unless named), and the experiment gained rows for the attacks the review found
(S4b, S8, W1, R3, A3e). The live run's own findings are listed in `experiment-01.md`.

| Finding | Fix |
|---|---|
| SEC-1 a refusal record echoed a secret used as a key | paths keep only plain field names (`<key>` otherwise); the refusal is rescanned, falling back to coarser paths |
| SEC-2 CI scanned only task logs, and only some envelope fields | every file under `dev-records/` is scanned; events are scanned whole; `ts` and `recorder` are validated |
| SEC-3 honest prose and class-based node ids were refused | the scheme pattern needs a credential-like value; `::` and `[name=value]` parameters are not assignments |
| SEC-4 filter drivers in a shared clone's config | a checkout's status reads attributes from the empty tree; the config-level vector is a stated limit |
| SEC-5 the host placeholder hid a known value | output is scrubbed before placeholders are applied |
| SEC-6 hex, percent and base64 variants were missed | upper-case hex, lower-case escapes, `quote` with its default safe set, URL-safe base64 |
| SEC-7 every ignored file was listed | an ignored directory is one entry; at most 100 paths are listed, with the count |
| SEC-8 export wrote through a link; a leftover temp file blocked it | every path component is checked before anything is created; a unique temporary file |
| SM-01, SM-07 disposals in advance; unverified owner decisions took effect | disposal validity is decided when blocking is evaluated (after the evidence, by a non-author non-implementer, or the owner's verified decision); a real task's gates refuse while any owner decision is unverified (`owner_decision_unverified`) |
| SM-02 evidence from an earlier cycle was reused | every guard reads evidence since the state it depends on (row W1) |
| SM-03, H02 a later `verified: true` overrode a failed check | all results must be true; only a release guardian records them |
| SM-04, A3, H01 CI never re-derived anything | CI re-derives real-task logs (section 1); the documents now say what runs where |
| SM-05, H04 any worker could transcribe the owner | a transcriber holds no role and authors nothing, and is never assigned a role (rows S4, S4b; the fuzz now changes owner kinds' writers) |
| SM-06 the patch author could refute a competing cause; an accept could dispute the cause | authors and implementers cannot support or refute; an accept that disputes the cause raises CAUSE (owner-only) |
| SM-08 an empty commit got past a rejection | rejections and declines are matched on the code tree |
| SM-09 criteria changed after acceptance were never re-checked | APPROVED, MERGED, OBSERVING and CLOSED need the acceptance to stand on the current criteria |
| SM-10 MERGED, OBSERVING and CLOSED ignored findings | every gate checks blocking findings |
| SM-11 the gating transition did not count as further work | the attempted transition counts, with its acknowledgements |
| SM-12, H07 blocking reviews were ignored; anyone could write the required review | REVIEW detector (owner-only); the required review is by an assigned first-principles reviewer |
| SM-13 claims of other shapes escaped FALSE; a candidate run could "expect" to fail | claims are validated at submission; expecting failure is honoured only on the base or for a mutant |
| SM-14, H09 runs that did not run a claim's tests contradicted it | FALSE needs a clean run in which a claimed test failed or errored; AMBIGUOUS compares only runs that ran the tests |
| SM-15 an author could move its task through release | `author_cannot_release` |
| SM-16 a malformed claim crashed later guards, unrecorded | claims validated; a guard exception is a recorded `guard_error` |
| SM-17 unblocking demanded evidence newer than the block | the destination is re-checked as when first entered |
| SM-18 sessions were optional | a worker event needs a session id |
| A1 a fast-forward merge commit replaced a records branch | readers compare logs directly and refuse merge commits (row R3) |
| A2 push CI missed rebuilt branches | push mode: the previous tip must be an ancestor; a new branch is judged against main with main's validator; records branches never get the foundation exception and may hold only task logs and no merges |
| B1, B2, H06 expunge broke replay, and could erase refusals | only free-text kinds can be expunged; a marker needs a later owner decision naming it; replay accepts it |
| B3 CI checked only GitHub's test merge | CI walks every commit of the range against each parent, and compares each log at the merge base with the head |
| B4 readers raced writers in a shared cache | reads take the lock; the seen ref moves by compare-and-swap; fetches use a private ref |
| C1 a deleted records branch reset the log | the copy committed on main is read and extended |
| C2 idempotency keys ignored the writer and content | decided under the lock; a different event under a used key is `idempotency_conflict` |
| C3 a lost push acknowledgement duplicated an event | a per-attempt nonce finds the event already pushed |
| C4 a second copy of a log under another name passed | the tasks directory holds only `<task id>.jsonl` |
| H03 `pytest.toml` was not part of the oracle | pytest's configuration files at any depth are oracle paths (row A3e) |
| H05 any owner comment verified any decision | the comment must carry the decision's `Agent-Decision` line |
| H08 the investigator's run counted as the verifier's reproduction | base evidence must be the verifier's own exports |
| H10 the oracle-bypass rows had no fix to hide | each bypass now makes the criterion tests pass in its own checkout |
| H11 bytecode entered a candidate | the experiment stages only the edited paths |
| H12 the candidate's branch was declared | the recorder computes whether the head is already on main |
| H13 the live-run section was a placeholder | filled in (`experiment-01.md`) |
| H14 a failed CI run was flagged only if someone recorded it | a real task needs a verified, successful CI run of the candidate before APPROVED |
| H15 the merge docstring overclaimed | corrected: the tree check is the control for squash merges |

## 15. What changed after the re-review

The re-review re-ran every earlier probe against the fixes (each was refused as intended) and looked for variants, for
honest flows the stricter rules broke, and for overclaims. Every finding is fixed, with a test
(`tests/agent_ops/test_rereview_fixes.py`).

| Finding | Fix |
|---|---|
| RR-SM-01 a worker relabelled only its principal to transcribe the owner | a transcriber never uses an assigned worker id or a session a worker wrote from; SESSION covers transcribers |
| RR-SM-02 a claim citing a run that did not run its tests counted as executed | a claim needs a clean cited run in which its tests passed (UNEXECUTED otherwise) |
| RR-SM-03 the patch author withdrew its own cause; a refuted cause had no effect | the candidate's hypothesis withdrawn, superseded or refuted raises CAUSE (owner-only) |
| RR-SM-04 a cosmetic resubmission erased a blocking review | a blocking review blocks every later candidate until the owner disposes of it or its author resolves it |
| RR-SM-05 a failed post-merge run was ignored; a no-op run was post-change evidence | REGRESSION detector; the synthetic stand-in must pass the observation plan's checks; plans and post-change checks are further work |
| RR-SM-06 one failed verification wedged a real task forever | a failed decision has no effect and stops blocking; transport errors are inconclusive; main's controls follow their latest check |
| RR-SM-07 an unverified appointment gave the authority to verify | in a real task only `policy.GITHUB_VERIFIER` records verifications; the guardian's re-check records changed results |
| RR-SM-08 a second block was refused; an unblock voided earlier evidence | returning from BLOCKED is not entering a state again |
| RR-SM-09 malformed review and CI bodies crashed every gate | validated at write time; detectors skip malformed entries |
| RR-SM-10 independence held in one order only; an implementer-role holder could release | both orders refused; implementer-role holders cannot release |
| RR-SM-11 a disposed SESSION finding never came back | the finding cites each principal's first event |
| R1 a push could still be judged by its own validator | the shell refuses a push that does not extend the previous tip, and a deleted-and-recreated main, before choosing a validator |
| R2 a merged and deleted records branch tripped every earlier reader | readers exclude main's own commits and follow a log main carries forward |
| R3 a forged acceptance followed by BLOCKED or a rollback was never replayed | CI replays every candidate the log ever accepted |
| R4 a worker could write the expunge marker as a body and wedge the log | the marker is a reserved body (`reserved_body`) |
| R5, F4 an expunged review removed a finding or broke replay; an unverified decision could expunge | reviews are not expungeable; a real task's expunge needs a verified decision |
| R6 a squash-merged head crashed CI | a missing commit is a reported problem; CI fetches pull-request heads (best effort) |
| R7 "Update branch" on a records PR made the log unreadable | documented: records branches are never updated from main |
| R8 most commands ignored the idempotency key | every command passes it (and `--based-on`) through the recorder |
| R9 the idempotency refusal lacked its nonce | it carries it |
| R10 a log copy outside the tasks directory was never checked | task logs live only in the tasks directory |
| R11 several fixes had no test, and a test asserted a variable name | tests for the lost acknowledgement, the merged records branch and CI's re-derivation of a real task |
| R12 `render` crashed on unrelated histories | fixed |
| F1 credentials after a comma, and letter-only bearer tokens, were missed again | only `[name=value]` test parameters are exempt; `Bearer` needs no digit |
| F2 an untracked file hid the implementer's own failing run from FALSE | any run a claim cites can contradict it |
| F3 a writer-chosen environment value could redact a failing test's id | a failed case with a redacted id counts as a contradiction; stated as a limit |
| F5, F6 the documents claimed household data and all commits were screened | reworded; the limits are stated in section 12 and procedures.md |
| F7 honest text was still refused | assignments need a credential-shaped value; `git@host` is allowed |
| F8 session ids, URLs and git configuration keys were treated as secrets | credential variables are recognised by whole words, never ids, URLs or paths |
| F9 an ignored virtualenv made an honest reproduction unclean | ignored entries are recorded apart and do not make a checkout unclean, unless they could change a test run |
| F10 a secret added and removed within a change passed | every dev-records file and event is scanned at the commit that adds it |
| F11 the review's counts were wrong | corrected: 52 findings, 12 blockers, 22 major, 18 minor |


## 16. What changed after the check of the re-review's fixes

The re-review's fixes were checked through the same three lenses, each finding demonstrated by a probe and reproduced
by an independent skeptic: 25 confirmed (1 blocker, 11 major, 13 minor). Most came from the re-review's own fixes:
making a failed decision stop blocking (RR-SM-06) without voiding all its effects (FC-AUTH-01, FC-AUTH-02), narrowing
the secret patterns (F7, F8) too far (FC-SEC-1 to FC-SEC-4), exempting ignored entries (F9; FC-INT-2), and the new CI
fetch and scans (R6, F10; FC-INT-1, FC-INT-3, FC-INT-4, FC-INT-7). Every fix has a test
(`tests/agent_ops/test_fixcheck.py`), and a mutant where one line carries it (AO63 to AO86).

| Finding | Fix |
|---|---|
| FC-AUTH-01 (blocker) a decision GitHub refuted still took effect (a forged `close` closed a real task; a forged oracle approval cleared ORACLE), and no longer blocked | in a real task an owner decision has effect only once verified: `_decision`, oracle approvals, declines and work orders are read through their verification |
| FC-AUTH-02 a refuted appointment still made its worker an assigned writer, whose disposals cleared findings | a worker writes only on a verified appointment (`appointment_unverified`); a disposal counts only while its writer holds a role; exclusions count unchecked appointments |
| FC-AUTH-03 a decision citing a GitHub object that does not exist stayed unchecked forever, and each check appended a record | 404 and 410 fail the check; only transport errors are inconclusive, and one is recorded only when nothing is |
| FC-AUTH-04 one re-check during an outage made a log with a verified expunge unreadable | an expunge decision the verifier has recorded as verified stays approved (`approved_expunges`; see V-AUTH-02) |
| FC-AUTH-05 an expunge decided after an acceptance crashed CI's replay of that acceptance | each prefix is replayed with the whole log's expunge decisions; a re-derivation that cannot run is a problem, not a crash |
| FC-AUTH-06 a forged appointment binding a new worker id to the verifier's principal verified itself | the verifier keeps the worker id of its first appointment |
| FC-AUTH-07 a malformed check result or awareness hit broke replay or every gate | `problems` must be text; awareness hits name their path, line and text; readers tolerate both |
| FC-AUTH-08 a timed-out run of the merge commit raised no REGRESSION | a timeout counts as a failure |
| FC-AUTH-09 a plan recorded after OBSERVING narrowed the synthetic post-merge run | the stand-in must pass the plan accepted at OBSERVING |
| FC-INT-1 CI's fetch of pull-request heads let any pull request fail every synthetic log | a synthetic task's base counts as this repository's history only when the head descends from it |
| FC-INT-2 an ignored package, plugin metadata or extension module changed a run in a checkout recorded clean | every ignored file but byte-code and pytest caches and real virtualenvs makes a checkout unclean (see V-INT-1, V-INT-2) |
| FC-INT-3 a secret in a non-log file of the tasks directory, added and removed, passed | every dev-records file but a task log is scanned and judged at the commit that adds it |
| FC-INT-4 an event appended in a commit that also expunged was never scanned | the lines each commit appends are scanned whatever else it does |
| FC-INT-5 procedures.md let a squash-merged records branch be kept, which wedged the next records PR | delete the branch after a squash or rebase |
| FC-INT-6 a run retried under a reused key matched another commit's run | a retry must also name the same subject |
| FC-INT-7 the per-commit scan was quadratic in a log's length | each commit's own lines only |
| FC-SEC-1 credentials next to a parenthesis were missed | parentheses are part of a value; only a call is exempt |
| FC-SEC-2 digit-only, single-case and symbol passwords in `name=value` form were missed | a name ending in a credential word flags any value of six characters or more but a state word |
| FC-SEC-3 PGPASSWORD, SSHPASS, *_PASSPHRASE, NGROK_AUTHTOKEN were no longer credential variables | a word ending in a credential word counts |
| FC-SEC-4 the shell's PWD became a credential variable, refusing honest paths | PWD, OLDPWD, sockets and path values are not credentials |
| FC-SEC-5, FC-SEC-6 (as FC-INT-3, FC-INT-4) | as above |
| FC-SEC-7 (as FC-INT-2), and documents that claimed more | as above; event-schema.md and section 12 corrected |
| FC-SEC-8 any `[name=value]` pair was exempt, not only test parameters | only a complete test id or parametrized test name is |
| FC-SEC-9 the re-review's counts and the mutation count were wrong | corrected: 16 major, 18 minor; the mutation paragraph restated with the final run (experiment-01.md) |

Independent verifiers then re-ran every probe above against the fixed code (all 25 refuse or behave correctly) and
looked at the fix commit for new blocker or major defects. They confirmed 6 new major findings, each reproduced by a
skeptic; all are fixed, with tests in `tests/agent_ops/test_fixcheck.py` and mutants AO87 to AO96.

| Finding | Fix |
|---|---|
| V-AUTH-01 an exact copy of an earlier verified owner decision verified again and took effect | one owner action on GitHub (comment, review, merge) verifies one decision event; a later event citing it fails |
| V-AUTH-02 a later conclusive failure of a verified expunge decision made the log unreadable for good | an expunge the verifier recorded as verified stays approved: the blanked body cannot come back |
| V-AUTH-03 a check run without access to a private repository (GitHub answers 404) voided every verified decision | a 404 or 410 is conclusive only when the repository itself can be read; otherwise it is a transport error |
| V-INT-1 (also V-SEC-3) an empty `pyvenv.cfg` made any ignored directory an exempt virtualenv | a virtualenv needs `pyvenv.cfg`, `bin` and `lib`, nothing importable at its root, and no package-metadata name |
| V-INT-2 an isolated run (`python -I` ignores `PYTHONPYCACHEPREFIX`) read byte code planted in a cache | caches are cleared before every recorded run; cache directories are matched as whole path components |
| V-SEC-1 values led by `$`, `%`, `<` or `{`, or with an unterminated quote, were not found | only a placeholder matched in full, whose name is not credential-shaped, is exempt; an unterminated quote falls back to the bare value |
| V-SEC-2 a lower-case-led credential followed by parentheses passed as a call | a call is exempt only when its name is not credential-shaped |

A second verification round re-ran those probes against the fixes: seven of the nine were fixed, V-AUTH-01 was not
fully, and four major findings were confirmed, each reproduced by a skeptic. All four are fixed, with tests in
`tests/agent_ops/test_fixcheck.py` and mutants AO87 and AO97 to AO100.

| Finding | Fix |
|---|---|
| W-AUTH-01 (V-AUTH-01 not fully fixed) a copy whose reference only added a field the check never reads (`pr`, `type`) verified again | the GitHub object is keyed on what the check reads (the comment; the pull request and review; the pull request), and a later event citing it is refused at append (`github_object_reused`) |
| W-AUTH-02 a duplicate merge, approval or criteria event failed as a duplicate and, being the latest, wedged a real task | duplicates never enter the log, so no gate reads one; the honest flow still merges and closes |
| W-INT-1 caches were cleared only under the run's working directory, and only when git-ignored | caches are cleared across the whole checkout, untracked or ignored, wherever the run starts |
| W-SEC-1 a quoted credential holding the other quote character was half recorded | a quoted value runs to the quote that opened it; no part of it survives the scrub |

A third verification round re-ran those probes and their variants against the fixes: W-AUTH-01, W-INT-1 (for the
paths it named) and W-SEC-1 were fixed; W-AUTH-02 was not fully, and four major findings were confirmed, each
reproduced by a skeptic. All four are fixed, with tests in `tests/agent_ops/test_fixcheck.py` and mutants AO101 to
AO116 (AO22, AO49, AO92, AO98 and AO100 retargeted to the new code, same meaning).

| Finding | Fix |
|---|---|
| X-AUTH-01 (W-AUTH-02 not fully fixed) a merge or approval citation whose check failed used the GitHub object up, and the MERGED gate read the latest merge and approval whatever their checks said: an honest typo, a merge transcribed through the CLI without a tree check, a second approving review, or one forged event citing another pull request held a real task in APPROVED for good | a citation whose check failed never uses its object up; a merge without a tree check is refused, and the CLI computes the check from git; APPROVED reads the latest approval not refuted on GitHub; MERGED, CLOSED, REGRESSION and the history read the merge in effect (verified, tree-checked, after a verified approval of that head) |
| X-INT-1 (W-INT-1's remainder) a run started in the git directory, or with a local configuration that broke `git status`, of modified code was recorded clean: a failed status read as an empty one | `git_state` fails closed (`clean` unknown, with the error) outside a work tree or when `git status` fails; so does a run whose caches could not be listed and cleared |
| X-SEC-1 a bare credential holding an apostrophe (`MYSQL_PWD=Pa'Ss9vLm4Kq`) was cut at the apostrophe and passed | a bare value may hold single apostrophes |
| X-SEC-2 a quoted credential holding an escaped or doubled quote (`"O\"Brien2024!"`, `'O''Brien2024!'`) was half recorded | a quoted value runs past escaped and doubled quotes to the quote that closes it; no part of it survives the scrub |

A fourth verification round confirmed the third round's fixes for the cases they named, and found 6 major findings
still open, residues of the same three areas, each reproduced by a skeptic. Fixing variant by variant had not
converged, so at the owner's direction one bounded round closed each area structurally. Tests are in
`tests/agent_ops/test_fixcheck.py`; mutants are AO117 to AO126. AO80, AO95, AO100, AO101, AO103, AO104 and AO112 to AO114
were retargeted to the new code (AO95, AO112 and AO113 with a new meaning, named in their titles).

| Finding | Fix |
|---|---|
| Y-AUTH-01 (X-AUTH-01's remainder) a merge citation GitHub verifies but that can never take effect still used the pull request up: the owner's merge transcribed before the approval (no attacker), or a forger's citation of the real merge with a false tree check | a merge whose tree check does not match never uses its pull request up; the merge in effect need only be recorded since the acceptance, not after the approval's transcription (GitHub verifies each) |
| Y-INT-1 (W-INT-1's remainder) a planted byte-code file staged with `git add -f` was neither cleared nor reported | what is untracked is judged against HEAD, so a staged cache is cleared before the run; a cache HEAD tracks counts as a change |
| Y-INT-2 index flags the worker sets (assume-unchanged, skip-worktree) hid a modified tracked file | the checkout is compared with HEAD through a private index built from it, with the settings that let git trust anything but file contents switched off |
| Y-SEC-1 (a regression from X-SEC-2) a single-quoted credential ending in a backslash, as `bash -x`, `shlex.quote`, YAML and TOML write it, was recorded in full | the value's extent no longer depends on a quoting dialect (section 12); no escape is read |
| X-SEC-1 and X-SEC-2 remainders: a double quote inside a bare value, and bash's `'\''` and `'"'"'` escapes, still leaked | the same: a bare value runs to the next whitespace, and a quoted one to the first quote of its kind at a boundary (partly: an escaped quote followed by a boundary still leaks; see the fifth round below) |

Not taken as a finding: Y-INT-3 (the clean flag judges the start directory's checkout, not what the command runs) was
rejected by its skeptic as unchanged by these fixes. It is one instance of a property section 12 states: the recorder
runs whatever command the worker chooses, so a worker's own run is never acceptance evidence; acceptance runs are made
in fresh exports.

A fifth verification round checked the structural round (619ea83). It confirmed Y-AUTH-01, Y-INT-1, Y-INT-2, Y-SEC-1,
X-SEC-1 and the earlier W and X findings fixed. Every honest flow it tried merges and closes, and no copy or replay
takes effect. It also confirmed 4 major findings, each reproduced by a skeptic. As the owner directed, the structural
round was followed by this round and a stop, not by further fixes. The suggested fixes below were **not applied**: the
owner chose instead one final structural simplification (section 17), which removes the capability each finding lives
in (transcribed merges, checkout cleanliness as evidence, partial redaction of free output):

| Finding (superseded by section 17) | Suggested fix (not applied) |
|---|---|
| Z-AUTH-01 (introduced by 619ea83) the merge gate's `approved_head in heads` raises TypeError for a list or object head, so one forged merge event (any pull request, or PR 7 with a false tree check) holds a real task in APPROVED; on 08df8f9 the same forgery merged and closed | refuse a merge or approval at append unless its commit ids are strings (40-hex), and compare heads type-safely (`isinstance(head, str) and head in heads`) |
| Z-INT-1 (introduced by the zero-stat private index) `ident` or a clean filter in the worker's `.git/info/attributes` converts the file before it is compared, so a modified source is recorded clean, with a canonical argv and no finding | record `clean` as unknown when a worker-local `info/attributes` (in the git dir or the common dir) is non-empty or a path selects a filter driver; or compare raw work-tree bytes with what checking out HEAD would write |
| Z-SEC-1 (regression from 619ea83) a JSON or repr credential holding an escaped quote followed by `,`, `;`, `)`, `]`, `}` or a space is recorded in full (08df8f9 redacted it) | add an escape-aware entry before the dialect-free one, closed at a quote followed by a boundary (the patterns below); scrub applies both, so the longer extent wins |
| X-SEC-2 remainder: bash's `'\''` or `'"'"'` escape followed by one of those boundary characters still closes the value early | the same escape-aware entry |

The escape-aware entry the skeptic proposed and tested in a control copy (the value part; the key and separator are as in
the dialect-free entry):

```
single-quoted:  '(?:\\.|''|'\\''|'"'"'|[^\n\\'])*?'(?=[\s,;)\]}]|\Z)
double-quoted:  "(?:\\.|""|[^\n\\"])*?"(?=[\s,;)\]}]|\Z)
```

Rejected by the skeptics as minor:
- Z-INT-2: an honest checkout with a committed `eol=crlf`, `ident` or filter attribute reads as unclean. That fails
  closed, and the supported route (`agentops check --purpose reproduce`, an export) still reproduces.
- Z-SEC-2: the bare-value branch backtracks quadratically on long runs of `,`, `;` or `]`. The scrub was already
  quadratic in other ways, so a hostile candidate could already slow the verifier's run.

The verification rounds found 25, 6, 4, 4, 6, then 4 majors. Three of the last four came from the fix round before it.

## 17. The final simplification round (rules v2)

The verification rounds found 25, 6, 4, 4, 6, then 4 majors, in the same three areas each time: merge records that could
wedge or be forged, a worker's checkout read as clean when it was not, and credentials cut short by quoting dialects.
Patching variant by variant did not converge. The owner directed one final structural round: remove the capability each
area lives in, rather than defend it.

**Merges are observed, never executed or transcribed.** The v1 control plane had an agent-transcribed `merge` owner
decision and the tooling to record it. Both are gone: there is no `merge` kind, no `Recorder.merge` and no
`agentops transcribe merge`. The owner merges on GitHub. MERGED is the externally observed state:
- the release guardian (in a real task, only the verifier principal) runs `agentops observe-merge --pr N`, which reads
  the pull request through the API (`github.observe_merge`; nothing is recorded if GitHub cannot be read or answers with
  something that is not a pull request), checks the merged tree in a fresh controller clone, and records
  `merge.observed`;
- the body is strictly typed at append (`invalid_merge_observation`): exactly its ten fields, integers and booleans by
  type, commit ids of 40 hex digits, bounded strings, `source` github in a real task and synthetic in a synthetic one;
  anything else is never stored;
- an observation stands when it was made since the acceptance, the pull request is merged, GitHub's facts show no
  problem (merged by the owner, into main, not opened under the owner's login), the tree check matches, and the head is
  the head of the owner's verified approval of the current candidate (`machine.merge_problems`, total over any body);
- MERGED needs any observation that stands. No observation is `merge_not_observed`; observations none of which stands
  is `merge_not_effective`, naming the latest one's problems. Nothing is used up and nothing is unique, so a wrong,
  early, repeated, malformed or forged observation never prevents the correct one from taking effect.

So no malformed, forged or impossible merge record can crash a gate or wedge a task: it is refused when written, or it
is recorded and simply does not stand. Tests: `test_fixcheck.py` (`test_no_single_event_can_hold_a_real_task_in_approved`
over nine wrong observations and events, the malformed-observation matrix, the total gate, the unreadable merge, the
author and second-guardian refusals), `test_github.py`, `test_cli.py`; attack rows P1, M5, M6, M7.

**Evidence comes only from controller-made exports.** The worker's checkout is no longer acceptance evidence of
anything, so its cleanliness no longer matters:
- `agentops check` fetches the commit and the oracle ref by id into a fresh bare repository the controller creates
  (`change.controller_clone`: empty template, git's default configuration, no index or work tree, every `GIT_*`
  variable of the caller dropped). The fetch goes through git's pack transfer, which recomputes every object id, so an
  object whose content does not match its id (planted in a shared object store) fails the fetch instead of being
  tested. The tree is materialized from blobs (no filter runs) and the tests run isolated;
- reproduction, claim support (UNEXECUTED), acceptance, `no_change_needed`, REGRESSION and the synthetic post-change
  check read only exports; candidate identities, change classes and merge tree checks are computed in the controller
  clone too;
- `agentops run` still records a command in the worker's checkout, as a diagnostic, with its git facts under
  `subject.worktree`. A claim that cites such a run is contradicted by its failures (FALSE), and its unexpected failures
  must be acknowledged (IGNORED), but it never satisfies a gate.

Tests: `test_change.py` (planted object, worker-local attributes, filters, sparse checkout and fsmonitor, `GIT_*`
variables), `test_fixcheck.py` (a checkout run never reproduces, supports a claim, closes, or counts as a regression;
acceptance fails closed on a planted object).

**Records are structured and secret-minimized.** A run records no output text: `stdout` and `stderr` are `{sha256,
bytes, lines}`; the CLI shows the output to the worker on stderr and stores none of it. A JUnit test id or an argv
element that looks credential-bearing (a known value, a pattern, or a credential word assigned anything) is replaced
whole; a flag naming a credential (`--token`, `--db-password`) keeps its name and loses its value; an outcome-affecting
environment value is kept only when short and plain, otherwise only its sha256. Free text a worker writes is still
scanned at append, as defense in depth, and fails closed where it is ambiguous: a quoted value holding a quote character
or a backslash is redacted to the end of the line, never guessed at. Tests: `test_redact_correlation_capture.py`,
`test_cli.py`, `test_records.py`, `test_fixcheck.py`.

**The live run is archived.** The live seven-role run (`T-20261005-11e0a1`) was recorded under rules v1: checkout
evidence, a transcribed merge and output tails. Rules v2 refuse it, and rewriting it would falsify it, so it moved
unchanged (byte for byte; its sha256 is pinned in `test_committed_records.py`) to
`dev-records/agent-ops/archive/v1/`. CI checks an archived log's chain and scans it event by event and at every commit
that adds it, never replays it, and refuses any change to it once it is on the merge base. The synthetic logs were
regenerated under v2; the attack table changed only where intended (P1 is now stopped by the MERGED gate; M5 to M7 are
new).

**What did not change.** S7 (full actor impersonation) and R2 (a local log rewritten before it is pushed) remain the
stated residual trust limits (section 12). Real tasks still stop at ACCEPTED against this repository's GitHub settings.
No runtime-kernel change.

### The final round's verification, and the hard stop

The owner's list after this round: a focused adversarial verification of each changed boundary, then one integration
verification, each finding reproduced by an independent skeptic, and a hard stop: "if any blocker/major remains in one
of these same three areas, do not begin another patch cycle. Disable the affected capability in v1, document the
residual limitation, and return for owner review." The verification ran on 5fa9387.

**Closed.** Each boundary's old finding is closed: Z-AUTH-01 (the forged-merge crash, now a typed
`invalid_merge_observation`), Z-INT-1 (worker attributes and filters reach no export), and Z-SEC-1 with X-SEC-2's
remainder (no output text is kept; ambiguous quoting redacts to the end of the line). The **evidence boundary had no
finding**. Its verifier tried worker-local attributes, ident, filters and eol settings; hooks, fsmonitor and sparse
checkout; index flags; planted and corrupted objects and alternates; replace refs, grafts and shallow files; `GIT_*`
variables; a redirected worktree `.git` file; abbreviated ids and ref names that look like commit ids; and checkout runs
offered as reproduction, claim support or acceptance. All of them failed closed or did not count.

**Confirmed majors, and what v1 disables instead of patching them:**

| Finding | Area | v1 |
|---|---|---|
| V2-MERGE-01: a hand-written `merge.observed` whose body is not a JSON object made replay, CI and the CLI readers raise instead of refuse (the writer path refused it; CI still failed, never passed) | merge | **Merge observation is disabled** (`policy.MERGE_OBSERVATION_ENABLED = False`): `merge.observed` and the MERGED transition are refused with `merge_disabled` before a body is read, so every merge record, any shape, is a typed refusal. v1's control plane ends at APPROVED; the owner merges on GitHub and watches `main` outside it. |
| V2-MERGE-02 / V2-INTEGRATION-01: an honest observation made from a clone that lacked the merge (tree check null), followed by the correct one, closed the task, but CI's recomputation compared the null with git's result and rejected the log for good | merge | as above: no observation is recorded, so none is recomputed |
| V2-MERGE-03: a "rebase and merge" of a multi-commit branch never stood: the tree check merged onto the previous rebased commit | merge | as above |
| V2-RECORDS-01: the environment fingerprint kept a credential flag's space-separated value (`PYTEST_ADDOPTS="-q --password X"`) verbatim | credentials | **No environment value is recorded**: only which outcome-affecting variables are set (null), and the task id in `GUPPI_AGENT_TASK` when it is one |
| V2-RECORDS-02: argv minimization relied on a vocabulary of credential names and missed `DB_PASS=`, `SSHPASS=`, `*_PASSPHRASE=`, `--passphrase`, `--oauth2-bearer` (also in test ids) | credentials | **No argument text is recorded**: the program's plain base name and one `[OMITTED]` per argument. A JUnit test id is recorded only in a plain shape (module, class and function names, and a parameter id of letters, digits and `_ . -`); anything else is replaced whole |
| V2-INTEGRATION-02: CI passed any rule-violating log placed under `archive/v<N>/` | records / CI | **The archive is closed**: CI accepts there only the logs `policy.ARCHIVED_LOGS` pins by path and sha256 (today, the v1 live run) |

Rejected by its skeptic as minor: V2-RECORDS-03, the history report cutting a command line inside a redaction marker
(a typed refusal the historian resolves by editing the report; and v1 now records no argument text).

**The dormant merge implementation is kept, not deleted.** With the switch on, the observation rules, the MERGED,
OBSERVING and CLOSED gates and the post-merge detectors are what this section describes above, and the test modules
that cover them turn the switch on for their duration (`tests/agent_ops/test_fixcheck.py` and others);
`tests/agent_ops/test_v1_limits.py` checks the v1 defaults. Turning it on is the owner's decision, after the three merge
findings are fixed and verified: refuse a non-object body in `records.validate`; recompute in CI only an observation
whose tree check is recorded; and compare a rebase merge's tree with the approved change applied to the merge base.

**Residual limits stated, not fixed (hard stop):**
- A hand-written log whose event body is not a JSON object (for a kind other than `merge.observed`, such as
  `task.transition` or `owner.decision`) makes replay raise rather than refuse. It never passes: replay, and so CI,
  fails. The writer path refuses such a body.
- A JUnit test id in the plain shape can still hold a bare credential with no recognisable pattern (no assignment can
  be expressed in that shape), as free text can.
- `tool_recorded` evidence remains unauthenticated: a hand-labelled export run in a synthetic task is accepted (CI's
  re-derivation covers real tasks only). This was already stated in section 12.
