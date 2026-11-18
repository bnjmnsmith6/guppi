# R0-PR3 results: adapter (offline; stacked on #31; runtime refuses without owner entry)

**Status: proposed, 2026-11-18 America/Chicago.** This builds R0-PR3 as scoped in
[`R0-TV-READONLY-SPEC.md`](R0-TV-READONLY-SPEC.md) sections 4.3, 5 and 9 (table row R0-PR3). It is stacked on
[PR #31](https://github.com/bnjmnsmith6/guppi/pull/31) (receiver), which includes [PR #29](https://github.com/bnjmnsmith6/guppi/pull/29) (sender), and also merges [PR #30](https://github.com/bnjmnsmith6/guppi/pull/30) (gate checker). Review those first if they are still open.

**What was used:**
- Offline only: synthetic fixtures. No Home Assistant, credentials, household network, Mac, VM or household data.
- The live gate file `docs/integration/di-enrollment-gate.json` was never written. It still has no `owner_exceptions` entry.
- Tests inject a fixture exception only via `gate_path=` pointing at a tmp copy.

**This authorizes nothing live.** Registration at runtime refuses unless the real gate file holds a valid owner entry. With no entry today, the live path refuses. Going live still needs the owner's separate final sign-off, and a valid owner entry is the owner's to record.

## 1. What is in it

| File | What |
|---|---|
| `src/guppi/r0/adapter.py` | Inbox to a separate `r0-kernel.sqlite` under the trial dir. Registers the exact exception source/resource/property. Answers only through `timeline.observe` / infer / explain. Default `gate_path` is the live gate; a missing or invalid entry raises `AdapterRefused`. After trial end plus 7 days: `TrialExpired`, inbox purge, DB delete, counts-only erase log. Kill returns `"R0 is stopped by the owner; no current reading"`. A `REPLAY_SECOND_EPOCH` count in `receiver.log` adds `NOTE_R0_SECOND_EPOCH`, naming `r0 erase-trial` as the recovery step (spec 221); a plain `REPLAY` count or a zero does not. Answers use only *ingested* receipts, so a row arriving after kill cannot change the value. |
| `src/guppi/r0/currency.py` | Receipt-time currency (12 min after last receipt, and no host sleep since that receipt). Sleep: a wall jump of 60 s or more beyond monotonic. Post-wake window: 6 min. |
| `src/guppi/r0/payload.py` | Stateless `InboxParser`. `observed_at` is receipt time, never `sent_at`. Reserved HA states `unavailable` / `unknown` / `none` and malformed states have no value; unlisted well-shaped states are stored as `other` with no raw value. |
| `src/guppi/r0/exception_check.py` | Runtime validator in `src/` (must not import `tools/`). Rules match PR #30 re-check 3: exact scope, real booleans, printable ASCII, the two exact `owner_words_source` forms, a source date no more than one day before `recorded_on`, the hashed any-spelling id guard, `recorded_on` not after today, expiry equals trial end, an entry requires status `"open"`. |
| `src/guppi/awareness/explain.py` and `tests/device_intelligence/fixtures/m1/TEMPLATES.json` | New frozen templates `OBS_R0_MEDIA`, `UNK_R0_NO_CURRENT`, `NOTE_R0_CLOCK_GAP`, `NOTE_R0_SECOND_EPOCH`, and carried phrases for `CLOCK_AHEAD`, `SEQ_RESET`, `POST_WAKE`. Hash `8a45671cf199080fb546cff5b60d31429d48aafcb495ffb21a0ab6cf1f90decb`. This is an oracle change; only the owner's review stops it. |
| `tests/device_intelligence/m1_answers.py` | Frozen hash pin and a `since` slot (same pattern as `time`). |
| `tests/device_intelligence/test_m1_blockers.py` | Repo-wide enrollment scan: `src/` except `kernel/`, plus `tools/`, plus repo-root `*.py`. Only the exact R0 registration under `src/guppi/r0/` is allowed, never under `tools/`. |
| `tests/device_intelligence/r0_db_guard.py` | `sqlite3.connect` hook: `r0-kernel.sqlite` may be opened only from `guppi.r0`. Installed under `tests/device_intelligence/` (F8: `tests/conftest.py` was not edited). |
| `tools/r0_pr3_mutation.py` | Offline mutation pass on the adapter, currency, payload, exception check and scan. |
| `tools/r0_pr3_withheld_runner.py` | Documented runner for Bedrock. This tree never opens a withheld directory and has no default path. |

Also on this stack, not originally in the R0-PR3 table row: #31's must-fixes 1-13 (`dfed150`) are merged in, so the stacked receiver suite stays green and the adapter can read a separate `REPLAY_SECOND_EPOCH` count.

## 2. Spec test map

| Spec id | Test(s) |
|---|---|
| R0-TV-1 | `test_r0_tv_1_fresh_playing_is_probably_on_and_power_unknown` — fresh `playing` is "probably on"; power stays unknown. TCL: a `playing` report alone is never "TV is on". |
| R0-TV-2 | `test_r0_tv_2_paused_idle_buffering` — paused/buffering are "may be on"; idle is silent, never "off". |
| R0-TV-3 | `test_r0_tv_3_unlisted_states_are_stored_as_other_with_no_raw_value` |
| R0-TV-4 | `test_r0_tv_4_unavailable_unknown_and_malformed_have_no_value` |
| R0-TV-8 / spec 221 | `test_r0_tv_8_second_new_epoch_is_told_separately_and_names_erase_trial` — a `REPLAY_SECOND_EPOCH` drop is told separately from the current reading and names `r0 erase-trial`. A plain `REPLAY` drop, or a zero count, is not that notice. |
| R0-TV-10 | `test_r0_tv_10_a_13_minute_gap_is_not_current` |
| R0-TV-11 | `test_r0_tv_11_resume_burst_old_then_fresh_post_wake` |
| R0-TV-12 | `test_r0_tv_12_currency_follows_heartbeat_receipt_and_since_stays_the_change` |
| R0-TV-19 | `test_r0_tv_19_purge_at_adapter_start_and_refuse_after_trial_plus_7_days` and `test_adapter_still_runs_the_day_after_trial_end_but_refuses_after_seven_days` |
| R0-TV-22 | `test_r0_enrollment_scan.py` — scan of src/ + tools/ + repo-root scripts; non-exact and tools/ registrations fail; a tools/ subdir under `src/guppi/r0/` also fails. |
| R0-TV-23 | `_assert_conforms` on every explanation (`m1_answers.conforms`) |
| R0-TV-29 | `test_r0_tv_29_a_sleep_makes_pre_sleep_readings_not_current` |
| R0-TV-30 | `test_r0_tv_30_carried_flags_turn_playing_into_may_be_on` (`CLOCK_AHEAD`, `SEQ_RESET`, `POST_WAKE`) |
| R0-TV-31 | `test_r0_tv_31_gate_stays_open_and_raw_readers_never_open_the_r0_db` — static: the 7 raw readers never mention `guppi.r0`, `r0-kernel` or `r0.ha_tv_readonly`. Runtime hook: `test_r0_db_hook_refuses_a_connect_from_outside_r0`. |
| R0-TV-32 | `test_r0_tv_32_kill_while_ingesting_stops_answers` and `test_ingest_does_not_run_after_kill` |
| Runtime refuse | `Adapter()` with the default live gate (no entry today) raises `AdapterRefused`. A test that a tests/ fixture path is never opened on the default path. Full path with a fixture entry only. |
| #30 reuse | `test_r0_exception_check.py` exercises the src validator; `test_r0_owner_exceptions.py` still exercises `tools/r0_gate_exception.py`. |

## 3. Tests run

- Focused R0 + related DI tests were green throughout the later pins.
- `tests/device_intelligence/r0`: 531 collected (adapter, currency, payload, exception check, enrollment scan, plus the stacked sender and receiver tests, including #31 must-fixes 1-13).
- Product suite under `unshare -rn` with loopback raised (`ip link set lo up`): **3778 passed, 1 skipped** (`tests/test_contract_stability.py`: the freeze tag is not available in this checkout). Local skip of the freeze-tag test is expected; CI fails any skip and has the freeze tag.
- `pyflakes src tests tools`: clean.
- `python tools/agentops.py ci-check --repo . --base origin/main --head HEAD`: ok; kernel diff: none; oracle-change warning on the frozen templates and stacked R0 fixtures (owner review).
- `python tools/agentops.py validate`: ok.

## 4. Mutation pass

`python tools/r0_pr3_mutation.py --repo .` against the adapter, currency, payload, src exception check, and enrollment-scan helpers.

History: 21 killed / 22 survived (missing pins, then pinned: 6-minute post-wake window, sleep-jump arithmetic, receipt-time `since`, src exception rules, ingested-only answers, tools/ scan hits, `sent_at` ignored, trial-end vs trial-end-plus-7-days, and a `src/guppi/r0/tools/` path). Then 43/43. Then 48/49 with A20 (a zero `REPLAY_SECOND_EPOCH` count treated as a drop) surviving; that case is now pinned.

Final run at this head's mutation script, over all 49 unique mutants (the original 43 plus 6 for the second-epoch notice and the exact source-form checks): **49 applied, 49 killed, 0 survived, 0 skipped.** The hashed id guard was not mutated: a killing test would have to hold the owner's real device id, which this tree must not contain.

## 5. Withheld set

The withheld set was **not opened and not run**. It is Bedrock's. There is no default path in this tree.

Bedrock can run, against this PR head, providing their own directory:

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

1. **Enrollment scan scope.** The scan is `src/` except `kernel/`, plus `tools/`, plus repo-root `*.py`. It does not walk `docs/` (historical experiment scenes under `docs/experiments` call `register_source` and predate R0). A non-exact registration in the scanned set still fails CI.
2. **Runtime validator is a src copy, not an import of `tools/`.** `src/` must not import `tools/`. After merging #30 re-check 3, the src copy requires the two exact `owner_words_source` forms, a source date of `recorded_on` or the day before, and the same hashed id guard, so a CI-valid entry is not refused at runtime as an unexpected field.
3. **Oracle change.** Four new R0 templates (including `NOTE_R0_SECOND_EPOCH`), three new carried phrases, and a `since` slot. Frozen hash `8a45671cf199080fb546cff5b60d31429d48aafcb495ffb21a0ab6cf1f90decb`. Existing M1 TCL wording is unchanged (`OBS_MEDIA` was not rewritten).
4. **M1 static-guard exception.** `guppi.r0` may import `guppi.awareness` so answers can go through `timeline.observe`. Everyday and eligibility stay barred. Awareness keeps its no-I/O surface; I/O stays in `r0/`.
5. **Answers use ingested receipts only.** The displayed value and `since` come from rows the adapter actually ingested, not from a parallel read of whatever is sitting in the inbox file. Needed so a row that arrived after kill cannot change the answer once the kill file is gone.
6. **Stacked #31 must-fixes 1-13.** This branch merged `origin/agent/r0-tv-receiver` at `dfed150`. Conflicts in `inbox.py` and `receiver.py` were resolved by taking #31's head (`O_NONBLOCK|O_NOFOLLOW`, unique `O_EXCL` tmp names, HMAC replay, `REPLAY_SECOND_EPOCH`, host-only bind, trial-dir lock, date-only erase lines). The adapter's earlier FIFO-only patch is superseded. The second-epoch notice reads `receiver.log` counts written by that receiver. Inbox and counts files must be regular owner-only files or `read_rows` refuses.
7. **Withheld set not run**, by instruction. The runner command is in section 5.
8. **No live entry.** Proved with a fixture exception in tests, plus a test that the fixture cannot leak into the default runtime path.

## 8. Stack

- Branched off `agent/r0-tv-receiver` (PR #31). The pull request base should be `agent/r0-tv-receiver`.
- Merged `origin/agent/r0-pr1-sender` at `4503723` (PR #29 re-check 2). #29 fix3 (`b217a9f`) is not in #31 yet and was not merged into this branch independently.
- Merged `origin/agent/r0-tv-receiver` at `dfed150` (PR #31 Bedrock must-fixes 1-13).
- Merged `origin/agent/r0-gate-checker` at `216064c` (PR #30 re-check 3).
- Never rebased. No merge to main, no approval, no repo-settings change.

**Open interface dependencies.** #31 may still move (replay.json sizing, KILL, bind and lock). The adapter depends on `inbox.read_rows` / `purge` / `append_erase`, date-only erase lines, owner-only regular files, and `receiver.log` counts that name `REPLAY_SECOND_EPOCH` separately from `REPLAY`. #30 may still tighten `owner_words_source`; the src validator is a copy and will need another sync if those rules change again. #29 fix3 is an upstream stack dependency via #31, not merged here.

Facts about how this was built: offline; no Home Assistant, credentials, Mac, VM or household data; the live gate was not written; WITHHELD was not opened. This document authorizes nothing live.
