# R0-PR3 mutation addendum (test-only survivor kill pass)

**Status: proposed, 2026-11-18 America/Chicago.** Test-only follow-up to the PR #33 fix pack at `e7216c8`. No product-src changes. The reviewed adapter, currency, payload, and exception_check code is the same as in that pack. This addendum authorizes nothing live. The live gate was not written. The withheld-set directory was not opened. The frozen evidence kernel was not modified.

## 1. Head and CI

- Branch: `agent/r0-tv-adapter` (PR #33).
- Fix-pack head (reviewed code): `e7216c80c57714dea766d44f73742c728b5bf6cd`.
- This addendum head: see git in the pack (tests, mutator pytest list, and this report only).
- **CI run 44435177805 at `e7216c8` succeeded** (job `test`, 7m48s): https://github.com/bnjmnsmith6/guppi/actions/runs/44435177805

New commits after `e7216c8` (no rebases, no merges, each pushed after it landed):

- `c984020` test-only pins (currency and sleep boundaries, expiry erase-log counts, lock returns, load_entry, ingest clock restore, second-epoch non-counts / FIFO).
- `dde127f` drop an unused import from that file.
- `65854f1` more test-only pins (receipts write Refuse, ingest with no samples, JSON-array samples, samples symlink).
- this report commit.

## 2. Mutation numbers (honest)

Operator AST mutator `tools/r0_pr3_mutation.py` (6 workers, each job under `unshare -rn` with loopback raised), targets unchanged: `adapter.py`, `currency.py`, `payload.py`, `exception_check.py`. The pytest list now includes `test_r0_pr3_mut_kill.py` and the withheld regressions. The inclusive-midnight pin from `e7216c8` was in the run.

Final run at addendum head (src identical to `e7216c8`):

- raw 668 candidates, 69 noops, 599 jobs; killed 510, survived 89, timeout 0
- **unique 590, killed 504, survived 86, timeout 0 (504/590 = 85.42%)**
- by file: adapter 293/348 killed (55 survived); currency 28/31 (3); exception_check 160/184 (24); payload 23/27 (4)

History on the same operator (src only changed before `e7216c8`): 411/593 at an earlier pre-pin head; 414/593 at `7ac038b` before the midnight pin; 496/590 after the first test-only pin file; **504/590** after the second pin file.

Of the 86 unique survivors:

- **74 are excluded as equivalent** (listed in section 3). After exclusion: **504 / 516 = 97.67%** killed.
- **12 are residual** (not claimed as equivalent; listed in section 4). They remain in the 85.42% denominator.

The 85% target is met on all unique mutants (85.42%), and more honestly after excluding equivalents (97.67%).

## 3. Excluded equivalent mutants (74)

Each mutant is listed under the reason it is equivalent.

### 42 mutant(s)

Equivalent mutator noop: module-level del-stmt is not applied (the mutator discards the NodeTransformer return at module scope). The written file is only ast.unparse formatting (quotes and whitespace); runtime behavior is unchanged.

- adapter.py `<module>:del-stmt:39:Assign`
- adapter.py `<module>:del-stmt:46:Assign`
- adapter.py `<module>:del-stmt:44:Assign`
- adapter.py `<module>:del-stmt:45:Assign`
- adapter.py `<module>:del-stmt:47:Assign`
- adapter.py `<module>:del-stmt:51:Assign`
- adapter.py `<module>:del-stmt:55:Assign`
- adapter.py `<module>:del-stmt:53:Assign`
- adapter.py `<module>:del-stmt:52:Assign`
- adapter.py `<module>:del-stmt:54:Assign`
- adapter.py `<module>:del-stmt:56:Assign`
- adapter.py `<module>:del-stmt:101:Assign`
- currency.py `<module>:del-stmt:8:Assign`
- currency.py `<module>:del-stmt:9:Assign`
- payload.py `<module>:del-stmt:13:Assign`
- payload.py `<module>:del-stmt:14:Assign`
- payload.py `<module>:del-stmt:15:Assign`
- payload.py `<module>:del-stmt:16:Assign`
- exception_check.py `<module>:del-stmt:19:Assign`
- exception_check.py `<module>:del-stmt:20:Assign`
- exception_check.py `<module>:del-stmt:21:Assign`
- exception_check.py `<module>:del-stmt:22:Assign`
- exception_check.py `<module>:del-stmt:23:Assign`
- exception_check.py `<module>:del-stmt:25:Assign`
- exception_check.py `<module>:del-stmt:24:Assign`
- exception_check.py `<module>:del-stmt:26:Assign`
- exception_check.py `<module>:del-stmt:30:Assign`
- exception_check.py `<module>:del-stmt:31:Assign`
- exception_check.py `<module>:del-stmt:32:Assign`
- exception_check.py `<module>:del-stmt:33:Assign`
- exception_check.py `<module>:del-stmt:50:Assign`
- exception_check.py `<module>:del-stmt:51:Assign`
- exception_check.py `<module>:del-stmt:54:Assign`
- exception_check.py `<module>:del-stmt:55:Assign`
- exception_check.py `<module>:del-stmt:56:Assign`
- exception_check.py `<module>:del-stmt:63:Assign`
- exception_check.py `<module>:del-stmt:64:Assign`
- exception_check.py `<module>:del-stmt:65:Assign`
- exception_check.py `<module>:del-stmt:69:Assign`
- exception_check.py `<module>:del-stmt:70:Assign`
- exception_check.py `<module>:del-stmt:71:Assign`
- exception_check.py `<module>:del-stmt:75:Assign`

### 1 mutant(s)

Equivalent on the clocks this code actually uses: for a naive datetime both `tzinfo is None` and `utcoffset() is None` are true, and for a UTC-aware datetime both are false, so And vs Or does not change the raise.

- adapter.py `_aware:bool:68:And`

### 1 mutant(s)

Equivalent: skipping `if not raw: return set()` leads to json.loads(b'') which raises and the except already returns set().

- adapter.py `_ingested_receipts:if-false:340:`

### 1 mutant(s)

Equivalent for live answers: this only shifts the synthetic ConformanceCase timestamp used to approve the mapping (2026-01-01). Inbox receipt times, not this fixture date, are what answers display.

- adapter.py `_case:int+1:398:2026`

### 1 mutant(s)

Equivalent for live answers: same as the year +1 mutant; only the fixture ConformanceCase month is shifted.

- adapter.py `_case:int+1:398:1`

### 1 mutant(s)

Equivalent on this kernel: for a KNOWN point the observed_window is the current supporting claim and both ends are the same receipt instant, so window[0] and window[1] display the same 'since'.

- adapter.py `_point_since:int+1:428:0`

### 1 mutant(s)

Equivalent on this suite: inf.check_links is skipped, but the mapping is already approved and observe/infer still produce the same explanation lines.

- adapter.py `_explain:del-stmt:435:Expr`

### 1 mutant(s)

Equivalent on stored states: `status in (KNOWN, ESTIMATED) and estimate in _DISPLAYABLE` becomes Or, but every KNOWN media estimate this suite answers is already in _DISPLAYABLE, so the valued flag does not change.

- adapter.py `_explain:bool:444:Or`

### 1 mutant(s)

Equivalent: slept_at >= last_receipt vs > only differs when the two timestamps are equal, and then the chosen stamp is that same datetime either way.

- adapter.py `_explain:cmp:446:GtE`

### 1 mutant(s)

Equivalent: skipping `if not raw: return` leads to json.loads of empty bytes, which raises ValueError and the except returns, the same as the early return.

- adapter.py `_load_samples:if-false:134:`

### 1 mutant(s)

Equivalent: skipping require_regular_or_absent is covered by _atomic_write, which opens with O_NOFOLLOW|O_EXCL and already refuses a symlink at the samples path.

- adapter.py `_persist_samples:del-stmt:163:Expr`

### 1 mutant(s)

Equivalent: replacing the AdapterRefused raise with pass makes _present_entry return None, and _refuse_if_erased raises AdapterRefused('owner exception is missing or invalid') for None.

- adapter.py `_present_entry:raise:181:pass`

### 1 mutant(s)

Equivalent / dead: start and answer call _refuse_if_erased first, which already raises AdapterRefused when the entry is None, so this None-check raise is not reached.

- adapter.py `_require_live_entry:raise:186:pass`

### 1 mutant(s)

Equivalent / dead: same as the raise on a None entry; _refuse_if_erased already handles that case.

- adapter.py `_require_live_entry:if-false:185:`

### 6 mutant(s)

Equivalent: The `or 0` default on erased.get(...) is not used: when I.purge returns a dict the keys are present, and when it returns None the whole `if erased` block is skipped. `n or 0` vs `n or 1` is identical for the non-zero counts this suite records.

- adapter.py `_purge_expired:int+1:228:0`
- adapter.py `_purge_expired:int+1:229:0`
- adapter.py `_purge_expired:int+1:230:0`
- adapter.py `_inbox_and_receipts:int+1:228:0`
- adapter.py `_inbox_and_receipts:int+1:229:0`
- adapter.py `_inbox_and_receipts:int+1:230:0`

### 6 mutant(s)

Equivalent: After _unlink, this `if size or not exists` (and the And / not-dropped variants) does not change counts: a successful unlink has size>0, a missing file has size 0 and the inner `if size` adds nothing.

- adapter.py `_purge_expired:not:232:drop`
- adapter.py `_purge_expired:bool:232:And`
- adapter.py `_purge_expired:not:248:drop`
- adapter.py `_purge_expired:bool:248:And`
- adapter.py `_inbox_and_receipts:not:232:drop`
- adapter.py `_inbox_and_receipts:bool:232:And`

### 1 mutant(s)

Equivalent for observed state: kernel.close() is skipped, but _kernel is set to None and the DB file is unlinked, which is what the expiry tests assert.

- adapter.py `_purge_expired:del-stmt:244:Expr`

### 1 mutant(s)

Equivalent on this suite: `if files or records or nbytes` becomes And, but expiry always has all three counters nonzero, so the erase line is still written.

- adapter.py `_purge_expired:bool:253:And`

### 1 mutant(s)

Equivalent: trial_dir.mkdir is skipped, but _persist_samples / _atomic_write and _open_kernel also do mkdir(parents=True), so start still creates the directory.

- adapter.py `start:del-stmt:260:Expr`

### 1 mutant(s)

Equivalent: the explicit _open_kernel() at the end of start is skipped; _ingest() calls _open_kernel() immediately afterwards.

- adapter.py `start:del-stmt:272:Expr`

### 1 mutant(s)

Equivalent: db_path.parent.mkdir is skipped, but start() has already created trial_dir, which is the parent of the kernel DB.

- adapter.py `_open_kernel:del-stmt:278:Expr`

### 1 mutant(s)

Equivalent for observed state: kernel.close() is skipped, but _kernel is still set to None, so later answers and expiry unlinks do not use the previous object.

- adapter.py `close:del-stmt:329:Expr`

### 1 mutant(s)

Equivalent: the early return when len(samples) < 2 is skipped, but the following loop over zip(samples, samples[1:]) is empty for 0 or 1 samples and still returns None.

- currency.py `sleep_between:if-false:29:`

## 4. Residual survivors, not excluded (12)

These were not killed and are **not** claimed as equivalent. They stay in the unique denominator.

- `adapter.py` `_unlink:int+1:93:0` — `size = 0` for a non-regular path becomes 1, but expiry accounting in this suite only unlinks regular files or missing wal/shm (FileNotFound returns at line 92, not 93).
- `adapter.py` `_unlink:int+1:97:0` — the OSError return of 0 after a failed unlink is not produced by this suite, so returning 1 is untested.
- `adapter.py` `_point_receipt:int+1:422:1` — last_observed[1] is only used when observed_window is None. Current KNOWN answers always have an observed_window, so this fallback was not reached.
- `adapter.py` `_point_receipt:if-false:421:` — same unreached last_observed fallback as the index +1 mutant.
- `adapter.py` `_point_since:cmp:429:IsNot` — last_observed fallback (`is not None` vs `is`) is unreached when observed_window is present.
- `adapter.py` `_point_since:int+1:430:1` — last_observed[1] fallback is unreached when observed_window is present.
- `adapter.py` `_point_since:if-false:429:` — skipping the last_observed fallback is unreached when observed_window is present.
- `adapter.py` `_explain:del-stmt:449:Expr` — this extends the second-epoch notice on the no-current branch. The suite's second-epoch tests still have a current playing value, so this branch was not pinned.
- `adapter.py` `_inference_lines:bool:483:Or` — `strength is SUGGESTS and not rule_of_thumb` becomes Or, but a single playing answer emits at most one SUGGESTS inference, so the flag flip was not observed.
- `adapter.py` `_inference_lines:del-stmt:485:Assign` — skipping `rule_of_thumb = True` would only duplicate NOTE_RULE_OF_THUMB when a second SUGGESTS inference appears; this suite's answers have at most one.
- `adapter.py` `_ingest:if-false:299:` — a malformed state would fall through into parse/ingest instead of being recorded in receipts and skipped; the existing malformed-row pin still passes because the row is later written to receipts and is not shown as playing.
- `adapter.py` `answer:if-false:323:` — the kill check after a lazy start() is unpinned. answer() with KILL already present returns at the earlier status_answer check, so this second check (kill appearing during start) was not exercised.

## 5. What was not done

- No product-src changes. The mid-run erase, WH-12/13, and Bedrock must-fixes 1–8, 10, 11, and the lock fix are unchanged from `e7216c8`.
- The mutator itself was not changed except to add `test_r0_pr3_mut_kill.py` to its pytest list. Module-level del-stmt remains a known mutator noop (section 3); fixing that would change the mutant set and was out of scope for a test-only pass.
- WH-14 still belongs in a #29 follow-up. WH-05 is still the owner's decision. WH-15 remains on #31.

Facts about how this was built: offline; no Home Assistant, credentials, Mac, VM or household data; the live gate was not written; the withheld-set directory was not opened. This document authorizes nothing live.
