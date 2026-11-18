# R0 gate exception — 3-step phone guide for the owner form

**No agent should add this entry, and no pre-written sentence is provided to paste.** The owner records the exception in `docs/integration/di-enrollment-gate.json` in his own words, dated, as his own pull request. This note is not authorization, and it authorizes nothing live.

Do not hand-edit the JSON from scratch on your phone. The form (or the exact file it prints) is the path. The checker already runs in CI, including on this repository *before* any entry exists. A green check on a later exception PR means something only because that checker is already on `main`.

## What your own words must mention

Write the sentence yourself. It has to mention all of the following. Do not paste a draft written by an agent.

- one non-DI source
- the exact source id `r0.ha_tv_readonly`
- property `media_state` only
- no consumer
- a separate kernel database
- that it ends on the trial end date

Dates are `YYYY-MM-DD` in America/Chicago. `recorded_on` is the day you run the form (not in the future, and within one day of today). `trial_end` is the trial end (default: 14 days after the first live session, choice C6). Expiry is set equal to `trial_end`. A hard cap of 45 days after `recorded_on` rejects a typo year. A second trial needs a new owner entry.

Do not put a secret, a real entity id, an IP address, a home address, or a machine name in the words or in the file. Leave `"status": "open"`. This exception is not the kernel-roots decision.

The kernel database path recorded in the entry is exactly `~/guppi-r0/trial-<START_DATE>/r0-kernel.sqlite` (a path under the trial folder, not a bare file name). The real start date is only used on the Mac.

## Install the form (one owner step, once)

The form YAML is in the repo as docs, not yet under `.github/workflows/`, for two owner-side reasons this pull request cannot fix and does not change settings to work around:

1. The `guppi-grokbot` token has no `workflow` scope, so it cannot push a file under `.github/workflows/`.
2. Everyday F8 forbids later milestones from editing existing test files outside `tests/everyday/` and `tests/device_intelligence/` (adds only). The existing workflow safety test (`tests/agent_ops/test_cli.py`) rejects any workflow with write permissions. The full form needs a narrow, owner-approved exception in that test before it can live in `.github/workflows/` without failing CI.

**What you can install today, without editing that test:** copy `docs/integration/r0-gate-exception-readonly.workflow.yml` to `.github/workflows/r0-gate-exception.yml` on a branch, as your own commit or pull request. That copy always dry-runs: it shows the exact file and writes nothing.

**The full form** (dry run on by default; when dry run is off, it opens a one-file PR) is `docs/integration/r0-gate-exception.workflow.yml`. Install that only after the safety-test exception is in place. Opening a PR from Actions may also need the owner setting **Allow GitHub Actions to create and approve pull requests**. A pull request opened with `GITHUB_TOKEN` may not show the usual `test` check until you close and reopen it, or push an empty commit with your account.

## Three steps, on your phone (after the read-only form is installed)

1. Open the repository on GitHub → **Actions** → **R0 gate-exception form** → **Run workflow**. Fill in your own words, the `recorded_on` date, and the `trial_end` date. Leave dry run on. Run it. Open the finished run and read the **exact resulting file** in the summary. Nothing is written and no pull request is opened.
2. Open `docs/integration/di-enrollment-gate.json` in GitHub's file editor, start a new branch, and replace the file with that exact JSON from the summary (or add only the `owner_exceptions` block it shows). Leave `"status": "open"`. Commit.
3. Open a pull request from that branch, read the one-file diff, wait for the `test` check if it runs, and merge it yourself. No agent should open or merge it for you.

If the full form has been installed: step 1 is the same with dry run on; step 2 is the same form with dry run off, which opens the one-file PR for you; step 3 is still you merging it yourself.

## Undo (rollback)

- Preferred: on the merged pull request, tap **Revert**, then merge the revert yourself.
- Or make a one-line edit that sets both `expires_on` and `trial_end` to today (registration stops the same day; CI fails the next day) or to yesterday (CI fails immediately).

Either way, R0 may not register on the next start, and a removed or expired entry fails the registration check.

## Owner-side settings this form cannot flip

This guide and the workflow do **not** change repository settings.

- `/.github/` is code-owner protected.
- The `guppi-grokbot` token has no `workflow` scope.
- Everyday F8 plus the existing workflow safety test block installing the write/open-PR form until the owner allows a narrow exception in `tests/agent_ops/test_cli.py`.
- Actions opening a pull request may need **Allow GitHub Actions to create and approve pull requests**.
- A pull request opened with the default `GITHUB_TOKEN` may not show the usual `test` check until you close and reopen it, or push an empty commit with your account.
