# R0-PR3 results: adapter (offline; stacked on #31; runtime refuses without owner entry)

**Status: proposed, 2026-11-18 America/Chicago (fix pack after Bedrock MERGE AFTER FIXES, plus withheld regressions).** This builds R0-PR3 as scoped in
[`R0-TV-READONLY-SPEC.md`](R0-TV-READONLY-SPEC.md) sections 4.3, 5 and 9 (table row R0-PR3). It is stacked on
[PR #31](https://github.com/bnjmnsmith6/guppi/pull/31) (receiver), which includes [PR #29](https://github.com/bnjmnsmith6/guppi/pull/29) (sender), and also merges [PR #30](https://github.com/bnjmnsmith6/guppi/pull/30) (gate checker). Review those first if they are still open.

**What was used:**
- Offline only: synthetic fixtures. No Home Assistant, credentials, household network, Mac, VM or household data.
- The live gate file `docs/integration/di-enrollment-gate.json` was never written. It still has no `owner_exceptions` entry.
- Tests inject a fixture exception only via `gate_path=` pointing at a tmp copy.
- The withheld-set *directory* was never opened. After the owner released the details (own words, 6:27 PM CT: "yes-release"), WH-12 and WH-13 were added as red-first regressions from the released write-up. WH-14 was not implemented on this branch (see section 5). WH-05 was left as the owner's decision. WH-15 arrived by merging PR #31.

**This authorizes nothing live.** Registration at runtime refuses unless the real gate file holds a valid owner entry. With no entry today, the live path refuses. Going live still needs the owner's separate final sign-off, and a valid owner entry is the owner's to record. A passing test, a merge, or a proposal is not authorization for real-world use.

## 1. What is in it

| File | What |
|---|---|
| `src/guppi/r0/adapter.py` | Inbox to a separate `r0-kernel.sqlite` under the trial dir. Registers the exact exception source/resource/property. Answers only through `timeline.observe` / infer / explain. Default `gate_path` is the live gate; a missing or invalid entry raises `AdapterRefused`. `today` is derived from one injectable clock (`today_chicago(now=self._now())`); tests no longer pin `today=`. A structurally valid but expired gate entry is still loaded so expiry purge can run. Refuse and purge also apply while the adapter is already running: start, answer, and ingest all check the injected clock, and once it crosses the erase date they stop ingesting, purge, and raise `TrialExpired("R0 trial ended; data erased")`. After Chicago midnight of trial_end + 7 days: `TrialExpired`, purge of the kernel DB (and `-wal`/`-shm`), `ingested-receipts.json`, and the inbox (inbox purge holds the public `trial_lock`; if the receiver holds the lock, inbox purge is skipped rather than hanging). Counts-only erase log. Kill returns `"R0 is stopped by the owner; no current reading"`. A `REPLAY_SECOND_EPOCH` count in `receiver.log` adds `NOTE_R0_SECOND_EPOCH`, naming `r0 erase-trial` as the recovery step (spec 221); a plain `REPLAY` count or a zero does not. The notice can also appear while the receiver is still running, because a drop writes a counts line immediately. Answers use only *ingested* receipts, so a row arriving after kill cannot change the value. Display value/age/since come from `timeline.observe`; kernel UNKNOWN is never shown as `playing`. Clock samples persist `woke_at` and `last_wall` across a restart. `POST_WAKE` is anchored to the last ingested receipt, not the question time. |
| `src/guppi/r0/currency.py` | Receipt-time currency (12 min after last receipt, and no host sleep since that receipt). Sleep: a wall jump of 60 s or more beyond monotonic; `sleep_between` returns the *latest* jump. Post-wake window: 6 min. |
| `src/guppi/r0/payload.py` | Stateless `InboxParser`. `observed_at` is receipt time, never `sent_at`. Reserved HA states `unavailable` / `unknown` / `none` emit a terminating Claim the mapping cannot decode, so the kernel marks `LATEST_INVALID` and the previous value ends. Malformed states still have no claims. Unlisted well-shaped states are stored as `other` with no raw value. |
| `src/guppi/r0/exception_check.py` | Runtime validator in `src/` (must not import `tools/`). Shared body is AST-equal to `tools/r0_gate_exception.py` at PR #30 head `a92754d` (interim MF8; not yet single-sourced, because #30 must not move while the owner reviews it). `load_entry` is src-only: a structurally valid expired entry is returned so the adapter can purge; only reading and answering stay gated. Rules match PR #30: exact scope, real booleans, printable ASCII, the two exact `owner_words_source` forms, a source date no more than one day before `recorded_on`, the hashed any-spelling id guard, `recorded_on` not after today, expiry equals trial end, an entry requires status `"open"`. |
| `src/guppi/r0/receiver.py` | Adapter-branch only addition on top of #31: `write_counts_line` when a `REPLAY_SECOND_EPOCH` verdict is dropped, so the owner can see the notice while the receiver is still running. #31's WH-15 / disk-full `WRITE_FAIL` mapping is also present via the merge of `436fc27`. This file is not the #31 branch itself. |
| `src/guppi/awareness/explain.py` and `tests/device_intelligence/fixtures/m1/TEMPLATES.json` | New frozen templates `OBS_R0_MEDIA`, `UNK_R0_NO_CURRENT`, `NOTE_R0_CLOCK_GAP`, `NOTE_R0_SECOND_EPOCH`, and carried phrases for `CLOCK_AHEAD`, `SEQ_RESET`, `POST_WAKE`. Hash `8a45671cf199080fb546cff5b60d31429d48aafcb495ffb21a0ab6cf1f90decb`. This is an oracle change; only the owner's review stops it. |
| `tests/device_intelligence/m1_answers.py` | Frozen hash pin and a `since` slot (same pattern as `time`). |
| `tests/device_intelligence/test_m1_blockers.py` | Repo-wide enrollment scan: `src/` except `kernel/`, plus `tools/`, plus repo-root `*.py`. AST-based: `getattr` / `operator.methodcaller` / `operator.attrgetter` strings built or containing `register_source`, resolved `*_SOURCE_ID` names used as `register_source` arguments, and `SourceMapping` targets other than `(tv_media, media_state)` fail CI. Only the exact R0 registration under `src/guppi/r0/` is allowed, never under `tools/` or `src/guppi/everyday/`. The frozen kernel is not modified. |
| `tests/device_intelligence/r0_db_guard.py` | `sqlite3.connect` hook: `r0-kernel.sqlite` may be opened only from `guppi.r0`. Installed under `tests/device_intelligence/` (F8: `tests/conftest.py` was not edited). |
| `tests/device_intelligence/r0/test_r0_adapter_fix.py` | Bedrock must-fix pins: expiry purge, receipts hygiene, unavailable end, sleep persistence, display through observe, enrollment shapes, lock, start() kill, start() refuse when expired but purge is not due, flags from a previous state. |
| `tests/device_intelligence/r0/test_r0_withheld_regressions.py` | WH-12 exact November dates (trial_end 2026-11-02, DB built 2026-11-01, restart 2026-11-18) and WH-13 CI-entry-point tests for all five scan shapes. |
| `tools/r0_pr3_mutation.py` | Operator-based AST mutator (reuses the #31 style) over adapter, currency, payload, and exception_check. |
| `tools/r0_pr3_withheld_runner.py` | Documented runner for Bedrock. This tree never opens a withheld directory and has no default path. |

Also on this stack, not originally in the R0-PR3 table row: #31 through `5959c5d` (must-fixes 1-13, public `trial_lock`, WH-15 disk-full `WRITE_FAIL`, mid-run `EXPIRED` purge, spec section 5 and the decision log, and #29 at `9bb747f`) and #30 at `a92754d`.

## 2. Spec test map

| Spec id | Test(s) |
|---|---|
| R0-TV-1 | `test_r0_tv_1_fresh_playing_is_probably_on_and_power_unknown` — fresh `playing` is "probably on"; power stays unknown. TCL: a `playing` report alone is never "TV is on". |
| R0-TV-2 | `test_r0_tv_2_paused_idle_buffering` — paused/buffering are "may be on"; idle is silent, never "off". |
| R0-TV-3 | `test_r0_tv_3_unlisted_states_are_stored_as_other_with_no_raw_value` |
| R0-TV-4 | `test_r0_tv_4_unavailable_unknown_and_malformed_have_no_value` — `unavailable` / `unknown` / `none` now also end the previous value (MF3). |
| R0-TV-8 / spec 221 | `test_r0_tv_8_second_new_epoch_is_told_separately_and_names_erase_trial` — a `REPLAY_SECOND_EPOCH` drop is told separately from the current reading and names `r0 erase-trial`. A plain `REPLAY` drop, or a zero count, is not that notice. The counts line is written at drop time so the notice can show while the receiver is still running (MF5). |
| R0-TV-10 | `test_r0_tv_10_a_13_minute_gap_is_not_current` |
| R0-TV-11 | `test_r0_tv_11_resume_burst_old_then_fresh_post_wake` |
| R0-TV-12 | `test_r0_tv_12_currency_follows_heartbeat_receipt_and_since_stays_the_change` — currency follows the last ingested receipt. Honest kernel limitation: for KNOWN status, `observed_window` is only the current supporting claim, so the displayed `since` is the last heartbeat, not the first change. |
| R0-TV-19 | `test_r0_tv_19_purge_at_adapter_start_and_refuse_after_trial_plus_7_days`, `test_adapter_still_runs_the_day_after_trial_end_but_refuses_after_seven_days`, and `test_wh12_expired_entry_still_purges_on_november_restart`. Trial end is Chicago midnight of `trial_end` + 7 days. The day after `expires_on`, answering is gated (`AdapterRefused`) and the DB is not yet erased; after the +7 cutoff, `TrialExpired` and purge. WH-12 uses trial_end 2026-11-02, DB built 2026-11-01, restart 2026-11-18, even with an expired gate entry. |
| R0-TV-22 | `test_r0_enrollment_scan.py` and `test_r0_withheld_regressions.py` (WH-13) — scan of src/ + tools/ + repo-root scripts; non-exact, tools/, everyday/, getattr-concat, methodcaller, SOURCE_ID typo with the real id in a comment, OTHER_SOURCE_ID substring, and a mapping to `(tv_media, power)` all fail CI. A tools/ subdir under `src/guppi/r0/` also fails. |
| R0-TV-23 | `_assert_conforms` on every explanation (`m1_answers.conforms`) |
| R0-TV-29 | `test_r0_tv_29_a_sleep_makes_pre_sleep_readings_not_current` |
| R0-TV-30 | `test_r0_tv_30_carried_flags_turn_playing_into_may_be_on` (`CLOCK_AHEAD`, `SEQ_RESET`, `POST_WAKE`); POST_WAKE is anchored to the push receipt. |
| R0-TV-31 | `test_r0_tv_31_gate_stays_open_and_raw_readers_never_open_the_r0_db` — static: the 7 raw readers never mention `guppi.r0`, `r0-kernel` or `r0.ha_tv_readonly`. Runtime hook: `test_r0_db_hook_refuses_a_connect_from_outside_r0`. |
| R0-TV-32 | `test_r0_tv_32_kill_while_ingesting_stops_answers` and `test_ingest_does_not_run_after_kill` |
| Runtime refuse | `Adapter()` with the default live gate (no entry today) raises `AdapterRefused`. A test that a tests/ fixture path is never opened on the default path. Full path with a fixture entry only. |
| #30 reuse | `test_r0_exception_check.py` exercises the src validator and the AST-equality pin against `tools/` at `a92754d`; `test_r0_owner_exceptions.py` still exercises `tools/r0_gate_exception.py`. |

## 3. Tests run

- Focused R0 + `test_m1_blockers.py` after merging #31 at `436fc27`: **662 passed**. After the mid-run adapter tests and the later merge of #31 at `5959c5d` (expire-while-running + mutation pins): 72 passed in the focused mid-run / WH / expire / WH-15 set; `tests/device_intelligence/r0` collects **660** tests.
- Product suite under `unshare -rn` with loopback raised (`ip link set lo up`), at merge head `7ac038b` (this results commit sits on top of that tree and adds one inclusive-boundary pin plus the mutator test-list tweak): **3935 passed, 1 skipped** (`tests/test_contract_stability.py`: the freeze tag is not available in this checkout). Local skip of the freeze-tag test is expected; CI fails any skip and has the freeze tag. Earlier clean suites on the same branch: 3912 passed at `136bf60` (WH-12/13), 3915 passed at `ad0dc94` (merge of #31 WH-15), 3917 passed at `f9e60b9` (mid-run adapter erase, before merging #31's mid-run receiver work).
- CI `test` at `7ac038b` (run 44433287476) succeeded. The red-first mid-run commit `894a9b2` failed CI as expected. `f9e60b9` also failed CI because GitHub merged the then-current `agent/r0-tv-receiver` (which already had the mid-run receiver *tests*) into that adapter-only fix; the receiver implementation landed on this branch with the later merge at `7ac038b`.


- `tests/device_intelligence/r0`: 640 collected (adapter, currency, payload, exception check, enrollment scan, withheld regressions, plus the stacked sender and receiver tests, including #31 must-fixes and WH-15).
- Focused R0 + `test_m1_blockers.py` after merging #31 at `436fc27`: **662 passed**.
- `pyflakes src tests tools`: clean.
- `python tools/agentops.py ci-check --repo . --base origin/main --head HEAD`: ok; kernel diff: none; oracle-change warning on the frozen templates and stacked R0 fixtures (owner review).
- `python tools/agentops.py validate`: ok.

## 4. Mutation pass

`python tools/r0_pr3_mutation.py .` (operator-based AST mutator, positional REPO path, 6 workers, each job under `unshare -rn` with loopback raised) against adapter, currency, payload, and exception_check. The pytest list includes the withheld regressions.

Final mechanical run at merge head `7ac038b` (includes mid-run `_refuse_if_erased` and the withheld tests; does not include the one inclusive-boundary pin added in this results commit):

- raw 668 candidates, 69 noops, 599 jobs; killed 420, survived 179, timeout 0
- **unique 590, killed 414, survived 176, timeout 0** (414/590 = 70.2%)
- by file: adapter 214/348 killed (134 survived); currency 23/31 (8); exception_check 157/184 (27); payload 20/27 (7)

Named safety pins on that run: validator scope (`_check_entry`), owner_words (`_check_words`), hashed id guard (`_holds_denied_id`), source checks (`_check_source`), the POST_WAKE line in `currency.post_wake` and `_flags_for`, start()'s kill check (`start:if-false` on `adapter_must_stop`), start() refuse when expired but purge is not due, and `_refuse_if_erased` were all killed. One named survivor was `_expired:cmp:GtE` (inclusive Chicago midnight of trial_end + 7 vs one second later); existing tests used `00:00:01` or a later December clock. This results commit adds `test_erase_happens_at_the_exact_chicago_midnight_of_trial_end_plus_7` to pin that boundary. The full operator pass was not repeated after that pin. Other survivors are mostly module-level constant deletions, `start()` mkdir / `_open_kernel()` (helpers already create the trial dir; `_ingest` opens the kernel), `_purge_expired` accounting, and close()/load-samples edge paths. The hashed id guard itself is killed on the operator mutations above; a killing test that held the owner's real device id is still not in this tree.

An earlier operator run, before the start() kill pins and the WH / mid-run tests, was unique 411/593 killed (69.3%). The pre-fix 49/49 figure was a hand list at `a45afd1` and is superseded by the operator counts.


## 5. Withheld set

The withheld-set *directory* was never opened. After the owner released the case details in his own words (6:27 PM CT, "yes-release"), the five failures from that release were handled as follows:

| Case | Result on this branch |
|---|---|
| WH-12 | Closed. Exact setup: `trial_end` 2026-11-02, DB built 2026-11-01, restart 2026-11-18 (trial end + 16 days), inbox row 8 days old. The adapter purges the kernel DB and `ingested-receipts.json`, reports that erase happened, and does not stop at `AdapterRefused("owner exception is missing or invalid")` even though the gate entry is expired. |
| WH-13 | Closed. The real CI scan fails all five shapes: (b) `getattr(kernel, 'register_' + 'source')` in `tools/` and in `src/guppi/r0/`; `operator.methodcaller('register_source', ...)` in `src/guppi/everyday/`; (c) `SOURCE_ID = 'r0.ha_tv_readonlx'` with the real id only in a comment; `OTHER_SOURCE_ID` substring matching; (d) a `SourceMapping` to `('tv_media', 'power')` in `src/guppi/r0/`. The frozen kernel was not modified. |
| WH-14 | **Not changed here.** The R0-TV-24 HA-side YAML lint lives in PR #29 (`src/guppi/r0/ha_lint.py` and `tests/device_intelligence/r0/test_r0_ha_package.py`). `check_text` looks for `!secret` tags, URLs, IPv4, tabs, and non-ascii; it does not flag a 64-hex or long hex/base64 secret-looking string in an automation description or alias. Those files are frozen on this stack. No failing CI test was added on #33. This needs a follow-up PR on the #29 / sender side. |
| WH-05 | Unchanged. Rate-budget trade (unsigned junk can cost one minute of readings) is the owner's decision. |
| WH-15 | Implemented on PR #31 (partial inbox write then ENOSPC is `WRITE_FAIL`, service stays up). Merged into this branch at `436fc27`. Not implemented in adapter-only code. |

The set is spent as a blind test. A fresh hidden set is recommended before go-live.

Bedrock can still re-run the original directory against this PR head, providing their own path:

```
python tools/r0_pr3_withheld_runner.py --head <sha> --withheld /path/to/WITHHELD
```

The runner lists the files it is given and exits 2 if `--withheld` is omitted. It does not search for a withheld directory, and it does not write the live gate.

## 6. Hooking the 7 raw readers' tests (F8)

`tests/conftest.py` was not edited. The sqlite hook lives at `tests/device_intelligence/r0_db_guard.py` and is autoused for tests under `tests/device_intelligence/r0/`. To hook the 7 raw readers' own tests:

```
pytest --override-ini=confcutdir=tests/device_intelligence tests/eligibility tests/everyday tests/expectations tests/corroboration
```

or `import r0_db_guard; r0_db_guard.install()` with `PYTHONPATH=tests/device_intelligence`.

## 7. Deviations

1. **Enrollment scan scope.** The scan is `src/` except `kernel/`, plus `tools/`, plus repo-root `*.py`. It does not walk `docs/` (historical experiment scenes under `docs/experiments` call `register_source` and predate R0). A non-exact registration in the scanned set still fails CI. Bindings of `SOURCE_ID` in `exception_check.py` and `tools/r0_gate_exception.py` (the allowed validator copies) are not flagged on their own; a `*_SOURCE_ID` name used as a `register_source` argument outside the exact allowed registration is flagged, as are getattr/methodcaller/attrgetter constructions and a `SourceMapping` to anything other than `(tv_media, media_state)`.
2. **Runtime validator is a src copy, not an import of `tools/`.** `src/` must not import `tools/`. After merging #30 at `a92754d`, the src copy is AST-equal to that tools/ body (MF8 interim). Real single-sourcing (a tools→src import, or the reverse) is a follow-up after #30 merges; it was not done here because the owner is reviewing #30 and that branch must not move. `load_entry` is src-only and is skipped in the AST compare.
3. **Oracle change.** Four new R0 templates (including `NOTE_R0_SECOND_EPOCH`), three new carried phrases, and a `since` slot. Frozen hash `8a45671cf199080fb546cff5b60d31429d48aafcb495ffb21a0ab6cf1f90decb`. Existing M1 TCL wording is unchanged (`OBS_MEDIA` was not rewritten).
4. **M1 static-guard exception.** `guppi.r0` may import `guppi.awareness` so answers can go through `timeline.observe`. Everyday and eligibility stay barred. Awareness keeps its no-I/O surface; I/O stays in `r0/`.
5. **Answers use ingested receipts only.** The displayed value and `since` come from rows the adapter actually ingested, not from a parallel read of whatever is sitting in the inbox file. Needed so a row that arrived after kill cannot change the answer once the kill file is gone.
6. **Displayed `since` is the last heartbeat.** The frozen kernel's `observed_window` for a KNOWN status is only the current supporting claim (older same-state heartbeats are SUPERSEDED). The adapter does not work around this by reading raw inbox rows (MF6). R0-TV-12 now expects the last heartbeat.
7. **Trial-end plus 7 days is Chicago midnight.** `_trial_end_at` uses America/Chicago midnight of `trial_end` + 7 days, derived from the injected clock. UTC midnight would be 6:00 PM CT the day before and would be wrong.
8. **Expiry purge is allowed without a currently valid gate entry.** Purging is always allowed; only reading and answering are gated. `load_entry` returns a structurally valid expired entry instead of raising "missing or invalid". This is MF1 / WH-12.
9. **WH-14 HA YAML lint is not on this branch.** See section 5. Follow-up belongs with #29.
10. **No live entry.** Proved with a fixture exception in tests, plus a test that the fixture cannot leak into the default runtime path.
11. **Stopped answer has no stop time.** Spec K2 requires the exact wording "R0 is stopped by the owner; no current reading". A stop time is out of scope here and was not added.
12. **`r0 erase-trial` is in spec scope and is implemented** as `python -m guppi.r0 erase-trial TRIAL_DIR` (and `python -m guppi.r0 stop TRIAL_DIR` for K2). It requires K2 first, writes a counts-only erase record, and deletes the trial directory.
13. **Left for #31:** the receiver erases at UTC midnight and the adapter at Chicago midnight (about 6 hours apart), and the second-epoch counts line that exists on this adapter branch. Both were already asked of the #31 builder.

## 8. Must-fixes (Bedrock critique of a45afd1) and withheld regressions

| ID | Status | Notes |
|---|---|---|
| MF1 | Fixed | Expiry purge runs after trial end. `trial_end` is recorded in the trial directory at first start, so erase still runs when the gate entry is present and expired, removed, or closed, or the gate file is missing, and when a KILL file is present. KILL stops collection; it never stops erasure. One injectable clock. December clock-forward test. Chicago midnight of trial_end+7. |
| MF2 | Fixed | `ingested-receipts.json` is purged with the trial (unlinked outside the receiver lock so a held lock cannot leave it behind), pruned to 48 h, mode 0600, opened with `O_NOFOLLOW` / `O_NONBLOCK` and a regular-file check, unique `O_EXCL` tmp names. FIFO and symlink tests. `clock-samples.json` is also purged. |
| MF3 | Fixed | An `unavailable` (also `unknown` / `none`) push ends the previous value via a no-value Claim the mapping cannot decode (`LATEST_INVALID`). The frozen kernel was not edited. |
| MF4 | Fixed | Samples are loaded before they are written, so a 9-minute sleep is detected on the `answer()` path across a restart. A 30-second process gap on the `start()` path is not sleep (same 60 s threshold as the in-process detector). The latest jump still wins; `POST_WAKE` is anchored to the push receipt time, including a test with no flag in the row. |
| MF5 | Fixed on this branch | A `REPLAY_SECOND_EPOCH` drop writes a counts line so the notice can show while the receiver is still running. `receiver.py` was changed only on the adapter branch after merging #31; the #31 branch itself was not edited. #31 should pick this up. |
| MF6 | Fixed | Display value/age/since go through `timeline.observe`. Kernel UNKNOWN is never displayed as `playing`. The frozen evidence kernel was not modified. |
| MF7 | Fixed | Enrollment scan is an allow-list: only approved files may reference `SourceMapping`, `SOURCE_ID`, `register_source`, `eval`, `exec`, `__dict__`, or `__getattribute__` in any form. Alias imports, a mapping table in a variable, a local SOURCE_ID near-miss, a near-miss default argument, `__dict__` / `__getattribute__` / `eval` / `exec`, and a new file under `src/guppi/kernel/` all fail CI. |
| MF8 | Interim | CI test that the src validator is AST-equal to `tools/r0_gate_exception.py` at #30 head `a92754d`. Not single-sourced yet. |
| MF9 | Left to #31 | Disk-full on the receiver. Now present on this stack via merge of `436fc27` (WH-15). |
| MF10 | Done | Merged `origin/agent/r0-tv-receiver` at `5959c5d` (includes #29 `9bb747f`, WH-15, mid-run expire, spec section 5, decision log) and `origin/agent/r0-gate-checker` at `a92754d`. |
| MF11 | Done | Operator-based mutation over adapter/currency/payload/exception_check. Named safety pins: validator scope and owner_words checks, POST_WAKE line, start()'s kill check, start() refuse when expired but purge is not due, flags from a previous state. Numbers in section 4. |
| Lock | Fixed | Inbox purge holds the receiver's flock via the public `trial_lock` helper. Adapter-owned files (receipts, samples, kernel DB) are unlinked outside that lock. If the receiver holds the lock at the erase instant, the inbox is finished on a later adapter call after the lock is released. |
| Mid-run erase | Fixed | If the erase date passes while the adapter is running, ingest stops at once, the kernel DB and `ingested-receipts.json` are purged even though the gate is expired, and the answer is `R0 trial ended; data erased`. Red tests use an injected clock crossing Chicago midnight of trial_end + 7 on the same instance. Spec section 5 and the decision log will be merged from #31 when that lands; this branch does not edit that spec text. |
| WH-12 | Fixed | Exact November setup; purge and erase happen despite an expired gate entry. |
| WH-13 | Fixed | All five shapes fail the real CI scan. Frozen kernel untouched. |
| WH-14 | Deferred | Lint lives only in #29 files; not edited. Needs a follow-up PR. |
| WH-05 | Unchanged | Owner's decision; rate budget not changed. |
| WH-15 | Via #31 merge | Not implemented here; merged at `436fc27`. |

## 9. Stack

- Branched off `agent/r0-tv-receiver` (PR #31). The pull request base is `agent/r0-tv-receiver`.
- Merged `origin/agent/r0-tv-receiver` at `5959c5d` (PR #31 mid-run `EXPIRED` purge, spec section 5, decision log, and mutation pins; includes WH-15 at `436fc27` and #29 at `9bb747f`). The spec section 5 / C5 / R0-TV-19 wording and the decision log were inherited from that merge and were not edited on this branch.
- Merged `origin/agent/r0-gate-checker` at `a92754d` (PR #30).
- Never rebased. No merge to main, no approval, no repo-settings change. New commits only; each was pushed after it landed.

**Open interface dependencies.**

1. Public `trial_lock` is already on #31 (`5ff7594`) and is used by the adapter.
2. The adapter branch's `receiver.py` writes a counts line on `REPLAY_SECOND_EPOCH` so the notice can show while the receiver is still running. That one-line behavior is not on the #31 branch itself; #31's worker should pick it up so a later merge does not drop it.
3. MF9 / WH-15 disk-full is implemented on #31 and was merged here at `436fc27`. Mid-run receiver `EXPIRED` purge, spec section 5, and the decision log were merged here at `5959c5d`. This branch did not edit that spec text.
4. After #30 merges, single-source the runtime validator (follow-up). Until then the src copy stays AST-equal to `tools/` at `a92754d`. If #30 moves again before that, the copy will need another sync.

Facts about how this was built: offline; no Home Assistant, credentials, Mac, VM or household data; the live gate was not written; the withheld-set directory was not opened. This document authorizes nothing live.
