# The task state machine

The state of a task is never stored: it is replayed from the task's log (`machine.replay`). Every event is checked against
the events before it (`machine.check`) when it is appended and again whenever a log is validated, in CI included. A
refused attempt is appended as `transition.refused` with a stable code, so it is never silent. `tests/agent_ops/
test_docs.py` checks that the tables below match the code.

## States

`REPORTED`, `TRIAGED`, `REPRODUCED`, `HYPOTHESIS_PROPOSED`, `IMPLEMENTING`, `IMPLEMENTED`, `VERIFYING`, `ACCEPTED`,
`REJECTED`, `APPROVED`, `MERGED`, `OBSERVING`, `CLOSED`, `BLOCKED`, `ROLLED_BACK`, `REOPENED`.

`CLOSED` carries a resolution: `fixed` (only from `OBSERVING`), or one of `not_reproduced`, `duplicate`, `invalid`,
`no_change_needed`, `wont_fix` (the owner's decision, from an earlier state). A closed task only reopens or rolls back.

## Edges

Each line is a destination and the states it may be entered from. `BLOCKED` is entered from any state that is not closed
and left only to the state it was entered from.

```edges
TRIAGED: REPORTED, REOPENED, REJECTED
REPRODUCED: TRIAGED
HYPOTHESIS_PROPOSED: REPRODUCED, REJECTED, IMPLEMENTING
IMPLEMENTING: HYPOTHESIS_PROPOSED, ACCEPTED
IMPLEMENTED: IMPLEMENTING
VERIFYING: IMPLEMENTED
ACCEPTED: VERIFYING
REJECTED: VERIFYING, ACCEPTED
APPROVED: ACCEPTED
MERGED: APPROVED
OBSERVING: MERGED
CLOSED: OBSERVING, REPORTED, TRIAGED, REPRODUCED, HYPOTHESIS_PROPOSED, REJECTED, ACCEPTED
ROLLED_BACK: MERGED, OBSERVING, CLOSED
REOPENED: CLOSED, ROLLED_BACK
```

## Guards (what the log must already hold)

**Evidence belongs to the current cycle.** Every guard reads only evidence recorded since the state it depends on was
last entered (returning from BLOCKED is not entering a state again): a verdict since the task last entered VERIFYING, an approval and a release check since it last entered
ACCEPTED, a merge observation since ACCEPTED, an observation plan since MERGED, a post-change check since OBSERVING, and reports
since the task was last reopened. A rework, a rejection or a rollback therefore never carries old evidence forward.

**Every gate re-checks.** ACCEPTED, APPROVED, MERGED, OBSERVING and CLOSED (fixed) each refuse while a finding is
blocking, counting the transition being attempted as further work by its writer (so a writer's own unacknowledged
failure blocks its own transition), and, in a real task, while any owner decision is not verified on GitHub.

| Destination | Who writes the transition | Evidence required |
|---|---|---|
| TRIAGED | any assigned worker | the owner's criteria (`criteria.set`) with at least one defect criterion; after a rejection, new criteria or the owner's reopening |
| REPRODUCED | any assigned worker | a `reproduce` export run (`agentops check`) of the base commit with the task's oracle that exited 1 with a defect criterion's test failed (not errored, skipped or missing) |
| HYPOTHESIS_PROPOSED | any assigned worker | a hypothesis recorded since the current state was entered (from IMPLEMENTING: one of the implementer's own) |
| IMPLEMENTING | an assigned implementer | from ACCEPTED, this voids the acceptance: the next candidate is judged afresh |
| IMPLEMENTED | that implementer | its `patch.submitted` since IMPLEMENTING was entered |
| VERIFYING | an assigned verifier that authored no patch in the task | — |
| ACCEPTED | that verifier | its accept verdict, since VERIFYING, on the current candidate (head commit and code tree) and the current criteria hash; no reject verdict and no owner decline of this code (matched on the code tree, so a new commit with the same tree does not get past a rejection); its own acceptance runs since VERIFYING (exports with the task's oracle, allow-listed environment): on the candidate one that exited 0 with every criterion test passed, and on the base, for each defect criterion one that exited 1 with its tests failed and for each preserve criterion one with its tests passed (the verifier reproduces the failure itself); the gate checks |
| REJECTED | the verifier, or anyone after the owner declines | from VERIFYING: a reject verdict on the current candidate since VERIFYING; from ACCEPTED: the owner's `decline` |
| APPROVED | any non-author (normally the release guardian) | the owner's approval of exactly this candidate and a passing release check of it by a non-author bound to the criteria hash, both since ACCEPTED; a first-principles review of this candidate by an assigned first-principles reviewer if the owner's criteria ask for one; the acceptance still standing on the current criteria; in a real task, the approval verified on GitHub, branch rules on main that require the owner's review, and a CI run of the candidate head, every attempt successful, verified on GitHub; the gate checks |
| MERGED | any non-author | **disabled in v1** (`merge_disabled`; `policy.MERGE_OBSERVATION_ENABLED`): v1's control plane ends at APPROVED, so this row and the OBSERVING and CLOSED (fixed) rows below apply only with the dormant implementation on. Then: a merge observation (`merge.observed`) since ACCEPTED that stands: the pull request merged with no problem in what GitHub showed (merged by the owner, into main, not opened under the owner's login), a tree check that matches (the merged tree equals a clean merge of the approved head onto the merge's first parent, and is not a no-op; computed in a controller clone), and a merged head that is the head of the owner's verified approval of the current candidate since ACCEPTED. Any one observation that stands is enough: a wrong or early one never blocks a later correct one. No observation since ACCEPTED is `merge_not_observed`; observations none of which stands is `merge_not_effective`, naming the latest one's problems. The acceptance still standing; the gate checks |
| OBSERVING | any non-author | an observation plan since MERGED watching every criterion test, with a window and a reopen trigger; the gate checks |
| CLOSED (fixed) | any non-author | from OBSERVING; a passing post-change check since OBSERVING of the merge commit by a non-author, citing a successful CI result of that commit (verified, every attempt successful; in a synthetic task, an export run of the merge commit in which every check of the observation plan passed stands in); no failed export run of the merge commit since the merge (REGRESSION); the gate checks |
| CLOSED (other) | any non-author | the owner's `close` decision with that resolution; `not_reproduced` needs the recorded reproduction attempts; `no_change_needed` needs an export run where every criterion passes |
| CLOSED (any) | — | a gap report and a history report by non-authors since the task was last reopened; in a real task, every owner decision and CI result verified |
| ROLLED_BACK | any assigned worker | the owner's `rollback` decision with the revert commit |
| REOPENED | any assigned worker | the owner's `reopen` decision |
| BLOCKED | any assigned worker | a reason |
| leaving BLOCKED | any assigned worker | the owner's `unblock` decision after the block, and the evidence for the destination again, judged as when the task first entered it |

## Separation of duties

- Roles come only from the owner's `role.assigned`. A worker id is bound to one principal for the whole task, and a writer
  must use the principal it was assigned and a session id. No worker writes as the owner.
- Owner decisions are transcribed by a principal that holds no role in the task and authored nothing (a transcriber,
  such as the launcher), under a worker id no worker was assigned and a session no worker wrote from: no worker
  transcribes them, and a transcriber is never assigned a role. The SESSION detector covers transcribers too.
- An implementer of the task, or any author of a patch in it, is never assigned verifier, release guardian,
  first-principles reviewer, observability auditor or historian; and a verifier or release guardian never implements.
- An author never verifies, release-checks, records a GitHub verification or a CI result, confirms the change after
  the merge, writes the gap or history report, moves the task to APPROVED, MERGED, OBSERVING or CLOSED, supports or
  refutes a cause, or disposes of a finding; neither does a worker holding the implementer role.
- GitHub verifications and merge observations are recorded by a release guardian that authored no patch; in a real
  task, only by the verifier principal named in `policy.py` (an owner-reviewed file), under the worker id of its first
  appointment, so a later decision cannot hand the authority to verify to another worker.
- No agent merges or records a merge as an owner act. The owner merges on GitHub. In v1 merge observation is disabled:
  `merge.observed` and MERGED are refused with `merge_disabled` before a body is read. With the dormant implementation
  on, MERGED rests on what the release guardian observes of the pull request (`agentops observe-merge`). An observation is strictly typed when it is written
  (`invalid_merge_observation`: exactly its fields, commit ids of 40 hex digits, `source` github in a real task and
  synthetic in a synthetic one), uses nothing up, and the gate that reads it is total over any body, so no malformed,
  forged or impossible observation can crash the gate or hold a task.
- In a real task an owner decision has effect only once verified on GitHub. A worker writes only once its appointment
  is verified (`appointment_unverified`; the verifier itself may record checks before its own appointment is), and a
  close, reopen, rollback, unblock, decline, disposal, oracle approval or work order counts only once verified. A
  failed check of a GitHub object is final and the decision never has effect; it no longer blocks the gates (criteria
  whose check failed keep blocking until the owner sets criteria again). An appointment not yet checked, or whose check
  failed, still counts for the independence and author exclusions. One owner action on GitHub (a comment or a review)
  records one decision: an event citing a GitHub object an earlier owner decision already cites is refused
  (`github_object_reused`), whatever else its reference says, unless that earlier citation can never take effect (its
  check failed). The gates read only what verified: APPROVED the latest approval of the candidate not refuted on
  GitHub; MERGED, CLOSED, the REGRESSION detector and the history the merge in effect (the latest merge observation
  since the acceptance that stands, as in the MERGED row). A check that only reports a
  transport error is inconclusive; a cited object that does not exist fails it, when the repository itself can be read
  (GitHub answers 404 to a client that may not see a private repository). Main's controls, which change over time, are
  judged on their latest conclusive check.
- A finding stops blocking only while a valid disposal names it: by a non-author that still holds a role and does not
  hold the implementer role, or the owner's verified `dispose`, recorded after every event the finding cites. Findings of the kinds ORACLE,
  CONTROL, DISAGREE, CAUSE, SESSION and REVIEW are disposed of by the owner only. A blocking review also stops blocking
  when its own author records a later review that names it in `resolves`.

## Refusal codes

Every refusal is recorded with one of these codes.

```codes
actor_incomplete: the actor lacks a worker id, a principal or a session id
already_blocked: the task is already blocked
already_reported: task.reported is only the first event
appointment_unverified: in a real task, the worker's appointment is not verified on GitHub (one whose check failed never is); a worker writes only once it is
approval_unverified: a real task's owner approval is not verified on GitHub
assessment_without_run: supporting or refuting a hypothesis must cite a recorded run
author_cannot_assess: an implementer or patch author cannot support or refute a cause
author_cannot_check: an author cannot confirm its own change after the merge
author_cannot_dispose: an author or implementer cannot dispose of a finding about its work
author_cannot_release: an author or implementer cannot release-check its candidate or move its task through release
author_cannot_report: an author cannot write the gap or history report
author_cannot_transcribe: a worker of the task (by principal, worker id or session) cannot transcribe the owner's decisions or record CI results that judge its change
author_cannot_verify: an author cannot verify; GitHub verifications are recorded by a release guardian that authored nothing (in a real task, the verifier principal named in policy.py)
bad_candidate: the candidate does not name its head commit and code tree
bad_cause_assessment: a verdict's cause assessment is missing or malformed
bad_claim: a claim must name a criterion of the task, assert 'passes', list that criterion's tests and cite runs by id
bad_criterion: a criterion lacks an id, a type or pytest node ids, or names a command
bad_falsifier: a hypothesis needs a structured falsifier
bad_gap_report: the gap report breaks its format's rules
bad_intent: a run's purpose or expected outcome is missing
bad_status: an unknown hypothesis status
bad_verdict: a verdict is accept or reject
blocking_findings: findings nobody allowed has disposed of
closed: a closed task only reopens or rolls back
competitor_cannot_refute: the author of a competing cause cannot refute this one
criteria_hash_mismatch: the criteria hash is not the hash of the criteria
criteria_not_shown_passing: no_change_needed needs a run where every criterion passes
data_class: household data, or a synthetic flag that does not match the data class
duplicate_hypothesis: a hypothesis id is used twice
expunged_without_decision: an expunged body with no owner decision allowing it, or of a kind that cannot be expunged
external_unverified: a real task's owner decisions and CI results are not all verified
fixed_needs_observation: a fixed task closes from OBSERVING
github_object_reused: in a real task, an earlier owner decision that can still take effect (its check has not failed) already cites this GitHub object; one owner action records one decision
guard_error: the guard could not evaluate the event; it is refused
idempotency_conflict: an idempotency key already names a different event
independence: an implementer cannot hold an independent role in either order, nor a transcriber hold a role
insufficient_evidence: the acceptance evidence is missing (the detail lists what)
invalid_approval: an approval does not decide approve or decline on a candidate with a 40-hex head commit and a 64-hex code tree
invalid_merge_observation: a merge observation is not exactly the typed fields the controller records (pr, merged, merge_commit, head, base, merged_by, tree_check, problems, observed_at, source); it is refused and never stored
invalid_transition: not an edge of the machine
main_branch: a candidate on main (by name, or a head already on main)
merge_disabled: merge observation and MERGED are disabled in v1 (policy.py): the control plane ends at APPROVED, and the owner merges on GitHub outside it
merge_not_effective: there are merge observations since the acceptance, none of which stands (the detail names the latest one's problems); a correct observation recorded later takes effect
merge_not_observed: no merge observation since the acceptance (the owner merges on GitHub; the release guardian runs agentops observe-merge)
missing_field: a required field is missing
no_accept_verdict: no accept verdict on the current candidate since VERIFYING
no_ci_result: a real task needs a verified, successful CI run of the candidate head
no_criteria: no owner criteria with a defect criterion
no_done_field: a patch never carries a status or done field
no_first_principles_review: the owner asked for a first-principles review
no_fresh_hypothesis: no hypothesis since the current state was entered
no_observation_plan: no observation plan
no_owner_approval: no owner approval of this candidate
no_patch: no patch since IMPLEMENTING was entered
no_post_change_check: no passing post-change check of the merge commit
no_reject_verdict: no reject verdict on the current candidate
no_release_check: no passing release check of this candidate by a non-author
no_reproduction_attempt: not_reproduced needs the reproduction attempts
not_assigned: the worker holds no role in the task
not_expungeable: only an earlier event of a free-text kind can be expunged
not_implementer: only an assigned implementer starts implementing
not_owner: no worker writes as the owner
not_reported: a task starts with task.reported
not_reproduced: no base run fails a defect criterion
not_yours: only the author withdraws or supersedes a hypothesis
owner_close_required: closing without a fix is the owner's decision
owner_decision_unverified: a real task's owner decisions are not all checked on GitHub, or the criteria in force failed their check
owner_decline_required: leaving ACCEPTED for REJECTED is the owner's decision
owner_only_finding: this finding is disposed of by the owner
owner_reference_required: an owner decision names the owner login and a GitHub object
owner_reopen_required: reopening is the owner's decision
owner_review_not_enforced: main does not require the owner's review on GitHub
owner_rollback_required: a rollback is the owner's decision
owner_unblock_required: only the owner unblocks
patch_outside_implementing: a patch is submitted in IMPLEMENTING
patch_without_hypothesis: a patch acts on a live hypothesis
plan_misses_criteria: the observation plan must watch every criterion test
principal_mismatch: the worker id is assigned to a different principal
records_in_patch: a patch never carries dev-records changes
rejected_candidate: a verifier rejected this code, or the owner declined it
rejected_needs_new_criteria: back to triage after a rejection needs new criteria or the owner
reserved_body: the expunge marker is reserved for an owner-approved expunge
resolution_required: closing needs a resolution
rollback_required: a patch touching persistent state needs rollback instructions
self_assessment: a hypothesis is supported or refuted by someone else
sensitive_content: a secret or personal data in the event (paths and detectors only are kept)
stale_candidate: the verdict or check names a candidate that is not the current one
stale_criteria: the verdict judged other criteria, or the criteria changed after acceptance
stale_state: the transition names a state the task is not in
stale_view: a gate-relevant event was appended after the event the writer read
synthetic_in_real_task: a synthetic owner decision in a real task
synthetic_owner_required: a synthetic task's owner decisions name the synthetic owner
text_too_long: a text field over 4096 characters
unblock_to_origin: a blocked task returns only to the state it came from
unknown_decision: an unknown owner decision
unknown_hypothesis: the hypothesis does not exist
unknown_kind: an unknown event kind
unknown_role: an unknown role
unknown_state: an unknown state
unknown_subject: a verification names no external event of the task
verifier_not_independent: only an assigned verifier that authored no patch verifies
wrong_base: the candidate is not based on the task's base commit
wrong_basis: the kind requires another basis
wrong_role: the kind is written by another role
```
