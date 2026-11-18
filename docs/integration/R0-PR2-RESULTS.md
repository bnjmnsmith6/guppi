# R0-PR2 results: local receiver (offline)

**Status: proposed, 2026-11-18 America/Chicago.** This builds R0-PR2 as scoped in
[`R0-TV-READONLY-SPEC.md`](R0-TV-READONLY-SPEC.md) section 9, table row R0-PR2. It is stacked on
[PR #29](https://github.com/bnjmnsmith6/guppi/pull/29) (R0-PR1, merged into this branch at `2b69b45`) and should be
reviewed after #29 merges.

**What was used:**
- Offline only: synthetic fixtures and throwaway test keys generated in tests.
- Sockets only on loopback, and only in tests marked `r0_loopback` under `unshare -rn`.
- No Home Assistant, household network, Mac, VM or household data.

**Not wired into GUPPI:**
- no kernel registration
- no live bind on a host-only address
- the gate file is untouched

**This authorizes nothing live.** Going live still needs the owner's separate final sign-off.

**Owner choices.** The owner confirmed "Defaults OK for all 14 GUPPI setup choices" (2026-11-18, 1:45 PM CT). This PR uses
C2 (host-only bind plus a bind-address test), C5 (48 h inbox; the 7-day post-trial delete is enforced at startup), and
the shared limits in `src/guppi/r0/defaults.py`.

## 1. What is in it

| File | What |
|---|---|
| `src/guppi/r0/kill.py` | Fail-closed kill: any `KILL` entry (file, empty, directory, symlink, unreadable) means stop. Adapter-stop and live-answer wording are exposed. `request_stop` writes a `KILL` file. |
| `src/guppi/r0/inbox.py` | Inbox JSONL of accepted readings only. Purge at start and on every append (no scheduler). A purge that removes anything writes one counts-only erase record: date, files removed, records removed, bytes. No content, no ids, no states. |
| `src/guppi/r0/receiver.py` | Loads owner-only key and config, refuses to start on a bad key, a two-entity config, a wildcard, multicast or non-literal bind, a missing trial directory, or an expired trial (including exactly 7 days after trial end). Listens only on the configured address. Constant 204 with an empty body for accept, drop, or kill. Computes `requests_last_minute` and always passes it to `verify`. The signature header is passed through; the verifier compares names case-insensitively (`X-guppi-r0-sig` from urllib). Drops `sent_at` more than 10 minutes ahead as `CLOCK_SKEW` (defense in depth once #29's verifier does the same). Persists epoch, seq, reset count and replay hashes in `replay.json` so the epoch-reset limit and the replay window survive a restart. A damaged replay file refuses to start. No HTTP client, no outbound connect. |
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

Follow-up tests in `test_r0_receiver_followup.py` also cover durable replay and epoch-reset, the 10-minute future bound, the required rate argument, 4096/4097 config size, the 7-day expiry edge, exact `files_removed`, and owner-only modes on the erase and replay files.

## 3. Tests run

- `tests/device_intelligence/r0`: 409 collected and passed (80 of them are R0-PR2 receiver tests; the rest come from PR #29 on this stacked branch), under `unshare -rn` with loopback raised for the `r0_loopback` HTTP tests.
- Product suite excluding `tests/agent_ops`, under `unshare -rn`: **2952 passed, 1 skipped** (`tests/test_contract_stability.py`: the freeze tag is not available in this checkout). `tests/agent_ops` fails in this Python 3.13 / pytest 9.2 environment the same way it fails on a clean `main`; CI uses Python 3.11 and is the authority for those tests.

## 4. Mutation pass

Independent operator-swap, boolean-swap, literal-increment, if-false, raise-to-pass, and return-flip mutants on `kill.py`, `inbox.py` and `receiver.py`.

The mechanical run produced 197 candidates, of which 33 were no-ops (the edit left the text unchanged). Class methods were visited twice, so the raw 109-killed / 55-survived split over-counts. Deduped by `(file, mutant label)` there were **107 unique real mutants**. After a recheck that included the follow-up pins, **92 were killed** and **15 survived**. A later pin of the three unreached post-bind checks (bind `OSError`, skip of the `getsockname` mismatch test, and raise-to-pass on that mismatch) brings the unique count to **95 killed** and **12 survived**.

The 15 survivors, classified:

Equivalent or redundant:

- `read_rows` / `_age` / `purge` early-return `if not ...` forced false: the next path still skips empty lines, non-strings, or empty inboxes.
- `purge` `removed_bytes` starts at 1 instead of 0: tests pin `bytes > 0`, not the exact total.
- `read_owner_only` `os.read(..., MAX_FILE + 1)` to `+ 2`: the size is already checked against `MAX_FILE`.
- `from_config` `"bind" if type(port) is int else "config"`: tests accept either word.
- `handle` 60-second `_times` prune (`<` vs `<=`, 60 vs 61): the rate passed to `verify` is computed by `requests_in_last_minute`, not by this prune.
- `handle` skip of the receiver-side future bound: after #29's verifier, a body more than 10 minutes ahead is already `CLOCK_SKEW` before this check. The check is defense in depth.
- `SO_REUSEADDR` 1 vs 2, and `listen(8)` vs 9: both are valid socket arguments; behaviour is unchanged.

Previously unreached (now pinned by `test_bind_oserror_refuses_and_closes_the_socket` and `test_getsockname_mismatch_refuses_and_does_not_listen`; not dead code):

- `bind()` `OSError` → pass would leak a `Bad file descriptor` instead of `RefuseToStart`.
- `getsockname()` mismatch skip would listen on the address the kernel reported (`0.0.0.0` in the test).
- `getsockname()` mismatch raise-to-pass would close the socket and then call `listen` on it.

Weak residual (now pinned, not re-run through the mutator):

- `append_erase` mode `0o600` incremented to `0o601`. `test_erase_and_replay_files_are_owner_only` was added to refuse any group/other bits.

The mutator never touches module-level constants.

## 5. Deviations from the spec

1. **Future bound (CLOCK_SKEW).** Spec 3.3 step 11 accepted a `sent_at` any amount ahead and only flagged `CLOCK_AHEAD` past 60 s. A body dated days ahead would then replay on a fresh receiver after the 48 h hash window. The receiver drops `sent_at` more than 10 minutes ahead as `CLOCK_SKEW` and does not store it. Exactly 10 minutes ahead is still accepted and flagged `CLOCK_AHEAD`. This matches Bedrock's PR1 re-check must-fix 5 and the verifier change in PR #29. Recorded as a deviation, not a silent change.
2. **Durable epoch-reset and replay state.** The spec's "at most one epoch reset per receiver run" was in-memory. After a restart, a second new epoch would have been accepted, and the same body could be replayed. The receiver now writes `replay.json` (owner-only, atomic) and restores it at start. A second new epoch after a restart is `REPLAY`. A damaged or unreadable `replay.json` refuses to start (`replay` or `config`).
3. **`requests_last_minute` is always passed.** The receiver computes the per-minute count and always passes it to `verify`. After PR #29 the argument is required, with no fail-open default.
4. **Signature header is read case-insensitively.** urllib may send `X-guppi-r0-sig`; the verifier compares header names case-insensitively. The receiver passes the header list through as received.
5. **No kernel and no live host-only bind.** Tests bind on loopback only. Production bind-address checks still refuse wildcards, multicast, and any address other than the configured one.

## 6. What still needs the owner

- Review and merge of PR #29, then of this stacked PR.
- The C14 gate-file `owner_exceptions` entry, in the owner's own words, before R0-PR3 can start.
- A separate go-live sign-off. This PR authorizes nothing live.
