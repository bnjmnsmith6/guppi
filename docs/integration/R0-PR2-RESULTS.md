# R0-PR2 results: local receiver (offline)

**Status: proposed, 2026-11-18 America/Chicago.** This builds R0-PR2 as scoped in
[`R0-TV-READONLY-SPEC.md`](R0-TV-READONLY-SPEC.md) section 9, table row R0-PR2. It is stacked on
PR #29 (R0-PR1, merged into this branch most recently at `73e3cad`, #29 head `a93ba28`; earlier merges `2f99542` / `8203c3c`, `cf77a80` / `b217a9f`, and `1404798` / `4503723`) and should be
reviewed after #29 merges. (An earlier draft of this file cited `2b69b45`, which was an intermediate #29 commit, not the merge-base recorded in the packed commit list.)

**What was used:**
- Offline only: synthetic fixtures and throwaway test keys generated in tests.
- Sockets only on loopback, and only in tests marked `r0_loopback` under `unshare -rn`.
- No Home Assistant, household network, Mac, VM or household data.

**Not wired into GUPPI:**
- no kernel registration
- no live bind on a host-only address
- the gate file is untouched

**This authorizes nothing live.** Going live still needs the owner's separate final sign-off.

**Owner choices.** "Defaults OK for all 14 GUPPI setup choices" was relayed by Grok Bot at 1:45 PM CT America/Chicago on 2026-11-18, as the owner's confirmation of C1–C14 only. This PR uses
C2 (host-only bind plus a bind-address test), C5 (48 h inbox; the 7-day post-trial delete is at Chicago midnight, enforced at start and while running, including when a KILL file exists), and
the shared limits in `src/guppi/r0/defaults.py`.

## 1. What is in it

| File | What |
|---|---|
| `src/guppi/r0/kill.py` | Fail-closed kill: any `KILL` entry (file, empty, directory, symlink, unreadable) means stop. Adapter-stop and live-answer wording are exposed. `request_stop` writes a `KILL` file. |
| `src/guppi/r0/inbox.py` | Inbox JSONL of accepted readings only. Purge at start and on every append (no scheduler). Drops records older than 48 h, future-dated rows, and non-object lines. Leftover `*.tmp` names in the trial folder are unlinked without following symlinks. A purge that removes anything writes one counts-only erase record: calendar date only (no time of day), files removed, records removed, bytes. No content, no ids, no states. Opens use `O_NONBLOCK|O_NOFOLLOW` and unique `O_EXCL` tmp names, and refuse anything that is not a regular owner-only file. `list_accepted` returns every retained reading as `seq`, `kind`, `state`, and receipt time, in order, and can be called on the inbox path without the receiver lock (go-live check 4). |
| `src/guppi/r0/receiver.py` | Loads owner-only key and config, refuses to start on a bad key, a two-entity config, a bind outside the documented host-only range, a missing trial directory, a KILL entry already present, a second receiver on the same trial folder (`flock` on `receiver.lock`), or an expired trial (including exactly 7 days after trial end). If that erase instant passes while the receiver is already running, the next request is refused as `EXPIRED`, inbox and replay data are purged, a date-only erase line is written, and `serve_forever` exits cleanly. The trial+7 erase always runs, including when a KILL file is already present; KILL stops intake, never deletion. The erase instant is Chicago midnight of the trial_end date plus 7 days, the same cutoff as the adapter (UTC midnight is 6:00 PM CT the day before). Bind allow-list, checked offline: IPv4 loopback (`127.0.0.0/8`) or a unicast address in VirtualBox's default host-only network (`192.168.56.0/24`). Wildcard, multicast, broadcast, and network addresses, and any address outside that range (including RFC1918 LAN addresses such as `10.77.0.5`), are refused. That the configured address is actually attached to a VirtualBox host-only *interface* cannot be proven offline and remains a go-live check. Constant 204 with an empty body for every handled request. Computes `requests_last_minute` and always passes it to `verify`. The signature header is passed through; the verifier compares names case-insensitively. Drops `sent_at` more than `AHEAD_MAX` (10 minutes) ahead as `CLOCK_SKEW`. Persists epoch, seq, reset count and compact HMAC-SHA256 body digests (same key file) in `replay.json`, with a 48 h prune and a 256 KiB cap sized for 48 h of heartbeats plus margin, so the epoch-reset limit and the replay window survive a restart. A missing or older `replay.json` refuses to start when the trial already has history (inbox, counts log, or erasures); a file that fails its HMAC, is truncated, is a FIFO or symlink, or is group/other-readable also refuses. Recovery is a documented manual erase-trial, not a silent reset. A second new epoch is `REPLAY_SECOND_EPOCH`. The last kill check is immediately before the inbox append (after `save_replay`); a KILL already set at start refuses to start, with no 5 s grace. Each connection has a 1 s deadline and a mid-read kill check. The listen socket is closed before the counts line is written. The counts line always includes `CLOCK_SKEW` and `RATE` drop counts, including zero; `owner_drop_summary` reports the same two numbers. `list_accepted` lists every retained accepted reading for go-live check 4. No HTTP client, no outbound connect. |
| `tests/device_intelligence/r0/conftest.py` | Pauses the DI-0 offline audit hook only for tests marked `r0_loopback`. |
| `tests/device_intelligence/r0/r0_receiver_util.py` | Shared helpers for signed bodies, a controllable clock, and a loopback HTTP client. |

## 2. Spec test map

| Spec id | Test(s) |
|---|---|
| R0-TV-14 | `test_r0_kill.py` (every KILL form, including unreadable; adapter and answer wording; handle drops and does not store; a stat error on the trial directory is treated as killed when the process cannot search it) and `test_r0_receiver_fix4.py` (a missing or replaced trial folder is K2 for the running receiver; writes go through the held folder) |
| R0-TV-15 (receiver half) | `test_r0_receiver_start.py` (key and config loading, refuse-to-start) and `test_r0_receiver_http.py::test_r0_tv_15_accepted_signed_push_over_loopback_http` |
| R0-TV-16 | `test_r0_receiver_guards.py` (no HTTP client, no HA lib, no dynamic loading, no `socket.connect`; a planted `connect` is caught) |
| R0-TV-17 | `test_r0_receiver_http.py` (wildcard bind refused, constant 204, no outbound connect at runtime) |
| R0-TV-18 | `test_r0_receiver_http.py::test_r0_tv_18_kill_exits_the_server_within_5s` and the kill-while-ingesting HTTP test |
| R0-TV-19 (inbox part) | `test_r0_inbox_purge.py` (append, 48 h purge at start and on append, exact 48 h boundary) |
| R0-TV-20 | `test_r0_inbox_purge.py` (counts-only receiver and erase logs; a planted entity or state is caught by the scanner) |
| R0-TV-27 | `test_r0_receiver_start.py` (wildcard or non-literal bind refused; port bounds) and `test_r0_receiver_followup.py` (port 1 and 65535 accepted; multicast refused) |
| R0-TV-32 (receiver part) | `test_r0_kill.py` and `test_r0_receiver_http.py` (no inbox record after kill; kill while ingesting); follow-up: kill between verify and append does not store |

Follow-up tests in `test_r0_receiver_followup.py` also cover durable replay and epoch-reset, the 10-minute future bound, the required rate argument, 4096/4097 config size, the 7-day expiry edge, exact `files_removed`, and owner-only modes on the erase and replay files. Bedrock should-fixes S2 and S3 are in `test_r0_receiver_s2_s3.py` (always-present `CLOCK_SKEW` and `RATE` counts; the accepted-reading list, including while the lock is held). FIFO, bind-range, lock, HMAC replay, and KILL-at-start tests are in `test_r0_receiver_fifo.py` and `test_r0_receiver_bedrock_fix.py`.

Fix4 tests in `test_r0_receiver_fix4.py` cover the erase-then-mkdir race (Bedrock fix3 delta B1 / K2): a missing or replaced trial folder is treated as killed, inbox and `replay.json` writes go through the held folder, a 10-loop `stop`, `erase-trial`, `mkdir`, then push leaves the new folder empty and the old run exits, and a second receiver after the reset is the only writer. They also pin that `_received_before` returns false when `saved_at` is missing, that the boundary helper does not swallow a timeout or a bad HTTP reply, and that an explicit `null` `host_only_cidrs` is a config refusal.

## 3. Tests run

- Full product suite at `6fc1809` (code head of fix4 is `6429aae`; later commits on this head are tests and docs only), under `unshare -rn` with loopback raised, Python 3.11, own TMPDIR: **4107 passed**, EXIT 0, 656.22 s. CI workflow `tests` (Python 3.11) at `6fc1809`: **4107 passed** in 431.70 s, success, [run 44477164582](https://github.com/bnjmnsmith6/guppi/actions/runs/44477164582), finished 2026-11-19 1:14 AM CT. A later docs-only commit on this branch does not change tests; its CI run is recorded on the PR and in the fix4 pack.
- Combined local preview (never pushed) of receiver `e4cca3d` plus adapter `b78574e`: **4225 passed**, EXIT 0, 778 s. One conflict, in `R0-DECISION-LOG.md` (both sides appended at the end), resolved as a union. That preview does not include fix4 or later #35 commits and is only a rough signal.
- Earlier figures of 4082 passed (fix3 at `e4cca3d`) and of 492 R0 tests / 2952 passed are superseded by the 4107-passed full suite above for this head.

## 4. Mutation pass

Widened mechanical AST mutator (comparison/boolean/not swaps, int+1 including focused module-level constants, if-false, raise-to-pass, return-bool flip, **statement deletion**, and **open-flag zeroing**). Focus includes the functions Bedrock listed as previously unmutated (`serve_forever`, `_service`, `_read_http`, `_atomic_write`, `write_counts_line`, `load_replay`, `save_replay`) plus the new loader/bind/lock helpers. Class methods are counted once (the earlier run double-visited them). Results are reported over **every unique mutant**, including the loader; nothing is omitted.

On the must-fix head (before S2/S3, which only added `list_accepted`, `owner_drop_summary`, and two always-present counts keys): **565 unique** real mutants (620 raw candidates, 49 no-ops). **360 killed**, **205 survived**, 0 timeouts. By file: kill.py 9/0, inbox.py 88 killed / 51 survived, receiver.py 263 killed / 154 survived.

Of the 205 survivors, 74 are statement deletions, 34 if-false, 29 int+1, 21 raise-to-pass, 19 comparison swaps, 17 boolean swaps, 7 open-flag zeros, 3 not-drops, and 1 return-bool. The densest functions are `_read_http` (40), `_state_from_payload` (23), module-level constants and flags (20), and `_atomic_write` (14). A large share are equivalent or in defensive branches that tests already cover by another path (timeout retries, log-write failure, leftover-tmp unlink errors, compact-form field checks after the MAC has already refused a bad file). This report does not claim they are all equivalent: 205 unique survivors remain after the widened operators, and the earlier 95/107 figure is obsolete because it omitted the loader and the new operators.

The 48-hour heartbeat test is excluded from each mutant's pytest run for time; it is in the regular suite.

**How "unique" is counted (Bedrock whole-branch recheck of `b3f0e7a`).** The `unique` count in the mutation runs up to `b3f0e7a` groups raw mutants **by label** (file, function, operator, line, detail), not by mutated source. A label can cover two different mutated files (for example two `Is` checks on one line), and two labels can produce the same file (a nested function visited twice). At `b3f0e7a`: **unique by label 726 / 827 (87.79%)**, **unique by mutated source 727 / 829 (87.70%)** (Bedrock's count), **raw 733 / 835 (87.78%)**. No survivor was hidden by the grouping: every label that merged two sources had the same status for both. From fix3 on, the mutator reports all three counts; see section 4a.

## 4a. Mutation pass (fix3, head `e4cca3d`)

Same mutator family as section 4, now also focusing `src/guppi/r0/dates.py` and running the fix3 and pin test files. The mutator reports three counts. No-ops (mutants that parse to the original) are excluded from both sides of every ratio. The 48-hour heartbeat test is still omitted from each mutant's pytest run for time; it is in the regular suite. 14 workers, 90 s timeout per mutant, each mutant under `unshare -rn`, per-worker TMPDIR. Run finished 2026-11-19 12:30 AM CT on `e4cca3d`.

- **Unique by label** (file, function, operator, line, detail): **733 killed / 879** (83.39%). 142 survived, 4 timed out.
- **Unique by mutated source**: **735 killed / 882** (83.33%). 143 survived, 4 timed out.
- **Raw**: **741 killed / 888** (83.45%). 143 survived, 4 timed out. 82 no-ops were generated and excluded (970 candidates in total).

By file, unique by label: `kill.py` 11/11 killed; `dates.py` 6/6 killed; `inbox.py` 179 killed / 12 survived; `receiver.py` 537 killed / 130 survived / 4 timed out.

Of the 146 unique-by-label survivors and timeouts, 55 are statement deletions, 27 if-false, 21 int+1, 20 comparison swaps, 10 raise-to-pass, 7 boolean swaps, 4 return-bool, and 2 open-flag zeros. The densest functions are `_read_http` (19), `serve_forever` (15), `_expire_purge` (14), `load_replay` (10), and `save_replay` (8, including all 4 timeouts). The four timeouts are all in `save_replay`: `cmp:369:Lt`, `int+1:370:2`, `del-stmt:373:Assign`, `del-stmt:375:Assign`. This report does not claim the survivors are equivalent.

Compared with `b3f0e7a` (726/827 unique by label, 87.79%), the ratio is lower for two reasons, not one. (1) **The old 87.79% was inflated by kills that came from the flaky serve test** that fix3 made honest: matched by function, operator and source text against `b3f0e7a`, 37 mutants went from killed to survived (10 went the other way). Bedrock hand-applied 4 of the 37 and confirmed they survive the fix3 test list; 3 of those 4 also survive at `b3f0e7a` with the old list, and the 4th (the shutdown flag) was killed only by the flaky test. (2) fix3 added new sites: `dates.py` and new receiver branches (no mkdir of the trial folder, MAC'd save time, strict `host_only_cidrs` / `trial_end`), 54 new keys, 43 killed and 11 survived. The denominator growth comes from those new sites, not from dropped kills. All sites are included; scores are not padded. The full survivor list is in the fix3 pack.


## 4b. Mutation pass (fix4, head `6fc1809`, sources at `6429aae`)

Same mutator family as section 4a, now also running `test_r0_receiver_fix4.py`. 12 workers, 90 s timeout per mutant, each mutant under `unshare -rn`, per-worker TMPDIR. Official run finished 2026-11-19 1:55 AM CT on `6fc1809`. Source sha256 of `kill.py`, `inbox.py`, `receiver.py`, and `dates.py` at that head match the branch (code last changed in `6429aae`).

The mutator still labels any nonzero pytest exit as "killed". That is not the honest score. A kill is counted only when pytest exits 1 with a real `FAILED` test. Exit 2, import-time and collection errors, and tmp `FileNotFoundError` are reported as global or invalid and treated as survivors in the honest score. Timeouts stay timeouts (survivors). All 775 official "killed" rows were re-run with output captured to classify them.

- **Honest unique by label**: **765 killed / 937** (81.64%). 164 survived, 2 global/invalid, 6 timed out.
- **Honest unique by mutated source**: **767 killed / 941** (81.51%). 166 survived, 2 global/invalid, 6 timed out.
- **Honest raw**: **773 killed / 947** (81.63%). 166 survived, 2 global/invalid, 6 timed out. 89 no-ops were generated and excluded (1036 candidates in total).

The mutator's any-nonzero figures were 2 higher on each killed count (raw 775/947, label 767/937, source 769/941): both extras were exit 2 at collection, `NameError` from a module-level statement deletion (`inbox.py` `<module>:del-stmt:32:Assign` on `_DISK_FULL`, `receiver.py` `<module>:del-stmt:43:Assign` on `MAX_FILE`). No official kill was a tmp `FileNotFoundError` (per-worker TMPDIR held). Those 2 are survivors in the honest score.

By file, unique by label, honest: `dates.py` 6/6 killed; `kill.py` 24 killed / 5 survived; `inbox.py` 197 killed / 29 survived / 1 global; `receiver.py` 538 killed / 130 survived / 1 global / 6 timed out.

Of the 172 unique-by-label survivors, timeouts and global/invalid rows: 62 are statement deletions, 31 if-false, 25 int+1, 23 comparison swaps, 12 raise-to-pass, 10 boolean swaps, 6 return-bool, 2 open-flag zeros, and 1 not-drop. The densest functions are `_read_http` (19), `serve_forever` (16), `_expire_purge` (14), `purge` (10), `load_replay` (10), and `save_replay` (8, including 4 of the 6 timeouts). The six timeouts: `save_replay` `cmp:371:Lt`, `int+1:372:2`, `del-stmt:375:Assign`, `del-stmt:377:Assign` (the same four sites as fix3, line numbers shifted by the fix4 edits); plus `_apply_expiry:ret-bool:617` and `serve_forever:del-stmt:785:Expr`. This report does not claim the survivors are equivalent. The full list is in the fix4 pack.

Five unique-by-label honest kills, chosen with a fixed seed (`0x31F4`) from the classified set, were hand-applied and each was killed by a behavioural test (pytest exit 1, a `FAILED` test, not a collection or import error):

| Mutant | Test that killed it |
|---|---|
| `inbox.py` `_present_at:del-stmt:91:Expr` | `test_r0_receiver_followup.py::test_kept_records_do_not_write_an_erase_line_and_files_removed_is_exact` |
| `receiver.py` `_cidrs_shape_ok:if-false:131:` | `test_r0_receiver_mut_kill.py::test_valid_bind_ipv6_and_non_strings_are_false_not_errors` |
| `receiver.py` `save_replay:del-stmt:360:Assign` | `test_r0_kill.py::test_r0_tv_14_handle_drops_and_does_not_store` |
| `receiver.py` `_read_http:if-false:871:` | `test_r0_receiver_mut_kill.py::test_read_http_defaults_complete_a_request_and_honor_should_stop` |
| `receiver.py` `bind_listen:raise:753:pass` | `test_r0_receiver_http.py::test_getsockname_mismatch_refuses_and_does_not_listen` |

Compared with fix3 at `e4cca3d` (733/879 unique by label, 83.39% official), the honest ratio is lower because fix4 added sites in `kill.py` (folder identity) and in inbox and receiver writes through the held folder. Scores are not padded. The old 87.79% at `b3f0e7a` was inflated by flaky-test kills, as recorded in section 4a.

## 5. Deviations from the spec

1. **Future bound (CLOCK_SKEW).** Spec 3.3 step 11 accepted a `sent_at` any amount ahead and only flagged `CLOCK_AHEAD` past 60 s. A body dated days ahead would then replay on a fresh receiver after the 48 h hash window. The receiver drops `sent_at` more than 10 minutes ahead as `CLOCK_SKEW` and does not store it. Exactly 10 minutes ahead is still accepted and flagged `CLOCK_AHEAD`. This matches Bedrock's PR1 re-check must-fix 5 and the verifier change in PR #29. Recorded as a deviation, not a silent change.
2. **Durable epoch-reset and replay state.** The spec's "at most one epoch reset per receiver run" was in-memory. After a restart, a second new epoch would have been accepted, and the same body could be replayed. The receiver now writes `replay.json` (owner-only, atomic, HMAC-integrity) and restores it at start. Digests are keyed (truncated HMAC-SHA256 under the same key file), not plain SHA-256. A second new epoch after a restart is `REPLAY_SECOND_EPOCH`, so R0-PR3 can tell the owner as spec 221 requires. A damaged, unreadable, missing-with-history, older-than-inbox, hand-edited, FIFO or symlink `replay.json` refuses to start (`replay`). Recovery is a manual erase-trial, not a silent reset.
3. **`requests_last_minute` is always passed.** The receiver computes the per-minute count and always passes it to `verify`. After PR #29 the argument is required, with no fail-open default.
4. **Signature header is read case-insensitively.** urllib may send `X-guppi-r0-sig`; the verifier compares header names case-insensitively. The receiver passes the header list through as received.
5. **No kernel, and host-only bind is only partially checkable offline.** Tests bind on loopback only. The receiver refuses a wildcard, multicast, broadcast or network address, and any bind that is not loopback or a unicast address in the documented host-only range `192.168.56.0/24` (VirtualBox default; optional `host_only_cidrs` may only narrow that allow-list). This is the honest option for R0-TV-27 / C2 / spec 230: the code now enforces "host-only range", not merely "equals the config". That the configured address is on a real VirtualBox host-only *interface* (and not some other interface that happens to have an address in that range) remains a go-live check.

6. **Tiny remaining kill window.** The last kill check runs after `save_replay` and immediately before the inbox append. A KILL that appears in that window can leave a stored digest without an inbox row. Starting with KILL set refuses to start; a slow client cannot hold the process past the 1 s connection deadline.
7. **The receiver never creates the trial folder (fix3, Bedrock N1; corrected in fix4).** `r0 erase-trial` deletes the trial folder. A receiver that was still exiting used to recreate it to write its counts line, and the next start then refused (`replay`). Since fix3 no receiver write makes a folder: writes refuse when the folder is missing. **Correction:** up to fix3 this item said the receiver "writes nothing after an erase, even into a fresh folder the owner has already made at the same path". At fix3 (`e4cca3d`) that was true **only for the counts line**, which was opened relative to the folder the run started in. The inbox and `replay.json` were still written by path, and the kill check only looked for a KILL entry by path, so a fast `r0 stop && r0 erase-trial && mkdir <trial>` (well under the 0.25 s idle tick) left the old receiver running: it answered pushes and wrote `inbox.jsonl` and `replay.json` into the new folder (Bedrock fix3 delta, blocker B1; already present in `b3f0e7a`). Fixed in fix4, see item 10. From fix4 on the sentence holds for every receiver write.
8. **First push of a new epoch whose inbox append fails (fix3, Bedrock N3).** `replay.json` now also carries its MAC'd save time. At start, an inbox row from another epoch after the file's own rows only counts as newer than the file when it was received at or after that save time. So a disk-full append (or a KILL in the tiny window) on the first push of a new epoch no longer causes a false `replay` refusal on the next start, while a restored older file is still refused. A file without the save time keeps the old, stricter rule.
9. **Config reading (fix3, Bedrock N6, N7).** `host_only_cidrs` must be one CIDR string or a list of CIDR strings; anything else is `RefuseToStart("config")`, never a `TypeError`. **Behaviour change:** an explicit `"host_only_cidrs": null` is now refused too (before fix3 it was read as "key absent" and the default range applied). Leave the key out to use the default range. `trial_end` must be exactly `YYYY-MM-DD` in ASCII digits and is then read with `date.fromisoformat`, the reading the adapter uses on the gate entry (`guppi.r0.dates.parse_trial_end`). Texts like `2026-12-2` or `2026-1-02`, which the old `strptime` read and the adapter refuses, are now refused. **Follow-up for #35:** the adapter (and `exception_check`) should call the same `parse_trial_end`, and the receiver and adapter should check at start that their two dates agree (Bedrock N7). That needs adapter edits, so it is not done in #31.

10. **A missing or replaced trial folder is K2 for the running receiver (fix4, Bedrock fix3 delta B1).** The receiver keeps a handle on the trial folder it started in (`dir_fd`). `kill.is_killed(trial_dir, dir_fd=...)` now counts as killed: a KILL entry (looked up in the held folder), a missing trial path, a trial path whose `st_dev`/`st_ino` differ from `fstat(dir_fd)`, or a held folder that has been removed. The receiver uses this at start, before and after verify in `handle`, in the serve loop and in the read deadline, so after `stop, erase-trial, mkdir` the old run drops pushes as `KILLED` and exits within one 0.25 s idle tick. Every inbox and `replay.json` read, write, rename, chmod and tmp clean-up, and the trial+7 expiry unlinks, go through that handle (openat-style, `O_NOFOLLOW` kept), never by path, so even a folder swap after the last check cannot land a file in the new folder: the write fails closed (`ENOENT` in the removed folder). A second receiver on the same unreplaced folder is still refused (`lock`); after a reset the new receiver is the only one that writes the new folder. The path-only form `kill.is_killed(trial_dir)` used by the adapter and `erase-trial` is unchanged. Not offline-provable: the identity check relies on the filesystem giving stable `st_dev`/`st_ino` for a held directory (true for local Linux filesystems; a network filesystem is out of scope for the trial).

11. **An oversize body gets the same 204 with a normal close (hidden set 3, C02).** Bedrock's hidden set 3 saw fewer constant replies than expected after oversize bodies. Cause, reproduced offline on loopback at `282f451`: the receiver reads at most 1025 body bytes, so for a larger body it closed the connection with bytes still unread, and Linux answers that close with a TCP reset. The client received the 204 bytes and then `ConnectionResetError` (a client that reads late can lose the 204 entirely). That is a product behavior, not a test-transport artifact, and it made a `TOO_LARGE` drop distinguishable from other drops. Fix: after reading the capped body, the receiver reads and discards the rest of the declared body, up to `DRAIN_MAX_BYTES` (64 KiB) and only within the existing 1 s connection deadline, then sends the same 204 and closes normally. Nothing more is parsed or stored. Red first: `tests/device_intelligence/r0/test_r0_receiver_hidden3.py` (8 of 9 failed at `282f451`, 9 passed after). **Stated limit:** a body declared larger than 64 KiB, or one still arriving at the 1 s deadline, can still end in a reset. That reveals only the size, which the sender already knows, and never a verification outcome; the HA sender never sends more than about 250 bytes.

## 6. What still needs the owner

- Merge of this stacked PR into `main` (currently `af93d98`, which already includes #29, #32, #30 and #28). Merge of adapter follow-up #35 into `agent/r0-tv-receiver`, then a combined #31, is the owner's call; a local combined preview of receiver `e4cca3d` plus adapter `b78574e` (never pushed) is recorded in section 3.
- The C14 gate-file `owner_exceptions` entry, in the owner's own words, after the January 4 gate date, before R0-PR3 can start.
- A separate go-live sign-off, including that the configured bind address is actually on a host-only interface. This PR authorizes nothing live. A passing test, a merge, or a mutation score is not authorization for real-world use.
