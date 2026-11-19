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
| R0-TV-14 | `test_r0_kill.py` (every KILL form, including unreadable; adapter and answer wording; handle drops and does not store; a stat error on the trial directory is treated as killed when the process cannot search it) |
| R0-TV-15 (receiver half) | `test_r0_receiver_start.py` (key and config loading, refuse-to-start) and `test_r0_receiver_http.py::test_r0_tv_15_accepted_signed_push_over_loopback_http` |
| R0-TV-16 | `test_r0_receiver_guards.py` (no HTTP client, no HA lib, no dynamic loading, no `socket.connect`; a planted `connect` is caught) |
| R0-TV-17 | `test_r0_receiver_http.py` (wildcard bind refused, constant 204, no outbound connect at runtime) |
| R0-TV-18 | `test_r0_receiver_http.py::test_r0_tv_18_kill_exits_the_server_within_5s` and the kill-while-ingesting HTTP test |
| R0-TV-19 (inbox part) | `test_r0_inbox_purge.py` (append, 48 h purge at start and on append, exact 48 h boundary) |
| R0-TV-20 | `test_r0_inbox_purge.py` (counts-only receiver and erase logs; a planted entity or state is caught by the scanner) |
| R0-TV-27 | `test_r0_receiver_start.py` (wildcard or non-literal bind refused; port bounds) and `test_r0_receiver_followup.py` (port 1 and 65535 accepted; multicast refused) |
| R0-TV-32 (receiver part) | `test_r0_kill.py` and `test_r0_receiver_http.py` (no inbox record after kill; kill while ingesting); follow-up: kill between verify and append does not store |

Follow-up tests in `test_r0_receiver_followup.py` also cover durable replay and epoch-reset, the 10-minute future bound, the required rate argument, 4096/4097 config size, the 7-day expiry edge, exact `files_removed`, and owner-only modes on the erase and replay files. Bedrock should-fixes S2 and S3 are in `test_r0_receiver_s2_s3.py` (always-present `CLOCK_SKEW` and `RATE` counts; the accepted-reading list, including while the lock is held). FIFO, bind-range, lock, HMAC replay, and KILL-at-start tests are in `test_r0_receiver_fifo.py` and `test_r0_receiver_bedrock_fix.py`.

## 3. Tests run

- `tests/device_intelligence/r0`: 492 collected and passed under `unshare -rn` with loopback raised for the `r0_loopback` HTTP tests, after Bedrock's must-fixes, S2/S3, and the merge of PR #29 at `a93ba28`.
- Product suite excluding `tests/agent_ops` was last recorded at **2952 passed, 1 skipped** on the earlier head; CI (Python 3.11) is the authority for `tests/agent_ops` and the product suite on this head. `tests/agent_ops` fails in this Python 3.13 / pytest 9.2 environment the same way it fails on a clean `main`.

## 4. Mutation pass

Widened mechanical AST mutator (comparison/boolean/not swaps, int+1 including focused module-level constants, if-false, raise-to-pass, return-bool flip, **statement deletion**, and **open-flag zeroing**). Focus includes the functions Bedrock listed as previously unmutated (`serve_forever`, `_service`, `_read_http`, `_atomic_write`, `write_counts_line`, `load_replay`, `save_replay`) plus the new loader/bind/lock helpers. Class methods are counted once (the earlier run double-visited them). Results are reported over **every unique mutant**, including the loader; nothing is omitted.

On the must-fix head (before S2/S3, which only added `list_accepted`, `owner_drop_summary`, and two always-present counts keys): **565 unique** real mutants (620 raw candidates, 49 no-ops). **360 killed**, **205 survived**, 0 timeouts. By file: kill.py 9/0, inbox.py 88 killed / 51 survived, receiver.py 263 killed / 154 survived.

Of the 205 survivors, 74 are statement deletions, 34 if-false, 29 int+1, 21 raise-to-pass, 19 comparison swaps, 17 boolean swaps, 7 open-flag zeros, 3 not-drops, and 1 return-bool. The densest functions are `_read_http` (40), `_state_from_payload` (23), module-level constants and flags (20), and `_atomic_write` (14). A large share are equivalent or in defensive branches that tests already cover by another path (timeout retries, log-write failure, leftover-tmp unlink errors, compact-form field checks after the MAC has already refused a bad file). This report does not claim they are all equivalent: 205 unique survivors remain after the widened operators, and the earlier 95/107 figure is obsolete because it omitted the loader and the new operators.

The 48-hour heartbeat test is excluded from each mutant's pytest run for time; it is in the regular suite.

## 5. Deviations from the spec

1. **Future bound (CLOCK_SKEW).** Spec 3.3 step 11 accepted a `sent_at` any amount ahead and only flagged `CLOCK_AHEAD` past 60 s. A body dated days ahead would then replay on a fresh receiver after the 48 h hash window. The receiver drops `sent_at` more than 10 minutes ahead as `CLOCK_SKEW` and does not store it. Exactly 10 minutes ahead is still accepted and flagged `CLOCK_AHEAD`. This matches Bedrock's PR1 re-check must-fix 5 and the verifier change in PR #29. Recorded as a deviation, not a silent change.
2. **Durable epoch-reset and replay state.** The spec's "at most one epoch reset per receiver run" was in-memory. After a restart, a second new epoch would have been accepted, and the same body could be replayed. The receiver now writes `replay.json` (owner-only, atomic, HMAC-integrity) and restores it at start. Digests are keyed (truncated HMAC-SHA256 under the same key file), not plain SHA-256. A second new epoch after a restart is `REPLAY_SECOND_EPOCH`, so R0-PR3 can tell the owner as spec 221 requires. A damaged, unreadable, missing-with-history, older-than-inbox, hand-edited, FIFO or symlink `replay.json` refuses to start (`replay`). Recovery is a manual erase-trial, not a silent reset.
3. **`requests_last_minute` is always passed.** The receiver computes the per-minute count and always passes it to `verify`. After PR #29 the argument is required, with no fail-open default.
4. **Signature header is read case-insensitively.** urllib may send `X-guppi-r0-sig`; the verifier compares header names case-insensitively. The receiver passes the header list through as received.
5. **No kernel, and host-only bind is only partially checkable offline.** Tests bind on loopback only. The receiver refuses a wildcard, multicast, broadcast or network address, and any bind that is not loopback or a unicast address in the documented host-only range `192.168.56.0/24` (VirtualBox default; optional `host_only_cidrs` may only narrow that allow-list). This is the honest option for R0-TV-27 / C2 / spec 230: the code now enforces "host-only range", not merely "equals the config". That the configured address is on a real VirtualBox host-only *interface* (and not some other interface that happens to have an address in that range) remains a go-live check.

6. **Tiny remaining kill window.** The last kill check runs after `save_replay` and immediately before the inbox append. A KILL that appears in that window can leave a stored digest without an inbox row. Starting with KILL set refuses to start; a slow client cannot hold the process past the 1 s connection deadline.

## 6. What still needs the owner

- Review and merge of PR #29, then of this stacked PR. #29 through Bedrock re-check 4 (POST pin for an absent `.method`, fresh pycache in the runner, shared `_leaks_paused` helper, S2/S3's receiver-side list and drop counts) is already merged into this branch at `73e3cad` (#29 head `a93ba28`).
- The C14 gate-file `owner_exceptions` entry, in the owner's own words, before R0-PR3 can start.
- A separate go-live sign-off, including that the configured bind address is actually on a host-only interface. This PR authorizes nothing live.
