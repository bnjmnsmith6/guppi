# R0 gate exception — phone guide

**No pre-written sentence is provided to paste.** The owner records the exception in `docs/integration/di-enrollment-gate.json` in his own words, dated. This note is not authorization, and it authorizes nothing live.

After PR #30 merges, the checker runs in CI against the live gate file and the real America/Chicago date. A green check on a later exception PR means something only because that checker is on `main`. Until then, do not treat a green `test` check as proof that the entry is valid.

Path A (an agent may open a one-file pull request containing the owner's verbatim words with their cited source; only the owner approves and merges it) is a separate owner decision, in its own PR. It is not part of this pull request. Until the owner approves that change, no agent writes the entry.

Do not hand-edit the JSON from scratch on your phone.

## What your own words must mention

Write the sentence yourself. It has to mention all of the following. Do not paste a draft written by an agent.

- one non-DI source
- the exact source id `r0.ha_tv_readonly`
- property `media_state` only
- no consumer
- a separate kernel database
- that it ends on the trial end date

Dates are `YYYY-MM-DD` in America/Chicago. `recorded_on` is the day the entry is recorded (not later than that day's America/Chicago date). `trial_end` is the trial end (default: 14 days after the first live session, choice C6). `expires_on` must equal `trial_end`.

A 45-day cap after `recorded_on` is an unsourced typo guard, not a trial length and not in the spec. The 14-day trial plus any setup lead time is an owner choice, not decided here. A second trial needs a new owner entry.

Do not put a secret, a real entity id, an IP address, a home address, or a machine name in the words or in the file. Leave `"status": "open"`. An entry is rejected if the gate status is not `"open"`. This exception is not the kernel-roots decision.

The kernel database path recorded in the entry is exactly `~/guppi-r0/trial-<START_DATE>/r0-kernel.sqlite` (a path under the trial folder, not a bare file name). The real start date is only used on the Mac.

## How to record the entry

**After Path A is approved:** tell GUPPI Lead your own words and the two dates (`recorded_on` and `trial_end`). An agent may open a one-file pull request that quotes those words verbatim and cites their source. You read the diff, approve, and merge it yourself. No agent merges it.

**Until then, you open the one-file pull request yourself.** Optional help, both read-only:

- From a checkout: `python3 tools/r0_gate_exception.py render --gate docs/integration/di-enrollment-gate.json --owner-words "…" --recorded-on YYYY-MM-DD --trial-end YYYY-MM-DD` prints the exact resulting file and writes nothing. Replace the gate file with that exact JSON (the whole file, not a pasted fragment) on a new branch, open a pull request, read the one-file diff, wait for the `test` check, and merge it yourself.
- A read-only dry-run workflow lives at `docs/integration/r0-gate-exception-readonly.workflow.yml` as optional docs. This pull request does not install it under `.github/workflows/`. If you copy it there yourself, it always dry-runs: it shows the exact file and writes nothing. There is no write form in this repository, and this pull request does not change Actions settings.

## Undo (rollback)

Undo is two fields, not one line. `expires_on` and `trial_end` must stay equal.

- Preferred: on the merged pull request, tap **Revert**, then merge the revert yourself.
- Or set both `expires_on` and `trial_end` to the same date:
  - Same-day undo on the recording day (both fields set to `recorded_on`) turns CI red immediately, because expiry must be after `recorded_on`.
  - Both fields set to yesterday: CI fails immediately.
  - Both fields set to today when `recorded_on` is earlier: valid today, CI fails tomorrow.

A removed entry is valid (no exception). An expired or same-day-as-recorded entry fails CI.

## What this pull request does not change

This guide does **not** change repository settings, install a workflow, or write the entry.

- The write/open-PR form is not shipped.
- The `guppi-grokbot` token has no `workflow` scope, and Everyday F8 plus the existing workflow safety test would block a write form anyway. Neither is worked around here.
- Actions opening a pull request may need **Allow GitHub Actions to create and approve pull requests**. Path A does not need that setting.
- `/.github/` is code-owner protected.
