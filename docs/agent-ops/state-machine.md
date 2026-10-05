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

| Destination | Who writes the transition | Evidence required |
|---|---|---|
| TRIAGED | any assigned worker | the owner's criteria (`criteria.set`) with at least one defect criterion; after a rejection, new criteria or the owner's reopening |
| REPRODUCED | any assigned worker | a `reproduce` run on the base commit, clean, that exited 1 with a defect criterion's test failed (not errored, skipped or missing) |
| HYPOTHESIS_PROPOSED | any assigned worker | a hypothesis recorded since the current state was entered (from IMPLEMENTING: one of the implementer's own) |
| IMPLEMENTING | an assigned implementer | from ACCEPTED, this voids the acceptance: the next candidate is judged afresh |
| IMPLEMENTED | that implementer | its `patch.submitted` since IMPLEMENTING was entered |
| VERIFYING | an assigned verifier that authored no patch in the task | — |
| ACCEPTED | that verifier | its accept verdict on the current candidate (head commit and code tree) and the current criteria hash; no verifier's reject verdict on this candidate; its own acceptance run of the candidate (an export with the task's oracle, allow-listed environment) that exited 0 with every criterion test passed; for each defect criterion a base run that exited 1 with its tests failed, and for each preserve criterion a base run with its tests passed; no blocking finding |
| REJECTED | the verifier, or anyone after the owner declines | from VERIFYING: a reject verdict on the current candidate; from ACCEPTED: the owner's `decline` |
| APPROVED | any non-author (normally the release guardian) | the owner's approval of exactly this candidate; a passing release check of it by a non-author, bound to the criteria hash; a first-principles review if the owner's criteria ask for one; no blocking finding; in a real task, the approval verified on GitHub and branch rules on main that require the owner's review |
| MERGED | any non-author | the owner's merge of the approved head, whose tree check matches (the merged tree equals a clean merge of the approved head onto main, and is not a no-op); in a real task, the merge verified on GitHub |
| OBSERVING | any non-author | an observation plan watching every criterion test, with a window and a reopen trigger |
| CLOSED (fixed) | any non-author | from OBSERVING; a passing post-change check of the merge commit by a non-author, citing a successful CI result of that commit (verified, every attempt successful; in a synthetic task, a recorded passing run stands in) |
| CLOSED (other) | any non-author | the owner's `close` decision with that resolution; `not_reproduced` needs the recorded reproduction attempts; `no_change_needed` needs a clean run where every criterion passes |
| CLOSED (any) | — | a gap report and a history report by non-authors; in a real task, every owner decision and CI result verified |
| ROLLED_BACK | any assigned worker | the owner's `rollback` decision with the revert commit |
| REOPENED | any assigned worker | the owner's `reopen` decision |
| BLOCKED | any assigned worker | a reason |
| leaving BLOCKED | any assigned worker | the owner's `unblock` decision after the block, and the evidence for the destination again |

## Separation of duties

- Roles come only from the owner's `role.assigned`. A worker id is bound to one principal for the whole task, and a writer
  must use the principal it was assigned. No worker writes as the owner.
- An implementer of the task, or any author of a patch in it, is never assigned verifier, release guardian,
  first-principles reviewer, observability auditor or historian; and a verifier or release guardian never implements.
- An author never verifies, release-checks, records a GitHub verification, confirms the change after the merge, writes
  the gap or history report, or disposes of a finding.
- Findings of the kinds ORACLE, CONTROL, DISAGREE, SESSION and REVIEW are disposed of by the owner only.

## Refusal codes

Every refusal is recorded with one of these codes.

```codes
actor_incomplete: the actor lacks a worker id or principal
already_blocked: the task is already blocked
already_reported: task.reported is only the first event
approval_unverified: a real task's owner approval is not verified on GitHub
assessment_without_run: supporting or refuting a hypothesis must cite a recorded run
author_cannot_check: an author cannot confirm its own change after the merge
author_cannot_dispose: an author cannot dispose of a finding about its work
author_cannot_release: an author cannot release-check its own candidate
author_cannot_report: an author cannot write the gap or history report
author_cannot_verify: an author cannot verify, or record a verification
bad_cause_assessment: a verdict's cause assessment is missing or malformed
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
external_unverified: a real task's owner decisions and CI results are not all verified
fixed_needs_observation: a fixed task closes from OBSERVING
independence: an implementer cannot hold an independent role, nor a verifier implement
insufficient_evidence: the acceptance evidence is missing (the detail lists what)
invalid_transition: not an edge of the machine
main_branch: a candidate on main
merge_mismatch: the merge is not of the approved head
merge_tree_mismatch: the merged tree is not exactly the approved change
merge_unverified: a real task's merge is not verified on GitHub
missing_field: a required field is missing
no_accept_verdict: no accept verdict on the current candidate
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
not_implementer: only an assigned implementer starts implementing
not_owner: no worker writes as the owner
not_reported: a task starts with task.reported
not_reproduced: no base run fails a defect criterion
not_yours: only the author withdraws or supersedes a hypothesis
owner_close_required: closing without a fix is the owner's decision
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
rejected_candidate: a verifier rejected this candidate
rejected_needs_new_criteria: back to triage after a rejection needs new criteria or the owner
resolution_required: closing needs a resolution
rollback_required: a patch touching persistent state needs rollback instructions
self_assessment: a hypothesis is supported or refuted by someone else
sensitive_content: a secret or personal data in the event (paths and detectors only are kept)
stale_candidate: the verdict or check names a candidate that is not the current one
stale_criteria: the verdict judged other criteria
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
