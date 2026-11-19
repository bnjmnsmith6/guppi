# R0-PR3b results: adapter fixes from Bedrock re-check 2

Advisory documentation only. Not approval. Not authorization for live use.
The frozen evidence kernel and the live enrollment gate were not edited.

## Why this follow-up exists

PR #33 (head `677082d`) was merged into its stacked base `agent/r0-tv-receiver`
at `76559d1` on 2026-11-18 at 8:01 PM CT America/Chicago, **before** Bedrock's
re-check 2 criteria were met. The merge was not to `main`.

This follow-up records that fact, keeps the remaining re-check 2 work (mutation
pass, the fix2 pack, and any leftover fixes) on `agent/r0-tv-adapter`, and does
not reverse or revert the merge.

Re-check sources (read-only, not in this repo):

- `/workspace/pbca/guppi-r0-pr3-fix/RND/recheck.md` (sha256 `9ea19c824d8e25044c84c3e8a3610d23b6e890015e4b9f3de5b2700855e686f8`)
- `/workspace/pbca/guppi-r0-pr3-fix/RND/recheck-errata.md` (sha256 `30b346b646017c371686d7ef7da5ad14984d051a9167a4097668e5ecfdc47254`)

## What already landed in the #33 merge (`677082d`)

The four blockers from re-check 2, plus the cheap non-blocking items, were in
the merged head:

1. A running adapter ingests pending inbox rows on every `answer()`.
2. The trial+7 erase always runs: after KILL, and when the gate entry is
   expired, removed or closed, or the gate file is missing. Adapter-owned files
   are unlinked outside the receiver lock; the inbox is finished once the lock
   is released. Receipts are pruned to 48 h; `clock-samples.json` is purged.
3. Samples are loaded before they are written, so a 9-minute sleep is detected
   on the `answer()` path across a restart. A 30-second gap on the `start()`
   path is not sleep (same 60 s threshold as the in-process detector).
4. The enrollment scan is an allow-list and fails CI on alias imports, a
   mapping table in a variable, a local SOURCE_ID near-miss, a near-miss
   default argument, `__dict__` / `__getattribute__` / `eval` / `exec`, and a
   new file under `src/guppi/kernel/`.

Also in that head: `since` is the time of the change (spec 4.1);
`python -m guppi.r0 erase-trial` (after K2) and `r0 stop`; the withheld runner
executes cases from an explicit path; synthetic fixtures use Fixture Agent;
production code no longer moves the injected test clock; MF1, MF2 and MF4
claims in `R0-PR3-RESULTS.md` were corrected.

Spec K2 does not allow a stop time on the stopped answer, so none was added.

## Still in this follow-up

- A new mutation pass (unique and raw counts, including module-constant
  mutation) using Bedrock's corrected exclusions: `_purge_expired:bool:253:And`,
  `_persist_samples:del-stmt:163` and `_aware:bool:68` are not equivalent and
  already have kill pins. The pass was started against `677082d` and will be
  reported here when it finishes.
- The fix2 pack at `/workspace/pbca/guppi-r0-pr3-fix2/INPUT/` (bundle, diff from
  `e7216c8`, test counts, CI link, mutation report and raw output, SHA256SUMS).

## Left for #31

- The receiver's UTC-vs-Chicago midnight mismatch (receiver UTC, adapter
  Chicago). Some matching #31 work (KILL still erases; a mid-run
  `REPLAY_SECOND_EPOCH` counts line) has already landed on
  `agent/r0-tv-receiver` and is in this branch via the merge of `76559d1`.
