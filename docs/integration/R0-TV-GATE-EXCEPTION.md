# R0 gate exception — phone guide

**No pre-written sentence is provided to paste.** The owner's exception is recorded in `docs/integration/di-enrollment-gate.json` in his own words, dated, with their cited source. This note is not authorization, and it authorizes nothing live.

After PR #30 merges, the checker runs in CI against the live gate file and the real America/Chicago date. A green check on a later exception PR means something only because that checker is on `main`. Until then, do not treat a green `test` check as proof that the entry is valid.

**Path A or nothing.** The only way an entry is recorded is Path A: an agent opens a one-file pull request that quotes the owner's words verbatim with their cited source, and only the owner approves and merges it. Path A is a separate owner decision in its own PR (#32). Until the owner approves and merges that PR, no entry is recorded by anyone. There is no owner-opened route, for the entry or for its removal: if the owner opened (or pushed to) the entry, removal or revert pull request himself, the ruleset's approval requirement would make `guppi-grokbot` the only possible approver, or the pull request could not merge at all.

Do not hand-edit the JSON from scratch on your phone.

## What your own words must mention

Write the sentence yourself. It has to mention all of the following. Do not paste a draft written by an agent.

- one non-DI source
- the exact source id `r0.ha_tv_readonly`
- property `media_state` only
- no consumer
- a separate kernel database
- that it ends on the trial end date

Use printable ASCII only: plain letters, digits and punctuation. The checker refuses hidden characters (zero-width spaces, soft hyphens, byte-order marks), look-alike characters (a fullwidth dot), accented letters, emoji and curly quotes. If your message has any of these, the agent does not edit your words; it asks you to re-send them in plain text. The checker also refuses any entity or object id (for example a `domain.object` id or a bare `snake_case` name). The only `snake_case` terms allowed are the ones listed above and the field names (`trial_end`, `recorded_on`, `expires_on`).

## Where your words came from (`owner_words_source`)

Every entry carries a required `owner_words_source` in exactly one of two forms (24-hour time, America/Chicago): `Ben, directly in <channel>, YYYY-MM-DD HH:MM CT` or `Ben's words relayed by <agent>, YYYY-MM-DD HH:MM CT`, for example `Ben, directly in GUPPI Lead's chat, 2026-11-18 13:45 CT`. Nothing before `Ben` or after `CT`; the channel or agent must not say directly, relayed, not or never. Its date is `recorded_on` or the day before (an older quote is refused, so a fresh one is needed). It is plain ASCII with no IP address, entity id or secret.

## Dates

Dates are `YYYY-MM-DD` in America/Chicago. `recorded_on` is the day the entry is recorded (not later than that day's America/Chicago date). `trial_end` is the trial end (default: 14 days after the first live session, choice C6). `expires_on` must equal `trial_end`.

A 45-day cap after `recorded_on` is an unsourced typo guard, not a trial length and not in the spec. The 14-day trial plus your own setup lead time is your choice, not decided here. A second trial needs a new owner entry.

Do not put a secret, a real entity id, an IP address, a home address, or a machine name in the words or in the file. Leave `"status": "open"`. An entry is rejected if the gate status is not `"open"`. This exception is not the kernel-roots decision.

The kernel database path recorded in the entry is exactly `~/guppi-r0/trial-<START_DATE>/r0-kernel.sqlite` (a path under the trial folder, not a bare file name). The real start date is only used on the Mac.

## How the entry is recorded (Path A only)

Order matters:

1. No entry pull request opens until after CODEOWNERS is on main with the gate file listed, that is, after PR #32 merges. (`.github/CODEOWNERS` itself has been on `main` since 42ec07b (PR #16 merge, 2026-11-14 12:04 PM CT); PR #32 adds the gate file, the checker, the spec and this guide to it.) Only then does the code-owner review cover the entry.
2. Tell GUPPI Lead your own words, the two dates (`recorded_on` and `trial_end`), and nothing else. The agent records where the words came from in `owner_words_source`.
3. An agent opens a one-file pull request that changes only the gate file, quotes your words verbatim, and cites their source. It builds the file with `python3 tools/r0_gate_exception.py render --gate docs/integration/di-enrollment-gate.json --owner-words "…" --owner-words-source "…" --recorded-on YYYY-MM-DD --trial-end YYYY-MM-DD`, which prints the exact resulting file and writes nothing.
4. You read the one-file diff, check the words are yours, wait for the `test` check, then approve and merge it.

**Never push to the entry branch, and never open the entry pull request yourself.** On the GitHub phone app, never tap Update branch, Commit suggestion, Resolve conflicts or the pencil Edit on an entry or removal pull request: each one is a push from you, the same trap; ask the agent instead. ASSUMPTION: GitHub behaviour, not tested. A push from you would count as the latest push, so the ruleset would need someone else (`guppi-grokbot`) to approve it. An agent never merges. That is GUPPI Lead's standing rule, not a GitHub setting (see PR #32 for the honest merge rule).

A read-only dry-run workflow lives at `docs/integration/r0-gate-exception-readonly.workflow.yml` as optional docs. This pull request does not install it under `.github/workflows/`. If you copy it there yourself, it only previews the exact file and writes nothing. It is a preview, not a way to open the entry. There is no write form in this repository, and this pull request does not change Actions settings.

**A merged entry pull request is not the setup yes and not the first-live-session yes.** Those are separate sign-offs in the runbook. The entry only lets R0 register its source once R0 code is on `main`. R0-PR3's runtime checks `expires_on` itself; it does not rely on CI alone.

## When the entry expires

After `expires_on` (America/Chicago), the `test` check goes red on main and on every pull request, not only R0 ones, until a removal pull request lands. Plan the removal before the trial ends.

## Undo (rollback)

Undo is two fields, not one line. `expires_on` and `trial_end` must stay equal.

- Preferred: ask an agent to open the removal or revert pull request (it removes the entry, or sets the two dates below). You read it, approve and merge it. You do not use the Revert button and you do not push to it: that button would make you the author and last pusher, the same trap as opening the entry yourself.
- Or the agent's pull request sets both `expires_on` and `trial_end` to the same date:
  - Same-day undo on the recording day (both fields set to `recorded_on`) turns CI red immediately, because expiry must be after `recorded_on`.
  - Both fields set to yesterday: CI fails immediately.
  - Both fields set to today when `recorded_on` is earlier: valid today, CI fails tomorrow.

A removed entry is valid (no exception). An expired or same-day-as-recorded entry fails CI.

## What this pull request does not change

This guide does **not** change repository settings, install a workflow, or write the entry.

- The write/open-PR form is not shipped.
- The `guppi-grokbot` token has no `workflow` scope, and Everyday F8 plus the existing workflow safety test would block a write form anyway. Neither is worked around here.
- Actions opening a pull request may need **Allow GitHub Actions to create and approve pull requests**. Path A does not need that setting. Keep it off.
- `/.github/` is code-owner protected.
