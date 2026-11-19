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
   **Correction (re-check 3):** at `677082d` any restart gap of 60 s or more
   was treated as sleep, even with no sleep and a fresh push (Bedrock
   GAP-SWEEP: 61 s, 2 min and 10 min gaps said "no current reading"). Fixed in
   this follow-up; see below.
4. The enrollment scan fails CI on alias imports, a mapping table in a
   variable, a local SOURCE_ID near-miss, a near-miss default argument,
   `__dict__` / `__getattribute__` / `eval` / `exec`, and a new file under
   `src/guppi/kernel/`. **Correction (re-check 3):** at `677082d` it listed
   shapes rather than failing closed, and four more shapes inside
   `adapter.py` passed (power key in a variable, a `**{}` unpack,
   `dict([...])`, a near-miss SOURCE_ID inside `if True:`), plus two
   `tools/` shapes (`vars` + `join`, `__import__` + `vars`). Fixed in this
   follow-up; see below.

Also in that head: `since` is the time of the change (spec 4.1);
`python -m guppi.r0 erase-trial` (after K2) and `r0 stop`; the withheld runner
executes cases from an explicit path; synthetic fixtures use Fixture Agent;
production code no longer moves the injected test clock; MF1, MF2 and MF4
claims in `R0-PR3-RESULTS.md` were corrected.

Spec K2 does not allow a stop time on the stopped answer, so none was added.

## Mutation pass (against `677082d`)

`python tools/r0_pr3_mutation.py /workspace/guppi-r0-pr3` (positional REPO path,
6 workers, each job under `unshare -rn` with loopback raised). Module-level
string and bool constants were mutated. Scratch lived under
`/workspace/guppi-lead/work/r0-pr3-fix2-mut/`.

- raw: 801 candidates, 87 noops, 714 jobs; killed 600, survived 114, timeout 0
  (600/714 = 84.03%)
- unique: 702; killed 594, survived 108, timeout 0 (594/702 = 84.62%)
- Unique is 0.38 points short of 85% (three unique kills). Both figures are
  reported honestly; unique counting hides 6 raw survivors.
- Bedrock's three rejected exclusions are killed:
  `_purge_expired:bool:319:And`, `_persist_samples:del-stmt:175:Expr`,
  `_aware:bool:72:And` (line numbers shifted after the re-check 2 edits).
- 108 unique survivors are classified in the pack's mutation report: 4 module
  docstrings, 13 other module string constants, 43 module assignment
  deletions, and 48 function-level residuals. None of those 108 were dropped
  from the denominator.

## Tests and CI

- Focused `tests/device_intelligence/r0` + `test_m1_blockers.py` at `bd87ee1`,
  offline under `unshare -rn` with loopback raised: **753 passed**. `pyflakes`
  on the touched r0, scan, and tools files: clean. `agentops ci-check` at
  `677082d`: ok; kernel diff: none.
- CI `test` at the #33 merge head `677082d`: run
  [44441053954](https://github.com/bnjmnsmith6/guppi/actions/runs/44441053954)
  succeeded.
- CI `test` for this follow-up PR (head `bd87ee1` plus later commits): see the
  PR checks.

## Re-check 3 fixes (fix round 3)

Source (read-only, not in this repo): `/workspace/pbca/guppi-r0-pr3-fix2/RND/recheck3.md`
(sha256 `971e227f57eea97c8e72fec61c89ebdc8f58c5e1e376a544880e3c29df03e127`).
Each fix has a red test commit first. The red commits failed locally under
`unshare -rn`; in CI the blocker 1 red commit (`86ce024`) and its fix
(`cef11fe`) stopped at pyflakes (an unused `pytest` import, used from
`5247921` on), so their CI red is lint, not the tests.

| Item | Red | Fix | Tests |
|---|---|---|---|
| B1 erase-trial stops a running adapter | `86ce024` | `cef11fe` | `test_r0_adapter_recheck3.py` (7: same instance, no answer in between, marker outside the folder, restart, receiver-recreated folder, folder deleted, DB swapped) |
| B2 no false sleep after a restart gap of 61 s or more | `5247921`, `1df1e74` | `9a2b231` | `test_r0_adapter_recheck3.py` (gaps 30/59/61/120/600 s on both paths, real 9 min sleep, reboot with unknown monotonic) |
| B3 an outage row resets "since" | `cefbd42` | `d4b69da` | `test_r0_adapter_recheck3.py` (unavailable, unknown, none, null) |
| B4 the registration scan fails closed | `3113029` | `81cac35` | `test_r0_adapter_recheck3.py` (r3a-r3d, the two tools/ shapes, more) |
| Erase record after the deletes; failure line | `78a1162` | `45102a7` | `test_r0_adapter_recheck3_nb.py` |
| Adapter erase lines in `~/guppi-r0/erasures.log` | `78a1162` | `a79bd39` | same |
| Erase with no gate entry and trial-end.json missing or corrupt | `78a1162` | `a79bd39` | same |
| Recorded trial end only moves earlier | `78a1162` | `a79bd39` | same; decision log `9af1fd5` |
| "since" older than the 48 h window says "since at least" | `78a1162` | `a79bd39` | same |

What changed, in plain terms:

1. **Erase stops a running adapter for good.** `r0 erase-trial` writes a
   persistent `<trial>.ERASED` marker next to the trial folder, outside what
   it deletes, before deleting anything. If the marker cannot be written,
   nothing is deleted. The adapter checks the marker, and that the folder and
   kernel DB are the same files it opened, before every read and write; if
   not, it closes the kernel and answers "R0 is stopped; trial data erased; no
   current reading". Writes never create the trial folder. Removing the
   marker is an owner action.
2. **Restart sleep.** Samples save the monotonic clock with the wall clock.
   Across a restart on the same boot, sleep = wall gap minus monotonic gap, so
   a long time not running is not sleep. After a reboot (monotonic unknown or
   lower), a push younger than 60 s is shown; older pushes are not.
   ASSUMPTION: monotonic is shared by processes on one boot.
3. **"since" across an outage.** An unavailable, unknown or null row resets
   the change time.
4. **Fail-closed scan.** In `adapter.py`, SOURCE_ID, RESOURCE, PROPERTY,
   SourceMapping and TargetSpec must come from the plain import and are never
   rebound in any block; a SourceMapping takes one literal table with literal
   2-tuple keys (no `**`, `*`, `dict()`, `getattr`, `vars`, `join`).
   Repo-wide, `vars`, `globals`, `locals`, `__import__`, `importlib`,
   `builtins` and `compile` fail outside a short allow-list, and `''.join` of
   constants counts as a spelled name. Two older scan tests in
   `test_r0_enrollment_scan.py` now plant the import form, since a
   module-level SOURCE_ID literal is rejected by the new rule first.
5. **Non-blockers.** The erase record is written after the deletes with what
   was removed; a failed delete writes an `erase_failed` counts line and keeps
   the marker. The adapter writes erase lines to `~/guppi-r0/erasures.log`
   (spec 316), and the r0 tests use a test HOME. With the gate entry gone and
   `trial-end.json` missing or corrupt while adapter data exists, the trial+7
   erase runs at once (fail toward erasing). A later gate entry never moves the
   recorded trial end later; an earlier one moves it earlier (GUPPI Lead's
   call under Ben's 19:44 CT delegation; see `R0-DECISION-LOG.md`). When the
   change time is the oldest kept row and the adapter had seen an older receipt
   (so rows were purged by the 48 h window), "since" says "since at least
   <time>": the true change may be older. Stated limit: rows purged before the
   adapter first read the inbox cannot be seen, so that case still shows the
   oldest kept row without "at least".

**Still not claimed:** the receiver side of "erase-trial while the receiver is
up" (it can recreate the folder for its counts log; the adapter now ignores a
recreated folder because of the marker), the UTC/Chicago check, the flaky
receiver serve test and MF8 single-sourcing stay with #31 or later. No receiver
file was edited here. The tools/ allow-list does not cover every dynamic
lookup Python allows; CODEOWNERS review still applies.

### Mutation pass (fix round 3)

The mutator fix in `0099246` (Bedrock re-check 3): a replaced top-level
statement used to be thrown away, so 43 module "del-stmt survivors" at
`677082d` were the unchanged original; and the noop check compared unparsed
text with the source, which never matched. Now the replacement is applied and
an AST-identical mutant is a noop. The same commit adds `erase.py` and the two
re-check 3 test files to the run, so the denominator changed from `677082d`.

Both mutators were run on the same source (`a805712`, product src equal to
`0099246`), 6 workers, each job under `unshare -rn`:

| Mutator | unique killed/total | raw killed/jobs |
|---|---:|---:|
| fixed (`0099246`) | 778/889 = **87.51%** | 787/904 = 87.06% |
| old (fix reverted, same targets and tests) | 733/889 = 82.45% | 742/904 = 82.08% |
| for reference: `677082d`, old mutator, old targets | 594/702 = 84.62% | 600/714 = 84.03% |

Before the test-only pins in `a805712`, the fixed mutator gave 764/889
(85.94%) unique and 771/904 (85.29%) raw at `0099246`. The old mutator's 45
module del-stmt survivors are all unchanged originals; the fixed mutator has
none. 111 unique survivors remain, none dropped from the denominator: 17
module strings, and residuals in redundant defenses (`_gone`/`_halt`
identity checks behind the erase marker), display helpers, `restart_wake`'s
`>=` on equal monotonic, and `erase_trial`'s symlink branch (also refused by
the not-a-directory check).

## Pack

`/workspace/pbca/guppi-r0-pr3-fix2/INPUT/` — bundle, the diff from `e7216c8`,
test counts, the CI link, the mutation report and raw output, and SHA256SUMS.

## Left for #31

- The receiver's UTC-vs-Chicago midnight mismatch (receiver UTC, adapter
  Chicago). Some matching #31 work (KILL still erases; a mid-run
  `REPLAY_SECOND_EPOCH` counts line) has already landed on
  `agent/r0-tv-receiver` and is in this branch via the merge of `76559d1`.
