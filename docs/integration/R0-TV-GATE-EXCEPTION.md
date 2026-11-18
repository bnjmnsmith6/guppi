# R0 gate exception — 3-step phone guide for the owner form

**No agent should add this entry, and no pre-written sentence is provided to paste.** The owner records the exception in `docs/integration/di-enrollment-gate.json` in his own words, dated, as his own pull request, by running the GitHub form below. This note is not authorization, and it authorizes nothing live.

Do not hand-edit the JSON on your phone. The form builds the exact file, validates it, and (when dry run is off) opens a one-file pull request for you to merge yourself.

The checker already runs in CI, including on this repository *before* any entry exists. A green check on a later exception PR means something only because that checker is already on `main`.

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

## Three steps, on your phone

1. After the gate-checker pull request is merged, open the repository on GitHub → **Actions** → **R0 gate-exception form** → **Run workflow**. Leave **dry run** on (it is on by default). Fill in your own words, the `recorded_on` date, and the `trial_end` date. Run it. Open the finished run and read the **exact resulting file** in the summary. Nothing is written and no pull request is opened.
2. If that file looks right, run the same form again with the same three fields, this time with **dry run** off. It opens a one-file pull request. Read the diff (it should be the `owner_exceptions` block only).
3. Merge that pull request yourself. No agent should open or merge it for you.

## Undo (rollback)

- Preferred: on the merged pull request, tap **Revert**, then merge the revert yourself.
- Or make a one-line edit that sets both `expires_on` and `trial_end` to today (registration stops the same day; CI fails the next day) or to yesterday (CI fails immediately).

Either way, R0 may not register on the next start, and a removed or expired entry fails the registration check.

## Owner-side settings this form cannot flip

This guide and the workflow do **not** change repository settings.

- `/.github/` is code-owner protected, so the pull request that adds the form itself needs the owner's review.
- Actions opening a pull request may need the owner setting **Allow GitHub Actions to create and approve pull requests** (under the repository's Actions workflow permissions). If the real run cannot open the PR, that setting is the likely gap; turn it on only if you want this form to open the PR, or else run the dry run and open the one-file PR by hand from the exact file in the summary.
- A pull request opened with the default `GITHUB_TOKEN` may not show the usual `test` check until you close and reopen it, or push an empty commit with your account. The form already ran the checker and pasted the exact file. After you merge, CI on `main` still runs.
