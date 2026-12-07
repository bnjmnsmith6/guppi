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

## Re-check 4 fixes (fix round 4)

Source (read-only, not in this repo): `/workspace/pbca/guppi-r0-pr3-fix3/RND/recheck4.md`
(sha256 `6ea226c5db4dd9e5528e0e74c422c05a6bcf78425be88c1effef6e835c8ab6ec`) and
`recheck4-errata.md` (sha256 `7d361b78e9dc9a7ed5ca5d6f5cc9867e319aebc9d4c302045f9e0bbab90a2818`).
Red tests first. Every red test fails on behaviour (a missing refusal, a reading
shown, or a shape passing the scan), not on a missing name. Evidence is in
`red/08-red-first-check.txt` (copied into the fix4 pack). Locally, under
`unshare -rn` with lo up:

- `1773f59` (all re-check 4 reds together): 37 failed, 4 passed. Failure
  reasons: 25 DID NOT RAISE AdapterRefused, 2 DID NOT RAISE TrialExpired,
  1 start on a symlinked trial path was not refused, 1 Explanation(...),
  1 empty list, and 7 "passed the scan" (planted propose/approve and two
  static shapes).
- `2f4f714` (B1, B4 runtime/reserve, and D3 fixed; scan leftovers still red):
  8 failed, 33 passed, all 8 "passed the scan".
- `a198f72` (scan reserves propose/approve): 41 passed.
- `5dadf1c` (red for Bedrock's 9 shapes as uncalled helpers): 8 failed, 44
  passed (r4a–r4g and r4i passed the scan at `b569fa6`; r4h already failed it).
- `b78574e` (scan flags the remaining shapes): 52 passed.
- Mid-scan pins at `b569fa6`, run against the `a4d014c` source: 1 failed, 1
  passed. The failure is `sqlite3.OperationalError: no such table: ledger`
  raised to the caller instead of GONE. The fix was already in `2f4f714`;
  this pin was written after it.

In CI, the `1773f59` run (https://github.com/bnjmnsmith6/guppi/actions/runs/44466005160)
stopped at pyflakes because of an unused `json` import, removed in `2f4f714`.
So that CI red is lint, not the tests. The `3343197` run
(https://github.com/bnjmnsmith6/guppi/actions/runs/44466698743) failed only
because `tests/device_intelligence/r0/test_r0_receiver_loopback_util.py`
(from the #31 base) skipped on CI; the base fixed that at `e4cca3d`, which
is merged into this branch at 4d1e854.

| Item | Red | Fix | Tests |
|---|---|---|---|
| B1: a symlinked trial path fails closed | `1773f59` | `2f4f714` | `test_r0_adapter_recheck4.py`: start on a symlink refused, with no DB opened; Bedrock's SYMLINK-TRIAL (stop and erase the real folder, then the same instance never answers); answer without start; a symlinked folder under `~/guppi-r0`; a symlink swapped in after start; `_identity()` None at kernel open and after it |
| B4: runtime guard over the kernel ledger, plus reserved governance writes | `1773f59` | `2f4f714` | each of Bedrock's 9 shapes run for real, both around the wrapper (through the class, so the guard refuses at the next answer and on restart) and through the adapter's kernel (refused at the call, nothing reaches the ledger); each reserved method refuses; a media-only revision 2 that the kernel itself would approve is still refused |
| B4 static side: propose/approve reserved in the scan | `1773f59` | `a198f72` | planted propose/approve calls in src/, tools/ and a second call inside adapter.py fail the scan |
| B4 static leftovers: Bedrock's 9 shapes as uncalled helpers | `5dadf1c` (8 of 9 passed the scan at `b569fa6`) | `b78574e` | all 9 now fail the scan |
| D3: deleting trial-end.json never extends retention | `1773f59` | `2f4f714` | deleted, or corrupt, then a later gate entry: the trial still erases on the original date |
| An sqlite error from an erase mid-scan answers GONE | (pin `b569fa6`; fails on behaviour against the `a4d014c` source) | `2f4f714` | other sqlite errors still raise |

What changed, in plain terms:

1. **B1 — symlinked trial path.** The adapter refuses at start and before every
   answer if the trial path is a symlink, or if any folder between
   `~/guppi-r0` and the trial path is one. This matches erase-trial. It also
   fails closed if it cannot identify the folder or the kernel DB
   (`_identity()` is None), whether at kernel open or at any later check. The
   old check skipped the identity test whenever `_opened` was None. The erase
   marker and KILL are now also checked at the real path. A symlinked
   `~/guppi-r0` itself is not refused: the marker sits next to the trial folder
   and is found either way.
2. **B4 — runtime guard.** The guard reads the kernel's own read-only ledger view
   (`EvidenceKernel.events`), with no raw SQL and no kernel change. It runs at
   kernel open (before anything is written to an existing ledger, and again
   after registration), before each ingest, before each answer, and after any
   reserved call. It refuses unless every registered source is SOURCE_ID,
   every registered resource is tv_media, and every proposed mapping (not just
   the approved ones) targets only (tv_media, media_state). A refusal closes
   the kernel and refuses for the rest of that instance. A restart on the same
   DB refuses at open.
3. **B4 — reserved governance writes.** `_ensure_registered` makes the one exact
   registration through `_register_exact`. It then replaces `propose_mapping`,
   `approve_mapping`, `register_source`, `register_resource` and
   `revoke_mapping` on that kernel instance with a refusal that fails the
   adapter closed. Calling the kernel class directly gets around this instance
   wrapper (Python has no private methods), but the guard then catches the
   result before the next ingest or answer. The frozen kernel files are
   unchanged.
4. **B4 — scan.** `propose_mapping` and `approve_mapping` are reserved names. In
   adapter.py they are allowed only inside `_ensure_registered` and
   `_register_exact`, and such a hit is never waived. Repo-wide, the scan now
   also flags: `getmembers`, `__replace__`, `__setattr__` (outside the two
   frozen-dataclass files that already use it), `getattr`, `setattr` or `chr`
   passed as a value, `type(x)(...)`, and `replace(..., targets=...)` or
   `replace(..., **...)`. Dynamic-lookup hits inside adapter.py are no longer
   waived. The scan still can't catch every shape; the runtime guard is the
   control that matters.
5. **D3.** The recorded trial end is also written to
   `<trial>.trial-end.json`, next to the trial folder (a date only), and the
   earliest readable copy wins. Deleting or corrupting `trial-end.json` and
   then adding a later gate entry no longer extends retention. A missing or
   stale copy is rewritten with the earliest date. The re-check 3 rule is
   unchanged: with no gate entry, and `trial-end.json` unreadable while
   adapter data exists, the erase runs at once.
6. **Mid-scan erase.** An sqlite error during an answer returns GONE if the
   trial was erased, and otherwise raises.

**Known limits (not fixed here):**
- The MID-WRITE race. An erase landing between `_folder_ok()` and a write can
  recreate the folder with one file, because `inbox._atomic_write` creates
  parent folders. That is receiver code (#31), and the answers stay GONE.
- The MID-EXPLAIN race: one answer that is already in flight can show the
  reading.
- A clock stepped back by about the length of a sleep can hide that sleep.
- The wording "since time unknown".
- `erase.py`'s `.ERASED` suffix is not pinned.
- `<trial>.trial-end.json` is left in place after erase-trial, as the marker
  is. To reuse a trial path, the owner removes both.
- The guard can't stop code from calling the kernel class directly; it stops
  that code's result from being used.
- WH-05 (Ben's call) and WH-14 part d (sender lint, #29/#34) are outside #35.

### Mutation pass (fix round 4)

> **RETRACTED (fix round 5, 2026-11-19).** The "0 survivors / 1036 killed"
> result below is **not true**. Bedrock's re-check 5 showed it was an artifact
> of a harness race: the 6 workers shared one pytest basetemp and deleted each
> other's tmp folders, so tests errored with `FileNotFoundError` and exit 1 was
> counted as a kill; the 17 exit-2 jobs were import-time (global) kills, and the
> exception_check AST-equality pin fails on any edit. We reproduced the race
> (37 mutants that survive one at a time: 25 "killed" by the old harness in a
> 6-worker pool, 0 by the fixed one). The honest numbers are in "Re-check 5
> fixes (fix round 5)" below. The text is kept unedited for the record.

Official run at `4d1e854` (12:38–12:50 AM CT America/Chicago), after merging
`agent/r0-tv-receiver` at `e4cca3d`. Adapter mutation targets are identical to
`b78574e`. 6 workers, each job under `unshare -rn` (the parent is not). Fixed
mutator (top-level replacement applied; AST-identical = noop). Survivors: none.

- unique-by-label (file + mutator label; what `tools/r0_pr3_mutation.py` prints
  as "unique"): **1017/1017 killed**, 0 survived, 0 timeout
- unique-by-source (distinct sha256 of the mutated file contents; a source
  counts as killed if any raw copy of it was killed): **1031/1031 killed**, 0
  survived, 0 timeout
- raw: 1163 candidates, 127 noops, 1036 jobs; **killed 1036**, survived 0,
  timeout 0 (1019 exit 1, 17 exit 2 — the exit-2 jobs are import-time kills)

Unique-by-label collapses 19 raw jobs that share a label with another job
(1036 − 1017). Unique-by-source collapses 5 raw jobs that produce the same
mutated file as another job (1036 − 1031). A first run at this head that set
`PYTHONNOUSERSITE=1` is discarded: the mutator uses `/usr/bin/python3`, whose
pytest lives in the user site, so every job exited 1 on a missing pytest
(false kills). The official run did not set that variable, took ~12 minutes,
and the raw (file, index, label, status, code) rows match the `b78574e` run,
including the 17 exit-2 import kills.

Local full suite at `4d1e854`, under `unshare -rn` with lo up, venv pytest
9.1.1: **4225 passed** in 542.43s, 0 failed, 0 skipped. CI `test` on the same
commit: **4225 passed** in 617.95s, success,
https://github.com/bnjmnsmith6/guppi/actions/runs/44471905519 (started 2026-11-19
12:24:16 AM CT America/Chicago, completed 12:34:51 AM CT). pyflakes clean
(`src tests tools`). agentops validate ok. ci-check against `e4cca3d`: ok; 27
commit(s); kernel diff: none (oracle-change warning on the same 4 existing
test files as in fix round 3).

## Re-check 5 fixes (fix round 5)

Source (read-only, not in this repo): `/workspace/pbca/guppi-r0-pr3-fix4/RND/recheck5.md`
(sha256 `b50967c76e5b89b302b720931f1d4b520f8814231f66a025ec5ebb2216660366`).
Advisory only. This section retracts the fix-round-4 claim of 1036/1036 killed
and 0 survivors. Red tests first. Every product red fails on behaviour (a
missing refusal, or a reading shown), not on a missing name. Evidence is in
the fix5 pack (`08-red-first-check.txt`, `09-harness-repro.txt`).

### Mutation harness (blocker in the scores, not in the product)

Bedrock's re-check 5 did not support the 0-survivor score. The 6 workers
shared one pytest basetemp and deleted each other's tmp folders, so
`FileNotFoundError` and other errors were counted as kills. Of 36 sampled
fix-round-4 "survivors", 35 still survived when run one at a time. The 17
exit-2 jobs were import-time (global) kills, and `exception_check.py`'s
AST-equality pin fails on any edit of that file. Bedrock's honest sample on
40 of 1036 jobs was 29/40 = 72.5% with global kills counted as survivors
(33/40 = 82.5% counting true survivors only), inferring about 180 surviving
jobs overall (range ~90–330). None of 15 probed survivors hid a product
blocker across 22 blocker probes.

`5ce0d79` fixes the harness: each worker gets its own `--basetemp` under that
worker's copy and the tool deletes it after the job; a job is killed only
when pytest exits 1 with at least one real `FAILED` test that is not a
global check; exit 2, errors-only, tmp-folder `FileNotFoundError`, and
AST-pin-only failures are reported as global/invalid; timeouts are reported
separately. Unique counts are published by label and by source as well as
raw. The honest score counts global, invalid and timeout as survivors.
Seven unit tests in `tests/device_intelligence/r0/test_r0_mutation_harness.py`
pin that classification.

**Repro** (same 37 mutants that survive one at a time against the `058c07d`
sources, under `unshare -rn` with lo up):

- Serial, fixed harness: 37 survived, 1 of 38 selected jobs killed (a
  labelled noop already excluded from the 37), 0 global, 0 timeout.
- Fixed harness, 6-worker pool: **0 killed, 37 survived**, 0 global, 0 timeout.
- Old harness (the `_init_worker` / `_run_job` from `058c07d`), 6-worker
  pool, `PYTEST_ADDOPTS=-o tmp_path_retention_policy=none` as in the fix4
  pack: **25 "killed", 12 survived**. Those 25 are false kills from the
  shared-basetemp race. The fixed harness keeps all 37 as survivors.

### Product should-fixes (Bedrock's non-blocking residuals)

Locally, under `unshare -rn` with lo up:

- `1b49316` (red): 10 failed, 2 passed, all on behaviour. Five cases
  (delete, rewrite, or corrupt both trial-end records, then a later gate
  entry; the same delete before the end; rewrite while running) failed
  with `DID NOT RAISE` `TrialExpired` or `AdapterRefused`. Five symlink
  cases (`~/guppi-r0` itself a symlink, including when the trial is
  elsewhere; a symlinked parent or grandparent outside `~/guppi-r0`; a
  parent swapped in after start) failed with `DID NOT RAISE AdapterRefused`
  or by showing a reading.
- `5840f52` (fix) plus the later pins: the re-check 5 tests pass.
- `247e567`: pins for the append-only ledger (append once, other trials
  ignored, earliest wins, a symlinked ledger is never followed), the
  no-record refusal, and the in-memory earliest end. Mutation also runs
  the re-check 5 tests.
- `73efff1`: behavioural tests for named re-check 5 survivors in the
  safety checks (`_identity` None when the kernel DB or trial path is the
  wrong kind of file, `_halt` / `close` actually close the kernel, no
  write into a folder recreated after erase+mkdir, the documented
  `<trial>.ERASED` marker). Written red against each named mutant first.

| Item | Red | Fix | Tests |
|---|---|---|---|
| Both trial-end records deleted, rewritten or corrupted, then a later gate entry, must not extend retention; if no end is on record while trial data exists, refuse rather than adopt the gate date | `1b49316` | `5840f52` | `test_r0_adapter_recheck5.py`: delete/rewrite/corrupt both records; delete before the end; rewrite while running; a later ledger line for this trial wins over both files; every record gone refuses and never adopts the gate date; a running instance keeps the earliest end it saw |
| `~/guppi-r0` itself a symlink, or a trial parent that resolves through a symlink, is refused | `1b49316` | `5840f52` | start refused when the trial root is a symlink, including when the trial is elsewhere; a symlinked parent or grandparent outside the trial root; a parent swapped in after start stops the next answer |
| Append-only `~/guppi-r0/trial-ends.log` and in-memory earliest end | (pins `247e567`) | `5840f52` | first start appends once; lines for another trial are ignored; an earlier ledger line wins; a symlinked ledger is never followed |
| Harness: per-worker basetemp; only a real FAILED test is a kill; global/invalid classified | — | `5ce0d79` | `test_r0_mutation_harness.py` (7 tests) |
| Named safety-check survivors get behavioural tests | red against the mutants before `73efff1` | `73efff1` | `test_r0_adapter_recheck5_mut.py` |

What changed, in plain terms:

1. **Retention ledger.** The recorded trial end is also appended to
   `~/guppi-r0/trial-ends.log` (one JSON line per end, keyed by the trial's
   real path, mode 0600, never followed through a symlink). Each running
   instance remembers the earliest end it has seen. The earliest of
   `trial-end.json`, `<trial>.trial-end.json`, the ledger, and that memory
   wins. Deleting, corrupting or rewriting **both** trial-end files and then
   adding a later gate entry no longer extends retention. If no end is on
   record anywhere while adapter data exists and a gate entry is present,
   the adapter refuses ("trial data exists but no trial end is on record")
   instead of adopting the gate's date. The end still only moves earlier.
2. **Symlinked trial root or parent.** The adapter refuses at start, and
   before every answer, if `~/guppi-r0` itself is a symlink or if the trial
   folder's parent resolves through a symlink (also for a trial outside
   `~/guppi-r0`).
3. **Honest mutation scores.** See the harness section above and the
   official run below.

**Known limit (new):** someone who rewrites both trial-end files **and**
the ledger consistently between runs can still move the end later. That
needs three deliberate edits in the owner's home folder. The earlier
known limits (MID-WRITE, MID-EXPLAIN, a clock step-back, "since time
unknown", the unpinned `.ERASED` suffix until `73efff1`, the guard not
stopping a direct kernel-class call) still apply, except that
`<trial>.ERASED` is now pinned.

`ef7354c` records the two product decisions in `R0-DECISION-LOG.md`
(GUPPI Lead under Ben's 19:44 CT delegation; Bedrock's re-check 5 is
advisory only). `7b1d481` merges `agent/r0-tv-receiver` at `282f451`
(#31 fix4: B1 folder-identity kill, honest mutation, RESULTS item 7
correction) into this branch. Both 2026-11-19 decision-log entries are
kept (the K2 attribution correction from #31, then the adapter ledger
entry).

### Mutation pass (fix round 5)

Official run at `ef7354c` (1:58–2:36 AM CT America/Chicago), with the
fixed harness, 6 workers, each job under `unshare -rn` (the parent is
not), each worker its own `--basetemp`. Adapter mutation targets
(`adapter.py`, `erase.py`, `currency.py`, `payload.py`,
`exception_check.py`) are the same at the later merge `7b1d481`.
Python: `/tmp/guppi-tools-venv/bin/python`. Started at head `ef7354c`.
Exit 0. The 1036/1036 / 0-survivor score from fix round 4 is not reused.

- unique-by-label (file + mutator label): **805 killed**, 158 survived,
  106 global/invalid, 0 timeout, of 1069; **honest score 805/1069 =
  75.30%** (global, invalid and timeout count as survivors)
- unique-by-source (distinct sha256 of the mutated file contents; a
  source counts as killed if any raw copy of it was killed): **814
  killed**, 163 survived, 107 global/invalid, 0 timeout, of 1084;
  **honest score 814/1084 = 75.09%**
- raw: 1224 candidates, 135 noops, 1089 jobs; **killed 818**, survived
  164, global/invalid 107, timeout 0; **honest score 818/1089 = 75.11%**

Raw global/invalid by reason: exit 2: 18 (import-time), only global
tests failed: 89 (the `exception_check` AST-equality pin and any other
global-only failure). No timeouts. These are not counted as kills.

By file (unique-by-label):

- adapter.py: 543 killed, 142 survived, 4 global/invalid, 0 timeout
- currency.py: 41 killed, 3 survived, 0 global/invalid, 0 timeout
- erase.py: 59 killed, 10 survived, 0 global/invalid, 0 timeout
- exception_check.py: 129 killed, 1 survived, 100 global/invalid, 0 timeout
- payload.py: 33 killed, 2 survived, 2 global/invalid, 0 timeout

The unique-by-label survivor list is in the pack
(`02-mutation-report.md` and `03-mutation-run.log`). This score is in
the same range as Bedrock's re-check 5 sample (about 73–83%). It is not
padded. A perfect 100% would have been a harness bug, as the retracted
fix-round-4 run was.

### Tests and CI (fix round 5)

Local full suite under `unshare -rn` with lo up, venv pytest 9.1.1:

- At `73efff1` (before the freeze tag was in this clone, and before the #31
  fix4 merge): **4255 passed**, 1 skipped (`tests/test_contract_stability.py`,
  freeze tag absent) in 538.15s. With the tag present that file is 25 tests.
- At `7b1d481` (freeze tag `evidence-kernel-freeze` present at `2c65b46`):
  **4281 passed**, 0 failed, 0 skipped, in 493.13s (0:08:13), 2:38–2:47 AM CT
  America/Chicago, exit 0.

CI `test` (workflow pins the freeze tag; any skip fails the job):

- At `73efff1`: **4281 passed** in 462.07s (0:07:42), success,
  https://github.com/bnjmnsmith6/guppi/actions/runs/44482429396
  (started 2026-11-19 1:48:17 AM CT America/Chicago, completed 1:56:29 AM CT).
  agentops ci-check: ok; 40 commit(s) from `e4cca3d`; kernel diff: none.
- At `7b1d481`: **4281 passed** in 523.13s (0:08:43), success,
  https://github.com/bnjmnsmith6/guppi/actions/runs/44489348376
  (started 2026-11-19 2:38:40 AM CT America/Chicago, completed 2:47:38 AM CT).
  agentops ci-check: ok; 36 commit(s) from `282f451`; kernel diff: none.

pyflakes at `7b1d481` (`src tests tools`, venv pyflakes 4.0.1): exit 0.
agentops validate (validator from main `af93d98`) at `7b1d481`: ok.
ci-check against `282f451` at `7b1d481`: ok; 35 commit(s); kernel diff: none
(oracle-change warning on the same 4 existing test files as in fix rounds 3
and 4). The pack-head docs commit is recorded in the pack's `06-ci.txt` once
its CI `test` run finishes.


## Re-check 6 fixes (test-only)

Source (read-only, not in this repo): `/workspace/pbca/guppi-r0-pr3-fix5/RND/recheck6.md`
(sha256 `2dd7f871fcc3838c37b3001fc8148f64627d51a8a3b9becab12e69906dec2445`).
Product code is **byte-identical** to the merge `7b1d481`. Only tests and docs
changed. Advisory only; this is not approval and does not authorize a merge
or real-world use.

| Item | Tests |
|---|---|
| **BL1** halt latch: after a reading, a bind-swap of a populated trial folder (or a mid-run kernel-DB delete) answers `GONE_ANSWER`, and two later answers still show no reading and never surface the swapped-in folder's data. Kills `_halt:del-stmt:199` (`self._halted = True` removed) and `_gone:if-false:208` | `test_r0_adapter_recheck6.py` (folder swap; mid-run DB delete) |
| **BL2** runtime guard, foreign resource: `EvidenceKernel.register_resource` (class method, around the instance wrapper) of a resource other than `tv_media` makes the next answer and a restart raise `AdapterRefused` with the pinned `GUARD_REFUSAL` text; no reading. Kills `guard_problem:bool:871:And` and `guard_problem:if-false:871` | same file |
| Pin the 17 surviving adapter.py module-level strings, including the six named stop/refusal texts (`GONE_ANSWER`, `ERASED_ANSWER`, `SYMLINK_REFUSAL`, `TRIAL_END_REFUSAL`, `GUARD_REFUSAL`, `IDENTITY_REFUSAL`), plus behavioural exact-text checks | same file |
| Each trial-end record layer alone (inside file, copy, ledger, or in-memory) still ends on the original date; a later gate entry does not extend retention | same file |

What changed, in plain terms: nothing in the product. The two blockers were
untested paths in code that already failed closed. The new tests pin that an
instance stays stopped after its folder is replaced or its kernel DB is
deleted, and that a foreign resource written through the kernel class is
refused on the next answer and on a restart.

Hand-applied mutants (no full mutation re-run; disk is tight), each under
`unshare -rn` with lo up, venv pytest, `PYTHONDONTWRITEBYTECODE=1`. A kill is
exit 1 with a real FAILED test. Product `adapter.py` was restored afterwards
(sha256 `fa8e57779f1c4e256f8b2cf171f69a1ef16359d374af8a1f51d45b9513492afc`,
identical to `7b1d481`).

| Mutant | Result |
|---|---|
| `_halt:del-stmt:199` | **killed** (exit 1): both BL1 tests FAILED; the third post-swap answer was a reading of the swapped-in `paused` state; the third post-delete answer was an explanation (`UNK_R0_NO_CURRENT`) rather than `GONE_ANSWER` |
| `_gone:if-false:208` | **killed** (exit 1): same two BL1 tests FAILED, same fail-open behaviour |
| `guard_problem:bool:871:And` | **killed** (exit 1): the BL2 test FAILED (`DID NOT RAISE AdapterRefused`) |
| `guard_problem:if-false:871` | **killed** (exit 1): the BL2 test FAILED (`DID NOT RAISE AdapterRefused`) |
| `<module>:mod-str:158` (`GONE_ANSWER`) | **killed** (exit 1): the exact-text pin and the folder-swap test FAILED |
| `<module>:mod-str:109` (`GUARD_REFUSAL`) | **killed** (exit 1): the exact-text pin and the BL2 test FAILED |
| `<module>:mod-str:108` (`TRIAL_END_REFUSAL`) | **killed** (exit 1): the exact-text pin and the trial-end refusal pin FAILED |

The official fix-round-5 mutation counts at `ef7354c` are unchanged (no
re-run). Relabel, not a recount: of the 100 `exception_check.py` jobs
previously listed as global/invalid, **88 are pin-only** (only the
AST-equality pin failed) and **12 are exit-2** (import-time). Bedrock's
re-check 6 classed these as **covered by pin + tools suite (88 pin-only, 12
exit-2)**, not as an untested global class. They still count as survivors in
the honest score (805/1069 = 75.30% unique-by-label). The official unique
table's "100 global/invalid" cell for `exception_check.py` is this class
under the older name.

`tools/r0_pr3_mutation.py` was **not** edited (it would have broken
byte-identical product/tools vs `7b1d481` and forced a full combined
recheck). Adding `test_r0_adapter_recheck6.py` to that tool's `PYTEST` list
is a follow-up.

### Known limits (re-check 6 residuals)

Recorded as limitations, no code change in this round:

1. **Rewriting all three trial-end records later, then a later gate entry,
   still extends retention.** If `trial-end.json`, `<trial>.trial-end.json`,
   and the matching `~/guppi-r0/trial-ends.log` line are all rewritten to a
   later date between runs, a later gate entry can move the end (Bedrock
   probe: a restart on 2026-12-10 then answers). This is the same class of
   limit already noted after re-check 5 (three deliberate edits in the
   owner's home folder), stated here in those exact terms.
2. **Deleting all three records while a gate entry is present refuses, but
   keeps the data past trial end + 7.** The adapter raises `AdapterRefused`
   (`TRIAL_END_REFUSAL`) and does not adopt the gate date, but
   `r0-kernel.sqlite` stays on disk. With no gate entry, the same state
   erases. Fail-closed for answers, not for retention.

### Follow-up items (no code in this round)

- `_ensure_registered` at L906/L907 (reserving `register_resource` and
  `revoke_mapping` on the instance). Unsetting the `register_resource`
  reservation is already caught by the runtime guard on the next answer
  (two layers, the reservation itself untested). The `revoke_mapping`
  reservation was not conclusively probed; a revoke removes capability and
  is not an escalation.
- `_require_live_entry` at L381/L382 raises `TypeError` instead of a clean
  `AdapterRefused` when the gate entry is gone mid-run. It still fails
  closed.
- Add `tests/device_intelligence/r0/test_r0_adapter_recheck6.py` to
  `tools/r0_pr3_mutation.py`'s `PYTEST` list (tools change; not part of this
  test-only delta).

`K-R0-6` is recorded in `R0-DECISION-LOG.md` (Bedrock under Ben's
delegation; adopted by GUPPI Lead).

### Tests and CI (fix round 6)

Local full suite under `unshare -rn` with lo up, venv pytest 9.1.1
(CPython 3.13.5, `/tmp/guppi-tools-venv`, the same venv as the fix-round-5
official runs), at test commit `849fefd`:

- Bundle clone had no freeze tag (the tag is not on GitHub; the contract
  test notes it could not be pushed). First pass: **4292 passed**, 1 skipped
  (`tests/test_contract_stability.py`: "the freeze tag is not available in
  this checkout") in 503.40s (0:08:23), 3:24:46–3:33:10 AM CT America/Chicago,
  exit 0.
- Local tag `evidence-kernel-freeze` created at `2c65b46` only (not pushed).
  Re-ran that file: **25 passed**, 0 skipped, in 0.17s. Combined with the
  first pass (the skip was the one tag-gated test in a 25-test file):
  **4293 passed**, 0 skipped. That is 4281 at `7b1d481` plus the 12 new
  re-check 6 tests.

pyflakes (`src tests tools`, venv pyflakes 4.0.1) at `849fefd`: exit 0.
agentops validate (validator from main `af93d98`) at `849fefd`: ok.
ci-check against `282f451` at `849fefd`: ok; 37 commit(s); kernel diff: none
(oracle-change warning on the same 4 existing test files as in fix rounds 3,
4 and 5). ci-check against main `af93d98` at `849fefd`: ok; 134 commit(s);
kernel diff: none. `git diff --stat 7b1d481 HEAD -- src tools` is empty.

CI `test` at `849fefd`: https://github.com/bnjmnsmith6/guppi/actions/runs/44496156405
(started 2026-11-19 3:24:41 AM CT America/Chicago; CI pins the freeze tag, so
the local skip does not apply there). The pack records the conclusion once
the run finishes; a docs-only commit may follow.


## Hidden set 3 fixes (fix round 7)

Bedrock ran hidden set 3 once on the frozen heads (#35 `c0398f0`, #31 `282f451`): 43 PASS, 5 FAIL, 0 INVALID, 5 SPEC-AMBIGUOUS, no safety-path failure (results sha256 `d6723b08…b4be2`). This round unfreezes both heads for those items only (K-R0-7). The builder read only the published results file and the two previous INPUT packs; no hidden case, harness, other RND file, scratch, hidden or withheld path was opened, and no Bedrock code was copied.

| Item | Finding | Change | Red → green |
|---|---|---|---|
| **C45** (spec 4.3, blocker) | `adapter.py` used `getattr` at L572 (`exc.word` on `RefuseToStart`) and L1015 (carried-code text) | L572: direct `exc.word` (always set by `RefuseToStart.__init__`). L1015: `_carried_text`, an explicit mapping (str as is, including str-based kernel reasons; other enums by `.value`; else `str()`), same phrases | AST scan of all 16 `src/guppi/r0` modules (including `ha/push.py`) for `getattr`, `setattr`, `hasattr`, `delattr`, `exec`, `eval`, `__import__`, `importlib` (stricter than the spec's five): red at `6eb0d8e` listing exactly `adapter.py` 572 and 1015; green at `4c5301f` |
| **C47/C48** (spec 3.2 step 1, blocker) | Spec said `[kind, state]`; code and shipped HA package always used `[kind, entity, state]` (with `-I -S`) | Spec text and its YAML example fixed; code unchanged. Check order written down: argv 2, key 3, config 4, entity 7 | Pins: argv shape (2-argument form refused `argv`/2, nothing sent); a 3-argument call with a missing, empty, 31-byte, 33-byte, group-readable or symlinked key is refused on the key (exit 3, `key`, nothing sent, no counter written); key is checked before config and entity; spec commands equal the shipped package. Spec checks red at `6eb0d8e`, green at `0051440` |
| **C28** (spec 1.1) | A stored `other` was shown as `HA still reports "other"` | New frozen template `OBS_R0_MEDIA_OTHER`: "HA says the media app reports a state other than playing, paused or idle (last heard …; since …); that is not a power state." Added red-first to `TEMPLATES.json` with the hash pin in `m1_answers.py` (as in `df5e19b`), then to `explain.py` (one line; the kernel is untouched) | `off`, `standby`, `on`, `foo_bar`, `other`: wording present, no raw or stored value, no "TV off", oracle conformance. Red 5/5 at `6eb0d8e`, green at `4c5301f`. Listed states keep `HA still reports "<state>"` |
| **C02** (spec 3.3) | **Product behavior, not a test-transport artifact.** The receiver read at most 1025 body bytes and closed with the rest unread, so Linux sent a TCP reset after the 204: the client saw `ConnectionResetError` (and can lose the 204) | Receiver branch (#31): `_read_http` reads and discards the rest of the declared body, up to `DRAIN_MAX_BYTES` (64 KiB) and within the existing 1 s deadline; then the same 204 and a normal close. Stated limit: above 64 KiB or past the deadline a reset is still possible (reveals size only) | `test_r0_receiver_hidden3.py`: 8 of 9 failed at `282f451` (bodies of 1100 to 65536 bytes, 5 each: 204 bytes then reset); 9 passed at `1746b75` |
| **C49** (spec 6) | Ambiguous | Spec 6: erase without a prior K2 refuses (exit 2, "requires K2 first"); it never stops first | Pin: nothing deleted, no KILL created, no erase marker, no erase line |
| **C50** (spec 0.7, 6) | Ambiguous | A trial folder that is renamed, moved, removed or replaced counts as stopped, with no KILL entry | Pins: adapter answers `GONE_ANSWER` after a rename with no KILL; `kill.is_killed(path, dir_fd)` is True after a rename and after a new folder at the path, with no KILL anywhere |
| **C51** (decision (b)) | Ambiguous | K-R0-7 clarifies decision (b): a symlinked trial folder itself is refused by the adapter, at start and before every answer. **Open item (not changed):** the receiver starts on a symlinked trial folder (probe at `856e833`), then works only through the folder it holds open | Pin: `SYMLINK_REFUSAL` at start and at answer, no kernel DB opened |
| **C52** (spec 3.3 step 10) | Ambiguous | Channel named: GUPPI's answers only; the receiver appends a counts line to `<trial>/receiver.log` at the drop, then every adapter explanation carries `NOTE_R0_SECOND_EPOCH` | Pin: counts line written at once with `REPLAY_SECOND_EPOCH` 1 while the receiver is still open; the answer carries the note exactly once |
| **C53** (spec 3.4) | Ambiguous | Range given: IPv4 unicast in `192.168.56.0/24` (not `.0`/`.255`) or loopback `127.0.0.0/8`; `host_only_cidrs` may only narrow. Real host-only interface stays a go-live check | Pin: `HOST_ONLY_CIDRS` and `valid_bind` accept/refuse table, narrowing and widening |

**Not changed in this round** (kept for the later follow-up PR): the #31 should-fixes (open dir then lock, dangling-symlink trial test, runbook wait), `_ensure_registered`, `_require_live_entry`, `_remember_end:if-false:449`, the mutation-harness `PYTEST` list. Spec 3.2 step 7 still lists only `argv`, `key`, `send` as failure words, while the code also prints `config`, `seq`, `entity` and `error`; noted, not changed.

**Review effect.** Product code changed (receiver C02; adapter C45 and C28; one template line in `explain.py`), so K-R0-6's byte-identical condition no longer applies; Bedrock's planned set 3 regression run and fresh set 4 follow.

### Tests and checks (fix round 7)

- Full offline suite, `unshare -rn` with loopback up, `/tmp/guppi-tools-venv` (CPython 3.13.5), local freeze tag `evidence-kernel-freeze` at `2c65b46` present (not pushed): adapter at `0051440` **4350 passed**, 0 skipped, 496.65 s (4:08:43–4:17:00 AM CT America/Chicago); receiver at `856e833` **4116 passed**, 0 skipped, 485.20 s (4:17:09–4:25:15 AM CT). This docs-only commit changes no test or code.
- pyflakes clean; `agentops validate` ok; `agentops ci-check` (tools from main `af93d98`) ok against `af93d98`, `282f451` and `c0398f0`: **kernel diff none**. Expected warning: oracle change in `tests/device_intelligence/fixtures/m1/TEMPLATES.json` and `tests/device_intelligence/m1_answers.py` (the C28 template; only the owner's review stops these).
- Hand-applied mutants (no full mutation run; disk tight), each restored by sha256: getattr restored at L572 and at L1015 (each fails the C45 scan), the C28 `other` branch forced false (5 failed), the C02 drain call removed (7 failed), the C02 drain loop disabled (7 failed). 5/5 killed with exit 1 and real FAILED tests. Focused baseline 57 passed.

## Hidden set 3 fixes, round 2 (fix round 8)

GUPPI Lead's round 2. The same read rule held: only the published hidden set 3 results file and the two previous INPUT packs were read; no hidden case, harness, other RND file, scratch, hidden or withheld path was opened, and no Bedrock code was copied.

| Item | Change | Evidence |
|---|---|---|
| **M1 freeze (HH-44)** | Fix round 7 changed `src/guppi/awareness/explain.py`, `tests/device_intelligence/fixtures/m1/TEMPLATES.json` and the hash pin in `tests/device_intelligence/m1_answers.py` for C28. M1 is frozen under HH-44, so all three are restored byte-for-byte to `c0398f0` by a forward commit (`d349896`), and the adapter's unlisted-state line is back to its `c0398f0` form | sha256 at `c0398f0` and at this head: `explain.py` `90daedde…0fe2`, `TEMPLATES.json` `8a45671c…decb`, `m1_answers.py` `f46c6ae8…40c3`. Pin `test_hh_44_m1_files_are_byte_identical_to_c0398f0`. `agentops ci-check --base c0398f0`: no warnings, kernel diff none |
| **C28** (spec 1.1) | **Reopened, not fixed.** The wording cannot be shown by an R0-owned line: every adapter answer line is checked against M1's frozen template oracle (`m1_answers.conforms`, called by the existing `test_r0_adapter.py::test_r0_tv_3_unlisted_states_are_stored_as_other_with_no_raw_value`), so a line with an R0 template id fails it (tried: `KeyError: 'R0_MEDIA_OTHER'`, 7 failures). Showing it needs an M1 change or an edit of that test (a test-oracle change); neither is authorized. An unlisted state still reads `HA still reports "other" (…)`, never "TV off", never the raw value. Spec 1.1 and the decision log ("Correction to K-R0-7") say so | Round 7's C28 tests replaced by `test_c28_open_…` (current behavior pinned) |
| **K-R0-8** (spec 0.7, 6) | Receiver (#31) refuses to start (`config`) when the trial folder itself is a symlink, dangling or not, before writing anything; the held folder is opened with `O_NOFOLLOW` | `test_r0_receiver_symlink_trial.py`: red 2 of 4 at `c06af7a` (on `856e833` code), green at `345ec4c`. Closes the K-R0-7 C51 open item. The receiver does not check the parent or `~/guppi-r0` (the adapter does) |
| **Spec 3.2 step 7** (docs only) | Lists all seven printed words: `argv`, `key`, `config`, `seq`, `entity`, `send`, `error` | `test_r0_sender_failure_words.py` drives each failure and pins the words against the spec text and `push.py` |

Hand-applied mutants at `166dede`, each restored by sha256: symlink check removed (1 failed), `O_NOFOLLOW` removed from the held-folder open (1 failed), round 7's template line re-added to `explain.py` (the HH-44 pin failed), `error` dropped from the step 7 spec list (1 failed). 4/4 killed. The two C28 mutants the lead named (force the C28 branch false, break the R0 C28 string) do not apply: with C28 reopened there is no C28 branch and no R0 C28 string.

## Hidden set 3 fixes, round 3 (fix round 9)

Same read rule as rounds 7 and 8 (no new file under /workspace/pbca was read). M1 untouched: `explain.py`, `TEMPLATES.json`, `m1_answers.py` and `test_r0_adapter.py` are byte-identical to `c0398f0` (the HH-44 pin from round 8 stays).

| Item | Change | Evidence |
|---|---|---|
| **K-R0-9** (spec 0.7, 6) | Receiver (#31) applies the adapter's rule: refuses (`config`) a symlinked `~/guppi-r0` (whatever the trial path), a symlinked folder between it and the trial folder, or a trial folder whose parent resolves through a symlink (also outside the root); before anything is written; fails closed if the check errors | `test_r0_receiver_symlink_root_parent.py`: red 6 of 8 at `6610ea4` (all `DID NOT RAISE`), green at `8ce9481`. Merged into #35 at `0063847` |
| **C28 named limitation** (spec 1.1; K-R0-10, Bedrock's option (c)) | Unlisted states keep M1's existing frozen wording for the stored value `other` (`HA still reports "other" (…)`); never "TV off", no on/off claim, no raw HA value. Expires on Ben's (a) one-line M1 unfreeze or (b) owner-reviewed R0-owned template list | `test_r0_c28_named_limitation.py` (8 unlisted states, M1 oracle check, power-claim patterns, raw value, exact line shape, spec and K-R0-10 record) |

Hand-applied mutants at `4f7dfb3`, each restored by sha256: root check removed (2 failed), parent check removed (2 failed), check made error-open (1 failed), whole symlink check removed (7 failed), round 7's template line re-added to `explain.py` (HH-44 pin failed). 5/5 killed.

### Hidden set 3 item map (all items, status after round 3)

| Item | Status | Where |
|---|---|---|
| C45 (spec 4.3, blocker) | Fixed: no `getattr` in R0 modules; AST scan of all R0 modules | `4c5301f`; `test_r0_hidden3_fixes.py` |
| C47/C48 (spec 3.2 step 1, blocker) | Fixed in the spec (three-argument argv); code unchanged; key refusal pinned | `0051440`; `test_r0_hidden3_fixes.py` |
| C28 (spec 1.1) | **Named limitation** (K-R0-10); round 7's M1 change reverted (`d349896`) | `test_r0_c28_named_limitation.py`; HH-44 pin |
| C02 (response constancy) | Fixed on the receiver (bounded drain); limit stated in spec 3.3 | `1746b75`; `test_r0_receiver_hidden3.py` |
| C49 (spec 6 erase) | Spec: refuses without prior K2, never stops first; pinned | `0051440` |
| C50 (spec 0.7, 6) | Spec: a moved or swapped folder counts as stopped; pinned | `0051440` |
| C51 (decision (b)) | Spec (K-R0-7); receiver parity: trial folder (K-R0-8, `345ec4c`), root and parent (K-R0-9, `8ce9481`) | `test_r0_receiver_symlink_trial.py`, `test_r0_receiver_symlink_root_parent.py` |
| C52 (spec 3.3 step 10) | Spec: owner told through GUPPI's answers (`NOTE_R0_SECOND_EPOCH`); pinned | `0051440` |
| C53 (spec 3.4) | Spec: offline-checkable range; pinned | `0051440` |
| (not a set 3 item) spec 3.2 step 7 | Docs: seven failure words; pinned | `5acff40`; `test_r0_sender_failure_words.py` |

## Pack

Current: `/workspace/pbca/guppi-r0-pr3-fix6/INPUT/` (fix round 6,
test-only): a self-contained bundle, the diff since `92c9595`, the
`git diff --stat 7b1d481 HEAD` proof that product code is byte-identical,
hand-applied mutant evidence for the two blockers and three string pins,
test counts, the CI record, and SHA256SUMS. Earlier rounds:
`/workspace/pbca/guppi-r0-pr3-fix5/INPUT/` (fix round 5),
`/workspace/pbca/guppi-r0-pr3-fix4/INPUT/` (fix round 4; its 0-survivor
mutation score is retracted), `/workspace/pbca/guppi-r0-pr3-fix3/INPUT/`
(fix round 3) and `/workspace/pbca/guppi-r0-pr3-fix2/INPUT/` (the re-check 2
pack).

## Left for #31

- #31 fix4 (B1: a missing or replaced trial folder is K2 for the running
  receiver; honest mutation; RESULTS item 7) is on this branch via the merge
  of `agent/r0-tv-receiver` at `282f451` (`7b1d481`). The earlier Chicago
  midnight cutoff was already in via `e4cca3d`. K-R0-6 records that
  Bedrock's re-check 6 of #35 plus its #31 fix4 delta count as the combined
  R0 whole-branch check at `7b1d481`; the final pass is a delta on test-only
  commits with product code still byte-identical. That is a review-procedure
  call, not a merge approval.
- Some earlier #31 work (KILL still erases; a mid-run `REPLAY_SECOND_EPOCH`
  counts line) was already in this branch via the merge of `76559d1`.
- The MID-WRITE race (`inbox._atomic_write` makes parent folders) remains
  receiver code.
