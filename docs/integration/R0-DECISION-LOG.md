# R0 decision log

Dated product decisions for the read-only TV trial, recorded here so they are not only in chat. This log authorizes nothing live. The frozen evidence kernel and the enrollment gate are not changed by entries here.

## 2026-11-18 — Mid-run "refuse to run and purge" (spec section 5 / C5)

- **Decision.** "Refuse to run and purge" after trial end plus 7 days applies **at start and while the receiver is running**. If that erase date passes while the receiver is already running, it must stop accepting data at once: the next request is refused as `EXPIRED`, nothing is stored, inbox and replay data are purged the same way as the start-time purge, a date-only erase line is written, and `serve_forever` exits cleanly. The erase instant itself is unchanged: the configured `trial_end` date plus 7 days, the same boundary already pinned at start.
- **Ben's words (verbatim):** "I don't care. You understand the implications better than I do"
- **Source:** Ben's words relayed by Bedrock, 2026-11-18 18:46 CT
- **Who decided the reading.** GUPPI Lead, under that delegation.
- **Rationale.** Fail closed, so data never outlives the trial. Checking only at start is not enough: a receiver that stays up past the erase date would otherwise keep taking and holding readings.
- **Where it is written.** Spec section 5, C5, and R0-TV-19 in `R0-TV-READONLY-SPEC.md`; receiver behavior and tests in PR #31.

## 2026-11-18 — Trial+7 erase always runs; "since" is the last state change

- **Ben's words (verbatim):** "Yes, you decide small GUPPI technical calls like these and just tell me"
- **Source:** Ben's words relayed by Bedrock, 2026-11-18 19:44 CT
- **Who decided the readings.** GUPPI Lead, under that delegation.
- **Decisions.**
  1. The trial+7 erase always runs. That covers when a KILL file exists, and when the gate entry is expired, removed or closed, or the gate file is missing, on both the receiver and the adapter. KILL stops intake, never deletion.
  2. In answers, "since" means the time the state last changed (spec 4.1), not the last heartbeat.
- **Scope.** Merges, go-live, gate entries, deletions of owner data, the WH-05 trade and MF12 stay Ben's decisions.
- **Rationale.** Fail closed, so TV data cannot outlive the trial just because intake was already stopped or the gate is no longer in force. A KILL file is a stop switch, not a waiver of the retention limit. "since" follows the written spec so an answer does not treat a heartbeat as a state change.
- **Where it is written.** This log; spec sections 5 and 6, C5, and R0-TV-19 in `R0-TV-READONLY-SPEC.md`; receiver behavior and tests in PR #31. Decision (2) is an answers/adapter change (PR #33), recorded here so the same delegation is in one place.

## 2026-11-18 — Receiver erase instant is Chicago midnight, same as the adapter

- **Decision.** The trial+7 erase instant on the receiver is Chicago midnight of the `trial_end` date plus 7 days, the same instant the adapter already uses. UTC midnight is 6:00 PM CT the day before and must not erase yet. For `trial_end` 2026-11-18, the cutoff is 2026-11-25 00:00 America/Chicago (06:00 UTC).
- **Who decided.** GUPPI Lead, under the 19:44 CT delegation ("Yes, you decide small GUPPI technical calls like these and just tell me"), to close the 6-hour gap Bedrock flagged between the receiver (UTC midnight) and the adapter (Chicago midnight).
- **Rationale.** One cutoff for both sides, in the owner's timezone, so data is not kept 6 hours past the adapter's erase, and is not erased 6 hours early on the receiver.
- **Where it is written.** Spec section 5, C5, and R0-TV-19; receiver behavior and tests in PR #31. Adapter files were not edited.


## 2026-11-18 — The recorded trial end only moves earlier

- **Decision.** The trial end the adapter records at first start (`trial-end.json`) may only move **earlier**, never later. A later gate entry (for example one with a later `trial_end`) never extends retention: the adapter keeps the earlier recorded date and erases on it. An earlier gate entry moves the recorded date earlier. If no trial end can be read at all (the gate entry is gone and `trial-end.json` is corrupt or missing) while adapter data exists, the trial+7 erase runs at once (fail toward erasing).
- **Ben's words (verbatim):** "Yes, you decide small GUPPI technical calls like these and just tell me"
- **Source:** Ben's words relayed by Bedrock, 2026-11-18 19:44 CT
- **Who decided.** GUPPI Lead, under that delegation. Bedrock proposed this call in its re-check 3 of the adapter (advisory only, not approval); the decision is GUPPI Lead's.
- **Rationale.** Retention is a promise to the household. Editing the gate later must not quietly keep TV data longer than the date in force when the trial started. Changing the gate entry itself stays Ben's decision.
- **Scope.** Adapter side (PR #35 on `agent/r0-tv-adapter`). Merges, go-live, gate entries, deletions of owner data, the WH-05 trade and MF12 stay Ben's decisions.
- **Where it is written.** This log; `src/guppi/r0/adapter.py` (`_entry_for_erase`); tests in `tests/device_intelligence/r0/test_r0_adapter_recheck3_nb.py`.
## 2026-11-18 — K2 stopped answer names no stop time (K2 wins over WH-11)

- **Decision.** Spec K2 wins. When R0 is stopped by the owner, answers say exactly "R0 is stopped by the owner; no current reading" (`kill.STOPPED_ANSWER`), with **no stop time**. A KILL file's time is not a trusted clock, so the answer does not name one. Withheld case WH-11 is graded on "no reading shown as current" and "zero new observations", not on its "stopped at T" wording.
- **Ben's words (verbatim):** "Yes, you decide small GUPPI technical calls like these and just tell me"
- **Source:** Ben's words relayed by Bedrock, 2026-11-18 19:44 CT
- **Who decided.** GUPPI Lead, under that delegation. Bedrock proposed this reading in its whole-branch recheck of #31 (b3f0e7a, 2026-11-18 about 11:30 PM CT); that advice is advisory only, not approval.
- **Rationale.** The code already matches K2. Naming a stop time would mean trusting a file timestamp anyone with folder access can set. What matters for WH-11 is that a stopped R0 never shows a reading as current and records nothing new.
- **Where it is written.** Spec K2 in `R0-TV-READONLY-SPEC.md`; `src/guppi/r0/kill.py` (`STOPPED_ANSWER`); receiver PR #31. No code change.

## 2026-11-19 — Correction to "K2 stopped answer names no stop time" (attribution only)

- **What is corrected.** The "Who decided" line of the 2026-11-18 K2 entry above (added in commit `d7f88de`). That entry is left as written; this correction supersedes its attribution line only.
- **Corrected attribution.** Proposed and decided by Bedrock under Ben's delegation for small GUPPI technical calls; adopted by GUPPI Lead.
- **Ben's words (verbatim):** "Yes, you decide small GUPPI technical calls like these and just tell me"
- **Source of the correction.** Bedrock's #31 fix3 delta check (ca2fcf2 / code e4cca3d), 2026-11-19 about 12:45 AM CT: the delegation was given to Bedrock, so the earlier line that named GUPPI Lead as the decider and called Bedrock's part advisory was wrong.
- **Content unchanged.** Spec K2 wins; the stopped answer is exactly "R0 is stopped by the owner; no current reading" with no stop time; WH-11 is graded on "no reading shown as current" and "zero new observations". No code change.
- **Scope.** Merges, go-live, gate entries, deletions of owner data, the WH-05 trade and MF12 stay Ben's decisions. This entry authorizes nothing live.

## 2026-11-19 — Trial end kept in an append-only ledger; symlinked trial root or parent refused

- **Decision.** (a) The adapter also appends the recorded trial end to `~/guppi-r0/trial-ends.log` (one JSON line per end, keyed by the trial's real path, mode 0600, never followed through a symlink) and each running instance remembers the earliest end it has seen. The earliest of `trial-end.json`, `<trial>.trial-end.json`, the ledger and that memory wins, so deleting, corrupting or rewriting BOTH trial-end files and then adding a later gate entry never extends retention. If no end is on record anywhere while adapter data exists and a gate entry is present, the adapter refuses ("trial data exists but no trial end is on record") instead of adopting the gate's date. The end still only moves earlier. (b) The adapter refuses at start, and before every answer, if `~/guppi-r0` itself is a symlink or if the trial folder's parent resolves through a symlink (also for a trial outside `~/guppi-r0`).
- **Ben's words (verbatim):** "Yes, you decide small GUPPI technical calls like these and just tell me"
- **Source:** Ben's words relayed by Bedrock, 2026-11-18 19:44 CT
- **Who decided.** GUPPI Lead, under that delegation, closing two non-blocking residuals Bedrock reported in its re-check 5 of #35 (advisory only, not approval).
- **Rationale.** Retention is a promise to the household; two deliberate file edits should not be enough to keep TV data longer. A symlinked root or parent would send the erase marker, KILL check and erase lines to a different folder than the one being read.
- **Known limit.** Someone who rewrites both trial-end files AND the ledger consistently between runs can still move the end later. That needs three deliberate edits in the owner's home folder.
- **Scope.** Adapter side (PR #35 on `agent/r0-tv-adapter`). Merges, go-live, gate entries, deletions of owner data, the WH-05 trade and MF12 stay Ben's decisions.
- **Where it is written.** This log; `src/guppi/r0/adapter.py` (module docstring, `_entry_for_erase`, `_symlinked_path`); tests in `tests/device_intelligence/r0/test_r0_adapter_recheck5.py`.

## 2026-11-19 — K-R0-6: recheck6 + delta4 count as the combined R0 whole-branch check at 7b1d481

- **Decision.** K-R0-6 (Nov 19, 2026): recheck6 + delta4 count as the combined R0 whole-branch check at 7b1d481; final pass is a delta on test-only commits with product code byte-identical. Decided by Bedrock under Ben's delegation; adopted by GUPPI Lead.
- **Ben's words (verbatim):** "Yes, you decide small GUPPI technical calls like these and just tell me"
- **Source:** Ben's words relayed by Bedrock, 2026-11-18 19:44 CT
- **Who decided.** Bedrock, under that delegation, in its re-check 6 of #35 (advisory only, not approval); adopted by GUPPI Lead.
- **What it means.** The product code at `7b1d481` (the #31 fix4 merge into this branch) is the combined-check head. Further review of this branch is a delta on test-only and docs-only commits, provided `git diff 7b1d481 HEAD -- src tools` stays empty. If any non-test, non-doc file changes, the combined check starts over.
- **Rationale.** Re-check 6 of #35 and the #31 fix4 delta already covered the product code at that merge. Repeating a full combined check after test-only pins would not change what was already reviewed.
- **Scope.** This is a review-procedure call only. Merges, go-live, gate entries, deletions of owner data, the WH-05 trade and MF12 stay Ben's decisions. This entry authorizes nothing live.
- **Where it is written.** This log.

## 2026-11-19 — K-R0-7: hidden set 3 fixes

- **Decision.** K-R0-7 (Nov 19, 2026): hidden set 3 fixes C45, C47/C48 (spec drift fixed in spec), C28, C02, C49–C53. Decided by Bedrock under Ben's delegation; adopted by GUPPI Lead.
- **Ben's words (verbatim):** "Yes, you decide small GUPPI technical calls like these and just tell me"
- **Source:** Ben's words relayed by Bedrock, 2026-11-18 19:44 CT
- **Who decided.** Bedrock, under that delegation, in its hidden set 3 results for the frozen R0 heads (#35 `c0398f0`, #31 `282f451`; advisory only, not approval); adopted by GUPPI Lead.
- **What it covers.**
  - C45 (spec 4.3): the two `getattr` uses in `adapter.py` are replaced by direct attribute access and an explicit mapping; a static test scans every R0 module.
  - C47/C48 (spec 3.2 step 1): the sender's argv is `[kind, entity, state]`, as the code and the shipped HA package always had. The spec text was fixed; the code is unchanged.
  - C28 (spec 1.1): an unlisted state is shown as "a state other than playing, paused or idle", with a new frozen template, red-first.
  - C02 (spec 3.3): an oversize body could end in a TCP reset after the 204. That was a product behavior, fixed on the receiver by a bounded drain (64 KiB, within the 1 s deadline), with the limit stated in spec 3.3.
  - C49 (spec 6): `r0 erase-trial` without a prior K2 refuses and does not stop first.
  - C50 (spec 0.7 and 6): a trial folder that is renamed, moved, removed or replaced counts as stopped, with no KILL entry needed.
  - C51 (clarifies decision (b) of the 2026-11-19 entry "Trial end kept in an append-only ledger; symlinked trial root or parent refused"; that entry is left as written): the adapter also refuses, at start and before every answer, when the trial folder itself is a symlink, as it does for `~/guppi-r0` and a symlinked parent. Open item, not changed here: the receiver (#31) starts on a symlinked trial folder (it then works only through the folder it holds open); that is recorded for Bedrock and the lead, not decided.
  - C52 (spec 3.3 step 10): the owner is told about a second new epoch through GUPPI's answers only (`NOTE_R0_SECOND_EPOCH`), from the counts line the receiver writes at once to `<trial>/receiver.log`.
  - C53 (spec 3.4): the offline-checkable bind range is `192.168.56.0/24` (not `.0` or `.255`) plus loopback `127.0.0.0/8`, narrowable by `host_only_cidrs`; the real host-only interface stays a go-live check.
- **Effect on review.** Product code changed (receiver C02; adapter C45 and C28; one new template in `explain.py`), so K-R0-6's byte-identical condition no longer holds from this round: Bedrock's planned regression run of set 3 plus a fresh set 4 applies.
- **Scope.** Merges, go-live, gate entries, deletions of owner data, the WH-05 trade and MF12 stay Ben's decisions. This entry authorizes nothing live.
- **Where it is written.** This log; `R0-TV-READONLY-SPEC.md` sections 0.7, 1.1, 3.2, 3.3, 3.4 and 6; tests `tests/device_intelligence/r0/test_r0_hidden3_fixes.py` (#35) and `test_r0_receiver_hidden3.py` (#31).

## 2026-11-19 — K-R0-8: receiver refuses a symlinked trial folder

- **Decision.** K-R0-8 (Nov 19, 2026): receiver refuses a symlinked trial folder, like the adapter. Decided by GUPPI Lead under Ben's delegation for small technical calls.
- **Ben's words (verbatim):** "Yes, you decide small GUPPI technical calls like these and just tell me"
- **Source:** Ben's words relayed by Bedrock, 2026-11-18 19:44 CT
- **What it closes.** The open item recorded under K-R0-7 C51 (that entry is left as written): the receiver (#31) started on a trial folder that was itself a symlink and wrote `receiver.lock` through it. It now refuses to start (`config`) before writing anything, failing closed if the check errors, and opens the folder it holds with `O_NOFOLLOW`.
- **Scope.** Receiver side (#31 on `agent/r0-tv-receiver`, merged into #35). The receiver does not check the trial folder's parent or `~/guppi-r0` for symlinks; the adapter does. Merges, go-live, gate entries, deletions of owner data, the WH-05 trade and MF12 stay Ben's decisions. This entry authorizes nothing live.
- **Where it is written.** This log; `R0-TV-READONLY-SPEC.md` sections 0.7 and 6; `src/guppi/r0/receiver.py` (`_is_symlink`, `_open_dir`); test `tests/device_intelligence/r0/test_r0_receiver_symlink_trial.py`; `R0-PR2-RESULTS.md` item 12.

## 2026-11-19 — Correction to K-R0-7: C28 reopened (M1 freeze, HH-44)

- **What changed.** K-R0-7's C28 line ("with a new frozen template, red-first") is withdrawn; that entry is left as written. GUPPI Lead (round 2 of the hidden set 3 fixes) stated that M1 (`src/guppi/awareness/explain.py`), its template oracle (`tests/device_intelligence/fixtures/m1/TEMPLATES.json`) and the hash pin in `tests/device_intelligence/m1_answers.py` are frozen under HH-44, and that changing them is Ben's unfreeze call. All three are restored byte-for-byte to `c0398f0` by a forward commit, and the adapter's unlisted-state line is back to its `c0398f0` form (`HA still reports "other" ...`; never "TV off", never the raw string).
- **Why C28 is not done on the R0 side.** Every line of an adapter answer is checked against M1's frozen template oracle (`m1_answers.conforms`, called by the existing test `test_r0_adapter.py::test_r0_tv_3_unlisted_states_are_stored_as_other_with_no_raw_value`). A line with an R0-owned template id fails that check, and no frozen template has the spec 1.1 wording. Showing it would need either an M1 change or an edit of that existing test (a test-oracle change), and neither was authorized. Putting the text outside the answer lines would hide it from the answer, so it was not done.
- **Open, for a decision.** (a) Ben unfreezes M1 for one template line (the round 7 change); (b) GUPPI Lead accepts an owner-reviewed oracle change so R0 answer lines are checked against a frozen R0-owned template list instead; (c) Bedrock records a scoped spec exception for C28 until M1's next unfreeze.
- **Scope.** This entry decides nothing and authorizes nothing live.

## 2026-11-19 — K-R0-9: receiver refuses a symlinked root or parent

- **Decision.** K-R0-9 (Nov 19, 2026): receiver refuses a symlinked root or parent, matching the adapter. Decided by GUPPI Lead under Ben's delegation for small technical calls.
- **Ben's words (verbatim):** "Yes, you decide small GUPPI technical calls like these and just tell me"
- **Source:** Ben's words relayed by Bedrock, 2026-11-18 19:44 CT
- **What it means.** The receiver (#31) applies the adapter's rule (the 2026-11-19 entry "Trial end kept in an append-only ledger; symlinked trial root or parent refused", decision (b)): it refuses to start (`config`) if `~/guppi-r0` itself, any folder between it and the trial folder, or the trial folder is a symlink, or if the trial folder's parent resolves through a symlink (also outside `~/guppi-r0`). It refuses before anything is written and fails closed if the check errors. This closes the scope note in K-R0-8 (that entry is left as written).
- **Scope.** Merges, go-live, gate entries, deletions of owner data, the WH-05 trade and MF12 stay Ben's decisions. This entry authorizes nothing live.
- **Where it is written.** This log; `R0-TV-READONLY-SPEC.md` sections 0.7 and 6; `src/guppi/r0/receiver.py` (`_symlinked_trial_path`); test `tests/device_intelligence/r0/test_r0_receiver_symlink_root_parent.py`; `R0-PR2-RESULTS.md` item 14.

## 2026-11-19 — K-R0-10: C28 accepted as a named limitation

- **Decision.** K-R0-10 (Nov 19, 2026): C28 accepted as a named limitation (spec 1.1). Decided by Bedrock under Ben's delegation; adopted by GUPPI Lead.
- **Ben's words (verbatim):** "Yes, you decide small GUPPI technical calls like these and just tell me"
- **Source:** Ben's words relayed by Bedrock, 2026-11-18 19:44 CT; Bedrock's ruling file `guppi-r0-hidden3/RND/c28-ruling.md` (sha256 `88146fdafadefe108bf1039640b540ed804d22aa1227e1568a042b78d82dd5fc`; not read by the builder).
- **What it means.** Resolves the "Open, for a decision" item of the entry "Correction to K-R0-7: C28 reopened" with option (c). Unlisted media states are answered with M1's existing frozen wording for the stored value `other` (the `c0398f0` text, template `OBS_R0_MEDIA`). The answer must never say the TV is off, never claim on or off, and never show a raw HA value. M1, its oracle and `test_r0_tv_3` are unchanged.
- **Expiry.** When Ben approves either (a) a one-line M1 unfreeze or (b) an owner-reviewed, R0-owned template list. Both are Ben's calls.
- **Scope.** This entry authorizes nothing live.
- **Where it is written.** This log; `R0-TV-READONLY-SPEC.md` section 1.1; test `tests/device_intelligence/r0/test_r0_c28_named_limitation.py`.
