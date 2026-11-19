# DI-2 (offline household awareness): results

**Status: results of a draft implementation, 2026-11-18 America/Chicago. Not owner-adopted; red-teamed by Bedrock at `02d15ae`
(MERGE AFTER FIXES; advisory, not approval) and fixed in section 7; authorizes nothing live.** Spec: [`DI-2-SPEC.md`](DI-2-SPEC.md). Plan: [`DI-2-ADVERSARIAL-TEST-PLAN.md`](DI-2-ADVERSARIAL-TEST-PLAN.md).
Branch `agent/di2-household`, stacked on `agent/di2-spec` (PR-A, #36). Both branches include `origin/main` `af93d98` by merge
(no rebase). Synthetic fixtures only: no Home Assistant, credential, network, device or household data was used.

## 1. What was built

- `src/guppi/awareness/household.py`: registry grouping with an ordinal confidence label (`STRONG/REGISTRY_LISTED`, `HINT`,
  `NONE/NAME_ONLY`, M1 quarantine reasons); per-source, per-entity and per-device freshness taken from the kernel's own placement
  of each source's observations; conflicts (`SOURCES_DISAGREE`, `READING_VS_SUGGESTION`, `SUGGESTIONS_DISAGREE`, `IDENTITY`) with
  observed and inferred sides kept apart and no winner.
- `src/guppi/awareness/answers.py`: "is <resource> on?" and "what changed in <room>?" from a closed template table, plus registry,
  freshness and conflict lines.
- `src/guppi/awareness/timeline.py`: one additive read helper, `observation_details` (see section 5).
- Tests `tests/device_intelligence/test_di2_*.py`, helpers `di2_*.py`, fixtures `fixtures/di2/`, mutation tool
  `tools/di2_mutation_check.py`.

## 2. Test mapping (pre-registered case -> test)

| Case | Test |
|---|---|
| HH-1..10 | `test_di2_registry.py::test_hh1_*` .. `test_hh10_*` (one test per case) |
| HH-11..19 | `test_di2_staleness.py::test_hh11_*` .. `test_hh19_*` |
| HH-20..25 | `test_di2_conflicts.py::test_hh20_*` .. `test_hh25_*` |
| HH-26..40 | `test_di2_answers.py::test_hh26_*` .. `test_hh40_*` (plus `test_hh27b_*`, `test_hh40b_*`) |
| HH-41 | no test: checked here. `git diff 4b39b35 -- src/guppi/kernel` and `git diff origin/main -- src/guppi/kernel` are empty at this head; `agentops ci-check` reports `kernel diff: none` against both `agent/di2-spec` and `main` |
| HH-42..45 | `test_di2_containment.py::test_hh42_*` .. `test_hh45_*` |
| Withheld W2-01..10 | `test_di2_withheld.py::test_w2_01_*` .. `test_w2_10_*` |
| Post-code | `test_di2_postcode.py` (after mutation run 1), `test_di2_postcode2.py` (after mutation run 3) |
| After Bedrock review (section 7) | `test_di2_review1.py`: HH-3b, HH-16b, HH-21b, HH-21c, HH-34 (D-DI2-1), HH-36b, HH-36c, survivor kills; written before the fix (`c890c39`), except the last three tests (after run 5, `f7b3e43`) |

Acceptance criteria: DI2-AC1..AC5 pass (all HH tests green). DI2-AC6: full offline suite green under `unshare -rn` with the venv
(pytest 9.1.1, pyflakes 4.0.1): **3795 passed** at `1fdddc6` (before the post-code additions; the final head is re-run in the PR
evidence), pyflakes clean, `agentops validate` ok, `agentops ci-check` ok (warning: oracle-class files changed, all new DI-2 test
files; only the owner's review stops these). DI2-AC7 and AC8 below.

## 3. Withheld set (DI2-AC7)

Ten cases written in plain language before any DI-2 code; only their sha256 was committed in PR-A. Translated **after** the code by
the **same author** and run once (2026-11-18 20:20 CT): **10/10 passed**. A test checks the committed `cases.json` against the
PR-A hash. **Limit:** not independent (same author, translation after the code); it is a drift check only. **Disclosure:** the
separate bookkeeping test that checks the translated ids against the case file had a slice bug (`n[7:9]`) and was fixed in
`ad15b22` after the run; no case translation or outcome was changed.

## 4. Mutation report (DI2-AC8)

Tool: `tools/di2_mutation_check.py` (21 catalogue mutants C01..C20 + C15b, plus mechanical operator mutants over `household.py`,
`answers.py` outside the frozen TEMPLATES/VOCAB literals, and `timeline.observation_details`). Each mutant runs in its own copy of
the tree under `unshare -rn`. No mutant is listed as equivalent in the tool; every survivor counts against the score.

| Run | Head | Unique killed | Raw killed |
|---|---|---|---|
| 1 | `9aa94ab`..`ad15b22` | not recorded (420 unique mutants) | 293/421 (69.60%) |
| 2 | `541b5e9` | 375/418 (89.71%) | 376/419 (89.74%) |
| 3 | `3a775ac` (after the main merge; reporting-only tool change) | **375/418 (89.71%)** | 376/419 (89.74%) |
| 4 | `3160152` (post-code tests from run 3) | **388/418 (92.82%)** | **389/419 (92.84%)** |
| 5 | `92028fa` (review fix; section 7) | 433/460 (94.13%); 3 catalogue patterns stale, counted as not killed | 434/464 (93.53%) |
| 6 | `f7b3e43` (post-code tests from run 5; C02/C06/C08 retargeted) | **442/463 (95.46%)** | **443/464 (95.47%)** |
| 7 | `85a1dde` (R2-B1 fix + HH-21e; section 9) | by source 463/487 (95.07%) | 464/488 (95.08%) |
| 8 | `5c1f858` (post-code tests from run 7; section 9) | by source **466/487 (95.69%)**; unique by label 467/488 | **467/488 (95.70%)** |

Runs 1 and 2 were made by the earlier worker; the tool then printed raw kill counts only, so run 2's unique figure is taken from
run 3, which ran the same production code and tests. All 21
catalogue mutants are killed in runs 2..4.

**Survivors at run 4 (30), not proven equivalent, so they stayed counted as survivors** (run 6 status in section 7):

- *Likely unreachable through M1 today (argued, not proven):* O047, O048, O049 (`household.py` orphan branch: M1 recognition
  quarantines every `ORPHAN` entity, so the non-quarantined, unregistered branch is defensive); O208 (`did < other` vs `<=`: a
  device is never in its own name-only list); O193 (`_why` fallback for a code outside M1's `why` vocabulary; every caller passes
  an M1 reason).
- *Fixture gaps (real, not killed):* O150, O155, O156 (headlines `OBS_SAME_DEVICE`, `INF_DRAW_MAYBE_ON/OFF` never reach the TV
  power short answer in the fixtures); O123, O127, O137 (conflict internals: disputes in the fixtures place every side as
  `conflicting`; only `tv_a` has inference links; a cross-check carries one assumption); O189 (registry device without a name);
  O195 (`_parse` accepts a naive command time: a recorded command with a naive time is not tested); O230 (which of several silent
  sources of one entity prints the "no report yet" line); O251, O253, O276..O280 (the disputed-projection side line and the
  empty-conflict line); O298, O303 (stale/assumed short answers when the projection disagrees with M1's headline); O315, O317
  (the property set built from specs and routes); O346 (`RECOVERED` to an assumed value); O375, O380, O382, O386 (set-aside and
  command de-duplication in "what changed").

## 5. Disclosures

- **Kernel:** no file under `src/guppi/kernel` changed (HH-41). `timeline.observation_details` is in `src/guppi/awareness/`
  (M1's layer, outside the kernel). It is additive: it reads each considered observation through the kernel's public
  `explain(obs_id)` and uses `guppi.kernel.contract.dec_value` read-only, inside M1's existing choke-point module, so DI-2 itself
  makes no kernel read (HH-43). `test_contract_stability.py` and the M1 guards pass unedited.
- **Tests edited after the code (606f393):** the oracle's allow-list gained `HH_REG_FEEDS: "not verified"` (a negated phrase, not
  a claim); HH-16 was changed to read the source's own placement (another source supports the projection) and to accept an
  unknown time for a clock-ahead report. HH-16 now pins `UNREADABLE` for a report 10 min ahead.
- **Post-code tests:** `test_di2_postcode.py` with a reviewed golden file (after run 1) and `test_di2_postcode2.py` (after run
  3). The run-3 tests use renderer-only monkeypatches for two cases (FRESHNESS_UNCERTAIN/SUPERSEDED verdict words;
  BECAME_UNKNOWN/BECAME_INVALID lines), because no synthetic scene reached those kernel verdicts in the time available; one
  real-scene test covers BECAME_INVALID. They pin the existing behaviour and are not independent of the implementation.
- **Production change after run 1 (541b5e9):** entity and device verdicts became pure functions; a redundant `NO_REPORT` filter
  was removed; behaviour unchanged (golden and all HH tests green).
- **Tool changes:** C07 retargeted after the refactor (541b5e9); unique-killed reporting added (3a775ac); the suite list gained
  `test_di2_postcode2.py` (3160152).

## 6. Not proven

As spec section 8: nothing about a real home or real HA export; template wording not user-tested; synthetic registry only; no load
test; no cross-process determinism; the withheld set is not independent. This PR authorizes nothing live.

## 7. Fixes after Bedrock's red-team of `02d15ae` (2026-11-18 America/Chicago)

Critique: `/workspace/pbca/guppi-di2-impl/RND/critique.md` (sha256 `cd08dd96...`), verdict MERGE AFTER FIXES for #36 and #38;
advisory only. Order: spec `03d2c80` (merged into this branch by `3070376`, no rebase), red tests `c890c39` (23 failing, CI red as
expected), fix `92028fa`, post-code tests and tool retarget `f7b3e43`.

| Finding | Fix | Tests |
|---|---|---|
| **A-BL1 / B-BL1** assumed side shown as "Observed" | `ObservedSide.basis` (`MEASURED` only when the kernel recorded `measured`, else `ASSUMED`); `HH_SIDE_ASSUMED` / `HH_SIDE_POINT_ASSUMED` tagged `ESTIMATED` ("the hub assumes"); freshness lines label the `#assumed` route (`HH_FRESH_SOURCE_ASSUMED`, `..._EXCLUDED_ASSUMED`); set-aside/held lines once per entity | `test_hh21b_*` (3; with and without a command; identical-line case), post-code basis/aside/excluded tests |
| **B-BL2** O346 | none needed (behaviour was correct) | `test_hh36b_*` (measured, stale, then assumed); O346 killed |
| B-S5 room scoping O380/O382/O386 | none needed | `test_hh36c_*`; all three killed |
| B-S6 completeness O123/O137 | sides = every non-excluded observation; a cross-check with both assumptions yields both conflicts (was `elif`) | `test_hh21b_sources_disagree_*`, `test_a_cross_check_with_both_*` (monkeypatched M1 explain; disclosed) |
| B-S4 missing value O251/O253 | `HH_SIDE_UNREADABLE`, `HH_SIDE_POINT_NONE` (tagged `UNKNOWN`); never `"None"` | `test_hh21c_*` (2) |
| B-S7 O195 naive command time | none needed | `test_a_command_with_a_naive_time_*`; killed |
| B-S2 clock-ahead story | `HH_FRESH_SOURCE_CLOCK`: kernel reason + receipt time | `test_hh16b_*` (also checks M1 `NOTE_CLOCK`: the plan's "kernel reason surfaced" check, missing before) |
| B-S3 / A-S2 HINT | `Hint(record_id, link, Grouping("HINT", ...))`; registry line drops "probably"; `HH_REG_HINT_INFERRED` tagged `INFERRED` | `test_hh3b_*`; HH-3 and the hint unit test amended |
| B-S1 / A-S1 refused quiet window | `HH_ROOM_UNSURE` (decision D-DI2-1, spec section 10) | `test_hh34_d_di2_1_*`; HH-34 and W2-04 amended |

**Survivors at run 6 (21), all carried from run 4 under new numbers; none new:** O050-O052 (was O047-O049), O141 (O127),
O164/O169/O170 (O150/O155/O156), O203 (O189), O207 (O193), O223 (O208), O247 (O230), O317-O321 (O276-O280), O339/O344
(O298/O303), O356/O358 (O315/O317), O416 (O375: the `split` maxsplit `1`->`2`, equivalent for the one-colon codes M1 emits; the new
quarantine test pins the parse but cannot kill this). Killed since run 4: O346, O380, O382, O386, O123 (code replaced), O137,
O251, O253, O195.

**Verification at `f7b3e43`** (the code and test head; the docs commit after it changes only this file): full offline suite under
`unshare -rn` (loopback up), Python 3.11.17, pytest 9.1.1: **3817 passed** (2026-11-18, about 10:38 to 10:47 PM CT); pyflakes 4.0.1
clean on src, tests, tools; `agentops validate` ok; `agentops ci-check` ok, kernel diff: none, against `main` and `agent/di2-spec`.

**Disclosures for this round:**
- `timeline.observation_details` (DI-2's own additive helper in M1's module) now also returns the kernel's recorded `basis`,
  `received_at` and reason codes, as fields with defaults; read-only, no other M1 function changed. Kernel diff vs `af93d98` and
  `4b39b35`: empty. `di-enrollment-gate.json`: unchanged. No authority, capability or command surface added.
- Frozen `TEMPLATES.json` amended (9 templates added, `HH_REG_HINT` reworded; `_amended` note; new sha pinned in the oracle). The
  oracle's room-answer rule follows D-DI2-1. Golden file regenerated: only the HINT lines and the assumed-route freshness line changed.
- Existing DI-2 tests amended (marked in place): HH-3 and the hint unit test (Hint form), HH-34 (D-DI2-1), **W2-04** (withheld,
  already run once: its as-run result at `02d15ae` was PASS against its case text, which asked for `ROOM_NONE`; D-DI2-1 supersedes
  that text; `cases.json` and its hash are unchanged).
- Two new tests use monkeypatches (cross-check with two assumptions; excluded `#assumed` route). M1 never produces either today.
- Tool: suite gained `test_di2_review1.py`; C02, C06, C08 retargeted to the fixed code with the same intent.
- Bedrock's hidden set B was not seen or run here; the HINT form was worked from the spec text only.
- The device freshness line that still said "newest report" when the newest item was a hub assumption is fixed in section 8 (HH-21d). The 21 survivors above remain.


## 8. Device freshness line never calls an assumption a report (HH-21d, 2026-11-18 America/Chicago)

A leftover wording hole from section 7: the per-device freshness line still said "newest report" when the newest
item was a hub assumption, which blurred observation and inference (principle 1). This is a small follow-up, not a
new Bedrock review.

Order (no rebase, no force-push): spec+plan `3bb3806` on `agent/di2-spec` (merged into this branch by `685685e`),
red tests `5f123d0` (the assumption-newest cases failed as expected; CI red as expected on that commit), fix
`235d6f1`.

| Finding | Fix | Tests |
|---|---|---|
| **HH-21d** the device line says "newest report" when the newest item is a hub assumption | `DeviceFreshness.newest_basis` is `MEASURED` only when every source at the newest observed time is a measured report, otherwise `ASSUMED` (or `None` if there is no time). `HH_FRESH_DEVICE` ("newest report", tagged `FRESHNESS`) only for `MEASURED`. `HH_FRESH_DEVICE_ASSUMED` ("newest item is the hub's assumption", tagged `ESTIMATED`) when the newest item is a hub assumption. An unknown time is not labelled an assumption. | `test_hh21d_when_the_newest_item_is_an_assumption_the_device_line_is_estimated_never_newest_report` (setups 1, 2 and 4: assumption newer than a measured report; only an assumption; both at the same time), `test_hh21d_when_the_newest_item_is_a_measured_report_the_device_line_says_newest_report` (setup 3) |

**Verification at `235d6f1`** (the code and test head; a docs commit after it, if any, changes only this file): full offline
suite under `unshare -rn` (loopback up), Python 3.11.17, pytest 9.1.1: **3819 passed** (2026-11-18, about 11:07 to 11:16 PM CT);
pyflakes 4.0.1 clean on src, tests, tools; `agentops validate` ok; `agentops ci-check` ok, kernel diff: none, against `main`
and `agent/di2-spec` (`3bb3806`). Two more tests than the 3817 at `f7b3e43`: the two HH-21d cases.

**Mutation (touched function only, at `235d6f1`):** `tools/di2_mutation_check.py --only` the operators in the new
`newest_basis` computation (`household.py` lines 247–252, O099–O110) and the device-line render in `freshness_lines`
(`answers.py` lines 185–193, O237–O248), under `unshare -rn`. **unique 24/24 killed (100%), raw 24/24 (100%)**. The full
DI-2 mutation was not re-run this round; the last full run remains run 6 at `f7b3e43`: unique 442/463 (95.46%), raw
443/464 (95.47%), with the 21 survivors listed in section 7.

**Disclosures for this round:**
- Frozen `TEMPLATES.json` amended (`HH_FRESH_DEVICE_ASSUMED` added; `_amended` note; new sha pinned in the oracle).
  Golden file regenerated: only the `lamp_assumed_only` device line changed (kind, template and "newest report" wording).
- Spec and plan updated first on #36 (`3bb3806`): principle 1, section 4.2, the side-basis paragraph, and plan row HH-21d
  (labelled "added before the fix"; not a pre-code case).
- No kernel change. `di-enrollment-gate.json` untouched. No authority, capability or command surface added.
- The 21 mutation survivors from run 6 are unchanged.


## 9. Fix after Bedrock's re-check 2 of `b8cab07` (R2-B1; 2026-11-18/19 America/Chicago)

Re-check: `/workspace/pbca/guppi-di2-impl/RND/recheck2.md` (sha256 `6cc46d7cd0202e64a75a1577a184a455ccf9379129f17970cb9911ad68c27fdb`,
verified), verdict MERGE AFTER FIXES for #36 and #38 (one blocker each); advisory only. Round-1 blockers: B-BL1 closed for
report sides, B-BL2 closed, A-BL1 partly closed. Named survivors from round 1 confirmed killed by Bedrock's hand check.
Kernel diff empty. Bedrock reproduced mutation at `b8cab07`: by source 453/474, raw 454/475, 21 survivors at the same sites
as run 6 (run 6 was at `f7b3e43`, not the then-head).

Order (no rebase, no force-push): spec+plan `61f8e55` on `agent/di2-spec` (R2-A1, HH-21e pre-registered, section 7 known
limitation, D-DI2-3), merged here by `b3ec287`; red tests `a4bfb39` (3 failed on behaviour: basis `MEASURED` where `ASSUMED`
is required; CI red as expected, run https://github.com/bnjmnsmith6/guppi/actions/runs/44467604009, 11:47 to 11:59 PM CT
Nov 18); fix `1c2edd1`; mutation suite gains the new file `85a1dde`; post-code tests after mutation run 7 `5c1f858`.

| Finding | Fix | Tests |
|---|---|---|
| **R2-B1** a stale hub assumption is shown as `Observed: "TV A" power reported "off"`: the `READING_VS_SUGGESTION` side was `(STALE, "off", MEASURED)` | `household._side_of_point` takes the basis of the observation behind the value (spec 4.3 as amended): `KNOWN`/`ESTIMATED` from the kernel status (unchanged); `STALE` is `MEASURED` only when every excluded observation with the `last_observed` value and observed time was recorded `measured`, else `ASSUMED`; anything else `ASSUMED`. Callers pass `timeline.observation_details` for the point (`_point_side`). The renderer was already right for an `ASSUMED` point side (`HH_SIDE_POINT_ASSUMED`, tagged `ESTIMATED`). | `test_di2_review2.py` (HH-21e, from the recheck2.md text only): main case (stale assumption → `ASSUMED`, `HH_SIDE_POINT_ASSUMED`, no DI-2 line tagged `OBSERVED` or worded "Observed"/"reported" carries it), (a) fresh assumption stays `ESTIMATED`, (b) stale measured report stays `HH_SIDE_POINT` `OBSERVED`, (c) measured/assumed tie fails closed, unit: a stale side with no detail fails closed; post-code: older assumption vs newer measured (O141, O143), no-value side basis (O151) |

HH-21e uses a test-local copy of the DI-2 manifest (`di2_world.manifest_with_assumed`) that adds an `#assumed` route for
`binary_sensor.tv_a_power`, with both routes marked `same_root`; the shipped `governance.json` is unchanged. M1's own `STALE`
line in `is_on` still says "last reported" for the stale assumption (M1 code; spec section 7 known limitation; the HH-21e
checks cover DI-2's `HH_*` lines only).

**Verification at `5c1f858`** (the code and test head; the docs commit after it changes only this file):
- Full offline suite under `unshare -rn` (loopback up), Python 3.13.5, pytest 9.1.1 (`/tmp/guppi-tools-venv`): **3826 passed**
  in 495.24s (12:24 to 12:32 AM CT Nov 19). The same suite at `85a1dde` (before the two post-code tests): 3824 passed
  (11:53 PM Nov 18 to 12:04 AM CT Nov 19).
- pyflakes 4.0.1 clean on src, tests, tools; `agentops validate` ok; `agentops ci-check` ok, kernel diff: none, against `main`
  and `agent/di2-spec` (`61f8e55`). `git diff af93d98` and `git diff 4b39b35` of `src/guppi/kernel`: empty.
- CI `test` success on `5c1f858`: https://github.com/bnjmnsmith6/guppi/actions/runs/44471910182 (12:24:18 to 12:33:45 AM CT).
  CI `test` on the red commit `a4bfb39` was **failure** as expected (https://github.com/bnjmnsmith6/guppi/actions/runs/44467604009).
  CI `test` success on the fix `1c2edd1`: https://github.com/bnjmnsmith6/guppi/actions/runs/44467689636 (11:48 to 11:55 PM CT Nov 18).
  CI `test` success on #36 `61f8e55`: https://github.com/bnjmnsmith6/guppi/actions/runs/44467512410 (11:46:57 to 11:57:42 PM CT Nov 18).

**Mutation, full DI-2 set, at the pushed code head `5c1f858` (run 8),** under `unshare -rn`, `--jobs 3`, Python 3.13.5
(12:24 to 12:34 AM CT Nov 19): **raw 467/488 killed (95.70%)**; **by source (the tool's "unique", distinct mutated file
contents) 466/487 (95.69%)**; **unique by label 467/488 (95.70%)**. Labels are all distinct here, so unique by label equals
raw. 21 survivors, 0 listed equivalent. The 21 sites are the same carried survivors as run 7 (and the same sites Bedrock
reproduced at `b8cab07` / run 6).

Run 7 at `85a1dde` (fix plus test file, before the post-code tests): 24 survivors, by source 463/487 (95.07%), raw 464/488
(95.08%): the 21 carried survivors plus 3 new ones in the new `_side_of_point` code (O141, O143 `and`->`or` in the "behind"
filter; O151 the no-value basis literal). Two post-code tests (labelled) kill all three (focused run 3/3).

**Survivors at run 8 (21), not proven equivalent, so they stay counted as survivors:**

- O050 `household.py:178:67` `"NONE"`→`"MUTATED"`
- O051 `household.py:178:75` `"ORPHAN"`→`"MUTATED"`
- O052 `household.py:178:87` `"ORPHAN"`→`"MUTATED"`
- O162 `household.py:317:15` `any`→`all`
- O185 `answers.py:100:37` `"OBS_SAME_DEVICE"`→`"MUTATED"`
- O190 `answers.py:101:74` `"INF_DRAW_MAYBE_ON"`→`"MUTATED"`
- O191 `answers.py:101:95` `"INF_DRAW_MAYBE_OFF"`→`"MUTATED"`
- O224 `answers.py:138:44` `and`→`or`
- O228 `answers.py:142:77` `"DEVICE_CONFLICT"`→`"MUTATED"`
- O244 `answers.py:171:19` `<`→`<=`
- O271 `answers.py:200:77` `min`→`max`
- O341 `answers.py:265:30` `not`→`''`
- O342 `answers.py:266:28` `"HH_SIDE_POINT_DISPUTED"`→`"MUTATED"`
- O343 `answers.py:266:93` `0`→`1`
- O344 `answers.py:266:119` `1`→`0`
- O345 `answers.py:266:119` `1`→`2`
- O363 `answers.py:283:23` `and`→`or`
- O368 `answers.py:285:21` `and`→`or`
- O380 `answers.py:303:69` `1`→`0`
- O382 `answers.py:303:115` `0`→`1`
- O440 `answers.py:358:34` `1`→`2`

**Correction (run-6 head).** Round 1's hand-off to the reviewer reported run 6 (442/463 unique) as if it were at the PR head.
Run 6 was at `f7b3e43`; the head was `b8cab07` (code `235d6f1`). Bedrock's own run at `b8cab07` gave 453/474 by source,
454/475 raw, the same 21 survivor sites. Every number in this section is from a run at the commit named.

**Disclosures for this round:**
- **Integrity incident (round 1).** The round-1 PR-B review pack contained `probes/test_bedrock_p3b.py` and
  `probes/test_bedrock_o346b.py`, byte-identical to files in Bedrock's private `RND/scratch` (Bedrock re-check 2). Bedrock had
  not sent them. Bedrock's scratch folder also held its hidden set B; GUPPI Lead's round-1 statement that set B "was not seen
  or run here" (section 7) therefore cannot be verified, and Bedrock has **retired set B to regression only**. A fresh hidden
  set is needed for any scored head. This round read nothing under `/workspace/pbca` except `RND/recheck2.md` and
  `RND/critique.md`, and wrote only the two `INPUT/` folders. The two probe files are not in the new pack; HH-21e and the
  post-code tests were written from the recheck2.md text and the code.
- Bedrock's B-15 re-run: PASS at `b8cab07` (one run, 11:36 PM CT Nov 18). Not a scored blind result.
- No kernel change. `di-enrollment-gate.json` untouched. No authority, capability or command surface added. No monkeypatches
  in `test_di2_review2.py`.
- First suite and mutation attempts at `85a1dde` failed on the box's inode exhaustion (`No space left on device`), not on
  code; they were discarded (the void mutation log is kept in the work folder) and re-run.
- The offline suite and the mutation tool run the repo's own `test_di2_withheld.py` (W2 set, written by the implementing
  agent), as before; its case files were not opened this round.

## 10. Fixes after Bedrock's re-check 3 of `9102734` (R3-A1, R3-B1, wording sweep; 2026-11-19 America/Chicago)

Re-check: `/workspace/pbca/guppi-di2-impl/RND/recheck3.md` (sha256 `5b17944907cb2eca94f9f3b1b5f0acfe6ba18f9c7b6b26bba65fd964768ceab5`,
verified), advisory only. Findings: **R3-A1** (#36, spec 4.4/4.5): the short answer and change lines had no assumed-basis
form, so a stale or replaced hub assumption read as "The last power report ... said" / "the last reading became too old" /
"reported X, then Y"; **R3-B1** (#38): `_short` and `changes` did not take a basis at all; should-fix: `_basis` fail-closed
unit test; a sweep of every report / reported / reading / observed / measured line. Round-2 leftovers R2-A1 and R2-B1 were
already closed.

**Order (no rebase, no force-push).** On `agent/di2-spec`: `66c665f` (R3-A1 spec: assumed variants for the short answer, the
change lines, conflict heads, the room heading and caveat, held note, verdict and flag words; "Basis of a change"; DISPUTED side
basis; HH-21f (V13, V16, measured control) and HH-21g (sweep cases 1-9) pre-registered; D-DI2-4), then `45b843e`, `3478940`,
`a828512` (sweep-driven spec wording; the caveat's assumed form no longer says "reported"; section 7 lists the M1 lines an
assumption can reach). On `agent/di2-household`: merge of `66c665f` by `c7edec7`; **red tests first** `0529d40`
(`test_di2_review3.py`: 12 failed, 2 passed, on behaviour); test amendments before the fix `a61b394` (disclosed below; a true red
run in a clean worktree at `a61b394`: 14 failed, 25 passed); **fix** `a62ec30` (focused: 39 passed); post-code sweep pin
`5315282`; tools `ebe2b4d`; mutation run 9 at `ebe2b4d` (raw 542/585, 43 survivors); dead-code removal `346c764`; post-code tests
`3b7acad`; tools `6d6fbc4`; mutation run 10 at `6d6fbc4` (pre-honesty harness; raw 563/579, 16 survivors); harness honesty fix
`c359d53`; merge of `a828512` by `efd4101`; this docs commit.

| Finding | Fix | Tests |
|---|---|---|
| **R3-A1** spec | 4.4 short answer and change lines take their basis from 4.3 (`_point_side` / `_basis`), failing closed to ASSUMED: `SHORT_STALE_ASSUMED`, `SHORT_CONFLICT_ASSUMED`, `CHG_VALUE_ASSUMED`, `CHG_STALE_ASSUMED`, `CHG_UNKNOWN_ASSUMED`, `CHG_INVALID_ASSUMED`; "Basis of a change" (before basis for VALUE_CHANGED / BECAME_UNKNOWN, after basis for BECAME_STALE / BECAME_INVALID); assumed room head and caveat when any listed change is ESTIMATED | plan HH-21f, HH-21g (pre-registered in `66c665f`, before the red tests) |
| **R3-B1** code | `household.point_basis` (INVALID: basis of the excluded INVALID / LATEST_INVALID observations; else the 4.3 side basis); `answers._change_tid`; `_short` stale and conflict variants; conflict heads `_ASSUMED` when a side carries an assumption (`_carries_assumption`; not for SUGGESTIONS_DISAGREE, whose sides are KNOWN points); DISPUTED side MEASURED only when every contender is measured; held line per (entity, basis); verdict "replaced by a newer assumption"; re-sent flag words by the route the entry came through (`_flag`). 12 templates added to `TEMPLATES.json` (sha re-pinned in `di2_answers.py`); **no existing template text changed**; golden output unchanged | `test_di2_review3.py` HH-21f V13 short and change, V16, control; HH-21g (1)-(9) |
| should-fix `_basis` | already fail-closed; now pinned | `test_basis_fails_closed_to_assumed` (None, "estimated", "", "MEASURED" -> ASSUMED; "measured" -> MEASURED) |
| sweep | table below (and `03-WORDING-SWEEP.md` in the review pack); 12 templates and 2 vocabulary words fixed red-first | `test_di2_sweep3.py` (post-code: every keyword template and word must be classified) and HH-21g (9) property |
| mutation honesty | each job gets its own `--basetemp` and `TMPDIR` inside its tree copy; a mutant is KILLED only when pytest exits 1 with a real FAILED test; exit 2, import/collection errors, compile-time syntax, errors-only, and tmp FileNotFoundError are GLOBAL (not kills) | `c359d53`; 5 random run-10 kills hand-applied with the new harness (seed 20261119: O001, O206, O248, O486, O523): 5/5 behavioural, 0 GLOBAL |

**Wording sweep (counts; the full table is also `03-WORDING-SWEEP.md` in the PR-B review pack, generated from the code, the
pinned classification in `test_di2_sweep3.py` and the spec at `a828512`).**
- DI-2 templates containing report / reported / reading / observed / measured: **51** (of 69). VARIANT 17 (an assumed form
  chosen by the 4.3 basis; **12 added this round**), SELF 17 (themselves the assumed form), NO_ASSUMED 17 (shown never to
  receive an assumed value, each with a code reference and a test).
- NO_ASSUMED reasons: KNOWN-only heads and lines (`SHORT_REPORTED`, `SHORT_REPORTED_UNCERTAIN`, `CHG_FIRST`, `CHG_RECOVERED`:
  KNOWN needs a measured supporting claim, kernel `project.py:270`; an ESTIMATED after is `CHG_ASSUMED` first); inferences from
  KNOWN points only (`SHORT_PROBABLY`, `SHORT_MAYBE`, `CONF_SUGGESTIONS`, `SIDE_INFERRED`: `infer.py:156-171`); negations with
  no value slot (`SHORT_UNKNOWN`, `SHORT_NO_POWER`, `SIDE_POINT_NONE`, `FRESH_DEVICE_NONE`, `FRESH_SOURCE_NONE`, `ROOM_NONE`);
  set-aside entries that never reach the kernel (`ROOM_ASIDE`, `CONF_IDENTITY`); `REG_HINT_INFERRED` (registry fact, no value).
- Vocabulary words: 3 checked, 2 fixed (verdict, re-sent flag); "observed after now" (a reason word) classified SELF; flagged
  for Bedrock as a judgment call.
- M1 lines DI-2 shows verbatim: 22 keyword templates checked; **5 reachable by an assumption** (`STALE`, `UNK_UNREADABLE`, `CROSSCHECK`,
  `DISPUTED`, `NOTE_REPEATED`). One additional slot-filled rendered phrase: M1 `INF_CARRIED` `{carried}` can say "it comes from the
  same device as the reading it is about" when a same-device inference is about a hub assumption (REACHABLE, HH-21g (3); the
  template itself has none of the words). **Not fixed**: DI-2 may not edit M1 (`explain.py` byte-identical, HH-44); listed in spec
  section 7 as a known limitation (`3c7da50`). The HH-21g checks cover DI-2's `HH_*` lines only. Two further M1 notes
  (`NOTE_UNKNOWN_REASON`, `NOTE_TIME_MISSING`) are possible but not demonstrated, and are also named in section 7.
- Spec section 4 lines with the words: 69 (DATA 15, VARIANT 4, RULE 44, NO_ASSUMED 6).

The full wording-sweep tables (DI-2 templates, vocabulary words, M1 lines, and spec section 4 lines) are in
`03-WORDING-SWEEP.md` and are copied under that heading at the end of this section.

**Verification at the code head `efd4101`** (production code is `c359d53`, which only changes the mutation tool, on top of
`6d6fbc4`; later commits on this branch are docs and the merge of spec `3c7da50`):
- Full offline suite under `unshare -rn` (loopback up), Python 3.13.5, pytest 9.1.1 (`/tmp/guppi-tools-venv`): **3851 passed**
  in 532.92s (2:01:55 to 2:10:48 AM CT Nov 19). The same suite at `ebe2b4d` (before post-code3 and the later tools/docs
  commits): 3844 passed (about 1:16 to 1:24 AM CT).
- pyflakes 4.0.1 clean on src, tests, tools; `agentops validate` ok; `agentops ci-check --base af93d98 --head HEAD` ok,
  46 commits, kernel diff: none; `ci-check --base a828512 --head HEAD` ok, 36 commits, kernel diff: none.
  `git diff af93d98` and `git diff 4b39b35` of `src/guppi/kernel`: empty.
- CI `test` success on #36 `a828512`: https://github.com/bnjmnsmith6/guppi/actions/runs/44478435676 (1:17:12 to 1:28:22 AM CT).
  CI `test` success on the merge head `efd4101`: https://github.com/bnjmnsmith6/guppi/actions/runs/44484055335 (2:00:52 to 2:12:06 AM CT).
  CI `test` success on the harness fix `c359d53`: https://github.com/bnjmnsmith6/guppi/actions/runs/44484015281 (2:00:36 to 2:12:02 AM CT).
  CI `test` success on `6d6fbc4`: https://github.com/bnjmnsmith6/guppi/actions/runs/44481801241 (1:43:24 to 1:50:55 AM CT).
  CI `test` on the red commit `0529d40` was **failure** as expected (https://github.com/bnjmnsmith6/guppi/actions/runs/44477481410, 1:09:48 to 1:20:19 AM CT).
  CI `test` on the amended red commit `a61b394` was **failure** as expected (https://github.com/bnjmnsmith6/guppi/actions/runs/44477850311, 1:12:39 to 1:23:21 AM CT).
  CI `test` success on the fix `a62ec30`: https://github.com/bnjmnsmith6/guppi/actions/runs/44477860162 (1:12:44 to 1:24:26 AM CT).
  A wrap-up re-check of every template, vocabulary word, M1 line, and spec 4.x line containing report / reported / reading / observed / measured confirmed the counts above and found one missed rendered phrase: M1 `INF_CARRIED` `{carried}` ("the reading it is about") on a hub-assumption subject, demonstrated on the existing HH-21g (3) scene. Documented in the tables below and in spec section 7 (`3c7da50`, merged by `869068b`). No production-code change.

**Mutation.** **Mutation, full DI-2 set, at the pushed code head `efd4101` (run 11; production code same as `6d6fbc4`, harness honesty fix `c359d53`),** under `unshare -rn`, `--jobs 3`, Python 3.13.5 (2:11:42 to 2:36:51 AM CT Nov 19). Honest classifier: a mutant is KILLED only when pytest exits 1 with a real FAILED test; GLOBAL (exit 2, import/collection, compile-time syntax, errors-only, tmp FileNotFoundError) and TIMEOUT are not counted as kills. Each worker had its own `--basetemp` and `TMPDIR`.

- **unique-by-label: 563/579 killed (97.24%)**
- **by-source** (distinct mutated file contents; the tool's historic "unique"): **562/578 killed (97.23%)**
- **raw: 563/579 killed (97.24%)**
- **0 GLOBAL, 0 TIMEOUT**, 16 survivors, 0 listed equivalent. All catalogue mutants killed.

Five randomly chosen kills from run 10 were hand-applied at this head with the new harness (seed 20261119: O001, O206, O248, O486, O523): **5/5 behavioural kills** (pytest exit 1, a real FAILED test), 0 GLOBAL.

Run 10 at `6d6fbc4` (same production code, pre-honesty harness, 1:43 to 1:58 AM CT) gave the same counts and the same 16 survivor sites, so the old shared-basetemp did not inflate that run's score. Run 9 at `ebe2b4d` (before the post-code3 tests and the dead-code removal): raw 542/585 (92.65%), by-source 541/584, 43 survivors (21 carried plus 22 new in the fix code; the labelled post-code tests and dead-code removal closed the new ones that were testable).

**Survivors at run 11 (16), not proven equivalent, so they stay counted as survivors:**

- O050 `household.py:178:67` `"NONE"`→`"MUTATED"`
- O051 `household.py:178:75` `"ORPHAN"`→`"MUTATED"`
- O052 `household.py:178:87` `"ORPHAN"`→`"MUTATED"`
- O182 `household.py:332:15` `any`→`all`
- O205 `answers.py:114:37` `"OBS_SAME_DEVICE"`→`"MUTATED"`
- O210 `answers.py:115:74` `"INF_DRAW_MAYBE_ON"`→`"MUTATED"`
- O211 `answers.py:115:95` `"INF_DRAW_MAYBE_OFF"`→`"MUTATED"`
- O238 `answers.py:154:44` `and`→`or`
- O319 `answers.py:224:19` `<`→`<=`
- O346 `answers.py:254:77` `min`→`max`
- O452 `answers.py:345:23` `and`→`or` (`head == "STALE" and p.last_observed`; equivalent under the kernel invariant that `last_observed` is STALE-only)
- O460 `answers.py:348:21` `and`→`or` (`head == "EST" and p.status is Status.ESTIMATED`; equivalent because the EST headline is emitted only for an ESTIMATED point)
- O472 `answers.py:366:69` `1`→`0`
- O474 `answers.py:366:115` `0`→`1`
- O503 `answers.py:403:75` `>`→`>=`
- O529 `answers.py:422:34` `1`→`2`

**Disclosures for this round:**
- **Test amendments before the fix (`a61b394`).** Two earlier tests asserted the measured conflict short answer for a dispute
  that includes a hub assumption: `test_di2_review1.py` HH-21b and `test_di2_review2.py` HH-21e now expect
  `HH_SHORT_CONFLICT_ASSUMED`, as HH-21g (2)/(3) pre-registers and HH-21e is amended in `66c665f`. The HH-21g (9) property was
  narrowed to lines about the assumed target and its room (`_about`): unrelated rooms' measured caveat was otherwise flagged.
- **Invalidated local red log.** The first local red run at `a61b394` passed because the fix was still in the working tree.
  That log was discarded; the red evidence is a re-run in a clean temporary worktree at `a61b394` (14 failed, 25 passed), plus
  CI failure on the pushed `a61b394`.
- **Monkeypatches and stubs.** HH-21g (8) wraps `timeline.timeline` for the renderer only (no synthetic scene takes a projection
  from ESTIMATED to UNKNOWN; the kernel keeps an expired claim as STALE). `test_di2_postcode3.py` uses plain stub objects and
  monkeypatches `timeline.observation_details`, `household._point_side` and `household.staleness` for unit-level checks.
- **Post-code tests.** `test_di2_sweep3.py` (`5315282`) and `test_di2_postcode3.py` (`3b7acad`, after mutation run 9) were
  written after the fix; they are not pre-registered cases. The HH-21f V16 control in the plan (`66c665f`, before the red
  tests) is measured on then measured off, because on then on gives no change at all; the test also asserts that no-change case.
  A first draft of the sweep3 suggestion test wrongly expected no "probably" short answer; the measured draw legitimately
  suggests "off", and the committed test expects that.
- **Dead code removed (`346c764`).** `_CHANGE` entries for BECAME_STALE / UNKNOWN / INVALID were unreachable after the fix
  (run 9 survivors O227, O228, O231-O234). Removing them removes those mutation sites; no behaviour change.
- **No padding of assumed-vs-observed survivors after run 10.** Of the 16 survivors at `6d6fbc4`, two sit next to assumed
  wording (`O452` `head == "STALE" and p.last_observed`, `O460` `head == "EST" and p.status is Status.ESTIMATED`). Both are
  equivalent under kernel invariants (`last_observed` is STALE-only, contract `project.py` / `contract.py:367`; the EST
  headline is emitted only for an ESTIMATED point). A fresh-assumption scene already asserts `HH_SHORT_ASSUMED`
  (`test_di2_sweep3.py`). The other 14 are grouping labels, name-helper conjunctions, unused inference tags, or similar
  low-impact sites, not assumed-versus-observed wording or tags. No test was added just to raise the score.
- **M1 limitation.** Five M1 templates plus the `INF_CARRIED` `{carried}` phrase can still word an assumption as a report or reading (above). Not fixed in DI-2.
- **Set B** stays retired to regression only (section 9); a fresh hidden set is needed for any scored head. The builder
  who started this round verified `RND/recheck3.md` (sha256 `5b179449…`) and wrote HH-21f/21g from that text and the
  code. The completing builder, under `/workspace/pbca`, read only our own `INPUT/` folders (including `00-README.md`,
  `SHA256SUMS`, and bundle-refs of the previous pack) and did not read `RND/scratch`, hidden, `WITHHELD*`, or
  `withheld*` paths, and did not re-open any `RND/*.md` this session. The previous `INPUT/` contents were moved to
  GUPPI Lead's work folder before the new packs were written. No Bedrock probe file was used.
- No kernel change; `di-enrollment-gate.json` untouched; no authority, capability or command surface added. Shipped
  `governance.json` unchanged (HH-21f/g use the shipped `light.lamp_c#assumed` route or the test-local `manifest_with_assumed`).
- The mutation tool's baseline still runs in the parent TMPDIR (one process, before the worker pool). Each worker job uses
  its own `--basetemp` and `TMPDIR` inside its copy. The official counts are from the honest classifier in `c359d53`.

### Wording-sweep tables

## 03 - Wording sweep (Bedrock re-check 3, item 4)

Scope: every DI-2 template and vocabulary word, every M1 line DI-2 shows verbatim, and every spec section 4.x line whose text
contains report / reported / reading / observed / measured (case-insensitive). Classes: **VARIANT** (has an assumed-basis
variant, chosen by the section 4.3 basis, failing closed to ASSUMED), **SELF** (is itself an assumed form), **NO_ASSUMED**
(shown never to receive an assumed value: code reference and test). The DI-2 classification is pinned by
`tests/device_intelligence/test_di2_sweep3.py` (a new keyword template without a class fails the test).

### A. DI-2 templates (answers.TEMPLATES)

| # | Template | Tag | Text | Class | Variant / reason | Code reference | Test | New this round |
|---|---|---|---|---|---|---|---|---|
| 1 | `HH_SHORT_REPORTED` | ANSWER | {name} power was reported {value}; the readings are below. | NO_ASSUMED | M1 OBS_* head only for a KNOWN point; KNOWN needs a measured supporting claim (kernel rule 6) | explain.py _observation: OBS_* only under Status.KNOWN; kernel project.py:270 KNOWN unless every supporting claim is estimated | sweep3 fresh_assumption; review3 hh21g_9 property |  |
| 2 | `HH_SHORT_REPORTED_UNCERTAIN` | ANSWER | {name} power was reported {value}, with an uncertainty noted below. | NO_ASSUMED | as HH_SHORT_REPORTED | as HH_SHORT_REPORTED | as HH_SHORT_REPORTED |  |
| 3 | `HH_SHORT_CONFLICT` | ANSWER | Unclear. Readings about {name} power point different ways, and GUPPI does not pick one. | VARIANT | HH_SHORT_CONFLICT_ASSUMED |  | review3 hh21g_2, hh21g_3; review1 hh21b; review2 hh21e | yes (variant added) |
| 4 | `HH_SHORT_CONFLICT_ASSUMED` | ANSWER | Unclear. What GUPPI has about {name} power, including the hub's assumption (not measured), points different ways, and GUPPI does not pick one. | SELF | names the hub's assumption, not measured |  | review3 hh21g_9 property | yes (new template) |
| 5 | `HH_SHORT_STALE` | ANSWER | Not known now. The last power report for {name} said {value}, but it is too old to describe now. | VARIANT | HH_SHORT_STALE_ASSUMED |  | review3 hh21f_v13_short, hh21f_control | yes (variant added) |
| 6 | `HH_SHORT_STALE_ASSUMED` | ANSWER | Not known now. The hub last assumed {value} for {name} power; it was not measured, and it is too old to describe now. | SELF | the hub last assumed; not measured |  | review3 hh21g_9 property | yes (new template) |
| 7 | `HH_SHORT_ASSUMED` | ANSWER | Not measured. The hub assumes {value} for {name} power; nothing measured it. | SELF | Not measured. The hub assumes |  | review3 hh21g_9 property |  |
| 8 | `HH_SHORT_PROBABLY` | ANSWER | Not known. Nothing current reports {name} power; other readings suggest it is probably {value}, but nothing has confirmed it. | NO_ASSUMED | INF_* head only when power is not KNOWN/ESTIMATED/STALE/DISPUTED; inferences read KNOWN points only | explain.py _HEADLINE_RANK (STALE 2, EST 3 < INF 4); infer.py:156-171 KNOWN only | sweep3 suggestion test; review3 hh21g_9 |  |
| 9 | `HH_SHORT_MAYBE` | ANSWER | Not known. Nothing current reports {name} power; other readings suggest it may be {value}, but nothing has confirmed it. | NO_ASSUMED | as HH_SHORT_PROBABLY | as HH_SHORT_PROBABLY | as HH_SHORT_PROBABLY |  |
| 10 | `HH_SHORT_UNKNOWN` | ANSWER | Not known. GUPPI has no current reading of {name} power and nothing that suggests a value. | NO_ASSUMED | negation with no value slot ('no current reading') | template slots: name only | review3 hh21g_9 (renders for the unreadable assumption; negation only) |  |
| 11 | `HH_SHORT_NO_POWER` | ANSWER | Not known. GUPPI has no power property for {name}; a media session is not a power reading. | NO_ASSUMED | negation with no value slot ('not a power reading') | template slots: name only | slot set: name only |  |
| 12 | `HH_CONF_SOURCES` | CONFLICT | Conflict about {name} {prop}: sources report different values, and GUPPI does not pick one. | VARIANT | HH_CONF_SOURCES_ASSUMED |  | review3 hh21g_2 | yes (variant added) |
| 13 | `HH_CONF_SOURCES_ASSUMED` | CONFLICT | Conflict about {name} {prop}: the values GUPPI has, including the hub's assumption (not measured), differ, and GUPPI does not pick one. | SELF | names the hub's assumption, not measured |  | review3 hh21g_9 property | yes (new template) |
| 14 | `HH_CONF_READING` | CONFLICT | Conflict about {name} {prop}: a reading and a suggestion point different ways, and GUPPI does not pick one. | VARIANT | HH_CONF_READING_ASSUMED |  | review3 hh21g_3 | yes (variant added) |
| 15 | `HH_CONF_READING_ASSUMED` | CONFLICT | Conflict about {name} {prop}: the hub's assumption (not measured) and a suggestion point different ways, and GUPPI does not pick one. | SELF | the hub's assumption (not measured) |  | review3 hh21g_9 property | yes (new template) |
| 16 | `HH_CONF_SUGGESTIONS` | CONFLICT | Conflict about {name} {prop}: suggestions from different readings point different ways, and GUPPI does not pick one. | NO_ASSUMED | its sides are the basis points of inferences, which are KNOWN only, so MEASURED | infer.py:156-171 (KNOWN media/draw); household._side_of_point KNOWN -> MEASURED | sweep3 suggestion test |  |
| 17 | `HH_CONF_IDENTITY` | CONFLICT | Conflict: devices {device} and {other} share a strong identifier, so reports from both are set aside. | NO_ASSUMED | no value slot; set-aside entries are never ingested (replay: quarantined -> skipped) | replay.py: quarantined entity -> skipped, never kernel.ingest | slot set: device, other |  |
| 18 | `HH_SIDE_REPORT` | OBSERVED | Observed: {entity} reported {value} for {name} {prop} ({age}, {time}). | VARIANT | HH_SIDE_ASSUMED |  | review1 hh21b |  |
| 19 | `HH_SIDE_POINT` | OBSERVED | Observed: {name} {prop} reported {value} ({age}, {time}). | VARIANT | HH_SIDE_POINT_ASSUMED |  | review2 hh21e |  |
| 20 | `HH_SIDE_POINT_DISPUTED` | OBSERVED | Observed: the sources for {name} {prop} disagree. | VARIANT | HH_SIDE_POINT_DISPUTED_ASSUMED |  | review3 hh21g_4 | yes (variant added) |
| 21 | `HH_SIDE_POINT_DISPUTED_ASSUMED` | ESTIMATED | The sources for {name} {prop}, including the hub's assumption (not measured), disagree. | SELF | including the hub's assumption (not measured) |  | review3 hh21g_9 property | yes (new template) |
| 22 | `HH_SIDE_POINT_NONE` | UNKNOWN | No current reading of {name} {prop}. | NO_ASSUMED | value None: negation with no value slot ('No current reading') | answers._side_lines: s.value is None branch | slot set: name, prop |  |
| 23 | `HH_SIDE_ASSUMED` | ESTIMATED | Assumed, not measured: the hub assumes {value} for {name} {prop} through {entity} ({age}, {time}). | SELF | Assumed, not measured |  | review3 hh21g_9 property |  |
| 24 | `HH_SIDE_POINT_ASSUMED` | ESTIMATED | Assumed, not measured: the hub assumes {value} for {name} {prop} ({age}, {time}). | SELF | Assumed, not measured |  | review3 hh21g_9 property |  |
| 25 | `HH_SIDE_INFERRED` | INFERRED | Inferred, not observed: {basis} suggests {name} {prop} {strength} {value}; not confirmed. | NO_ASSUMED | an inference ('not observed'); its basis is a KNOWN point | infer.py:156-171 | sweep3 suggestion test |  |
| 26 | `HH_FRESH_DEVICE` | FRESHNESS | {device}: {current} of {total} reporting entities current; newest report {age} ({time}). | VARIANT | HH_FRESH_DEVICE_ASSUMED |  | HH-21d tests (review1) |  |
| 27 | `HH_FRESH_DEVICE_ASSUMED` | ESTIMATED | {device}: {current} of {total} reporting entities current; newest item is the hub's assumption {age} ({time}). | SELF | the hub's assumption |  | review3 hh21g_9 property |  |
| 28 | `HH_FRESH_DEVICE_NONE` | FRESHNESS | {device}: no reports yet. | NO_ASSUMED | NO_REPORTS only when no route of the device, #assumed included, has any observation | household._kernel_placement: NO_REPORT iff no observation; _device_verdict NO_REPORTS iff all NO_REPORT | slot set: device; review3 hh21g_9 |  |
| 29 | `HH_FRESH_SOURCE` | FRESHNESS | {entity}: {verdict} (last report {age}, {time}). | VARIANT | HH_FRESH_SOURCE_ASSUMED |  | review1 hh21b; review3 hh21g_5 |  |
| 30 | `HH_FRESH_SOURCE_EXCLUDED` | FRESHNESS | {entity}: not used: {reason} (last report {age}, {time}). | VARIANT | HH_FRESH_SOURCE_EXCLUDED_ASSUMED |  | review1 O268 (monkeypatch, disclosed) |  |
| 31 | `HH_FRESH_SOURCE_ASSUMED` | FRESHNESS | {entity}, the hub's assumed state (not measured): {verdict} (last assumption {age}, {time}). | SELF | the hub's assumed state (not measured); verdict words from the assumed map |  | review3 hh21g_9 property |  |
| 32 | `HH_FRESH_SOURCE_EXCLUDED_ASSUMED` | FRESHNESS | {entity}, the hub's assumed state (not measured): not used: {reason} (last assumption {age}, {time}). | SELF | the hub's assumed state (not measured) |  | review3 hh21g_9 property |  |
| 33 | `HH_FRESH_SOURCE_NONE` | FRESHNESS | {entity}: no report yet. | NO_ASSUMED | only when the entity has no observation on any route, #assumed included | answers.freshness_lines: only when f.entities[entity] == NO_REPORT (every route, #assumed included) | slot set: entity; review3 hh21g_9 |  |
| 34 | `HH_FRESH_HELD` | NOTE | Note: an earlier report from {entity}, received before it was set aside, still counts in the kernel's answer. | VARIANT | HH_FRESH_HELD_ASSUMED |  | review3 hh21g_6 | yes (variant added) |
| 35 | `HH_FRESH_HELD_ASSUMED` | NOTE | Note: an earlier hub assumption for {entity} (not measured), received before it was set aside, still counts in the kernel's answer. | SELF | an earlier hub assumption (not measured) |  | review3 hh21g_9 property | yes (new template) |
| 36 | `HH_REG_HINT_INFERRED` | INFERRED | Inferred, not observed: the shared identifier suggests that integration is probably the same device as {device}; not confirmed, and not grouped. | NO_ASSUMED | a registry inference ('not observed'); no value slot | template slots: device only | slot set: device |  |
| 37 | `HH_ROOM_HEAD` | ANSWER | Reported changes in {room} after {since} up to {now}: | VARIANT | HH_ROOM_HEAD_ASSUMED |  | review3 hh21f_v13_change, hh21f_v16 | yes (variant added) |
| 38 | `HH_ROOM_HEAD_ASSUMED` | ANSWER | Changes in {room} after {since} up to {now}, including the hub's assumptions (not measured): | SELF | including the hub's assumptions (not measured) |  | review3 hh21g_9 property | yes (new template) |
| 39 | `HH_ROOM_NONE` | ANSWER | No reported change in {room} after {since} up to {now}. | NO_ASSUMED | only when no change of any basis is listed (every change kind renders a line) | answers.changes: changed = bool(out); every change kind renders a line | slot set: room, since, now |  |
| 40 | `HH_CHG_FIRST` | OBSERVED | {name} {prop}: first reading {after} ({time}). | NO_ASSUMED | after is KNOWN: an ESTIMATED after renders HH_CHG_ASSUMED first | answers._change_tid: ESTIMATED after returns HH_CHG_ASSUMED first | sweep3 fresh_assumption |  |
| 41 | `HH_CHG_VALUE` | OBSERVED | {name} {prop}: reported {before}, then {after} ({time}). | VARIANT | HH_CHG_VALUE_ASSUMED |  | review3 hh21f_v16, control | yes (variant added) |
| 42 | `HH_CHG_VALUE_ASSUMED` | ESTIMATED | {name} {prop}: the hub assumed {before} (not measured), then {after} was reported ({time}). | SELF | the hub assumed X (not measured); 'then Y was reported' is the KNOWN after value |  | review3 hh21g_9 property | yes (new template) |
| 43 | `HH_CHG_RECOVERED` | OBSERVED | {name} {prop}: a current reading returned: {after} ({time}). | NO_ASSUMED | after is KNOWN: an ESTIMATED after renders HH_CHG_ASSUMED first | answers._change_tid: ESTIMATED after returns HH_CHG_ASSUMED first | sweep3 fresh_assumption (RECOVERED to ESTIMATED is CHG_ASSUMED) |  |
| 44 | `HH_CHG_ASSUMED` | ESTIMATED | {name} {prop}: the hub now assumes {after}; not measured ({time}). | SELF | the hub now assumes; not measured |  | review3 hh21g_9 property |  |
| 45 | `HH_CHG_STALE` | OBSERVED | {name} {prop}: the last reading became too old to describe now ({time}). | VARIANT | HH_CHG_STALE_ASSUMED |  | review3 hh21f_v13_change, control | yes (variant added) |
| 46 | `HH_CHG_STALE_ASSUMED` | ESTIMATED | {name} {prop}: the hub's last assumption became too old to describe now; it was not measured ({time}). | SELF | the hub's last assumption; not measured |  | review3 hh21g_9 property | yes (new template) |
| 47 | `HH_CHG_UNKNOWN` | UNKNOWN | {name} {prop}: no current reading any more ({time}); this is not the same as off. | VARIANT | HH_CHG_UNKNOWN_ASSUMED |  | review3 hh21g_8 (monkeypatch, disclosed) | yes (variant added) |
| 48 | `HH_CHG_INVALID` | UNKNOWN | {name} {prop}: the latest reading could not be read ({time}). | VARIANT | HH_CHG_INVALID_ASSUMED |  | review3 hh21g_1 | yes (variant added) |
| 49 | `HH_CHG_INVALID_ASSUMED` | ESTIMATED | {name} {prop}: the hub's latest assumed value could not be read; it was not measured ({time}). | SELF | the hub's latest assumed value; not measured |  | review3 hh21g_9 property | yes (new template) |
| 50 | `HH_ROOM_ASIDE` | NOTE | Note: reports from {entity} were set aside: {why} ({time}). | NO_ASSUMED | no value slot; set-aside entries are never ingested (replay: quarantined -> skipped) | replay.py: quarantined entity -> skipped, never kernel.ingest | slot set: entity, why, time |  |
| 51 | `HH_ROOM_CAVEAT` | NOTE | Note: this lists changes in what sources reported, not checked changes in the room; suggestions are not listed as changes. | VARIANT | HH_ROOM_CAVEAT_ASSUMED |  | review3 hh21f_v13_change | yes (variant added) |

Templates checked: 51 of 69 (the rest contain none of the words). VARIANT 17 (of which 12 fixed this round), SELF 17, NO_ASSUMED 17.

### B. DI-2 vocabulary words

| Slot | Word | Class | Variant / reason | Test |
|---|---|---|---|---|
| verdict | replaced by a newer report | VARIANT | replaced by a newer assumption | review3 hh21g_5 |
| flag | re-sent a report with an unchanged time | VARIANT | re-sent the hub's assumed state with an unchanged time | review3 hh21g_7 |
| reason | observed after now | SELF | the kernel's reason name for an event time after now; in the assumed freshness template the line already says 'the hub's assumed state (not measured)' | sweep3 vocabulary test |

Vocabulary words checked: 3 (2 fixed this round: verdict and flag; 1 SELF). The new words themselves ('replaced by a newer
assumption', "re-sent the hub's assumed state ...", 're-sent its state ...') name no report.

### C. M1 lines DI-2 shows verbatim (out of DI-2's edit scope: explain.py byte-identical, HH-44)

| Template | Tag | Text | Can a hub assumption reach it? |
|---|---|---|---|
| `OBS_MEDIA` | OBSERVED | {name} media app reports {value} ({age}, {time}). This is the media session, not the power state. | KNOWN only (explain._observation). |
| `OBS_AGREE` | OBSERVED | {name} {prop} reported {value} by {n} sources on {roots} different devices ({age}, {time}). | KNOWN only. |
| `NOTE_ONE_EXPORT` | NOTE | Note: all of these readings arrive through one hub export, so different devices are not different origins. | follows OBS_AGREE only (KNOWN). |
| `OBS_SAME_DEVICE` | OBSERVED | {name} {prop} reported {value} by {n} sources from the same device ({age}, {time}). | KNOWN only. |
| `OBS_REPORTED` | OBSERVED | {name} {prop} reported {value} ({age}, {time}). | KNOWN only. |
| `EST` | ESTIMATED | {name} {prop} assumed {value} by the hub, not measured ({age}, {time}). | SELF ('assumed ... by the hub, not measured'). |
| `STALE` | OBSERVED | {name} {prop} last reported {value} {age} ({time}); that reading is too old to describe now. | REACHABLE (V13): 'last reported' for a stale hub assumption, tagged OBSERVED. Spec section 7 limitation (M1 frozen, HH-44). |
| `DISPUTED` | CONFLICT | {name} {prop}: sources disagree ({n} reports) and no value is chosen. | REACHABLE (HH-21b, HH-21g (2)): '(n reports)' counts a hub assumption among the contenders (CONFLICT, no value). Spec section 7 limitation. |
| `CROSSCHECK` | CONFLICT | {name} {prop}: these readings and suggestions point different ways, and none is chosen. | REACHABLE (HH-21e / HH-21g (3)): 'these readings' when the reading is a hub assumption (CONFLICT). Spec section 7 limitation. |
| `UNK_NO_SOURCE` | UNKNOWN | GUPPI has no source that reports {name} {prop}. | negation, no value. |
| `UNK_NO_DATA` | UNKNOWN | GUPPI has no current reading for {name} {prop} ({absent}). | negation, no value. |
| `UNK_UNREADABLE` | UNKNOWN | The latest report for {name} {prop} could not be read ({reason}). | REACHABLE (HH-21g (1)): 'The latest report' for an unreadable hub assumption (UNKNOWN). Spec section 7 limitation. |
| `INF_MEDIA_ON` | INFERRED | The media app reports {value}; a playing session usually means the screen is showing something, which suggests {name} is probably on, but nothing has confirmed its power state. | KNOWN media point only (infer.py:156). |
| `INF_MEDIA_MAYBE` | INFERRED | The media app reports {value}; that suggests {name} may be on, but nothing has confirmed its power state. | KNOWN media point only (infer.py:159). |
| `NOTE_UNKNOWN_REASON` | NOTE | Note: a report for {name} {prop} carries a reason GUPPI does not recognize, so it is treated as uncertain. | possible, not demonstrated: 'a report for' could be an assumed report (NOTE, no value). Named in spec section 7. |
| `NOTE_TIME_MISSING` | NOTE | Note: a report for {name} {prop} had no usable time ({reason}), so it is never treated as current. | possible, not demonstrated: 'a report for' could be an assumed report (NOTE, no value). Named in spec section 7. |
| `NOTE_DRAW_NOT_USED` | NOTE | Note: the power draw reading for {name} was not used to suggest anything about {prop}: {unused}. | the {unused} slot says 'it is assumed by the hub, not measured' for an ESTIMATED draw: SELF-labelled. |
| `NOTE_RULE_OF_THUMB` | NOTE | Note: "probably" and "may be" here come from a fixed rule of thumb, not from measured odds; the rule is uncalibrated. | 'measured odds': about calibration, no value. |
| `NOTE_DRAW_INVALID` | NOTE | Note: a draw reading for {name} below zero cannot be right and was not used. | only for a KNOWN draw point (infer.py:171 branch). |
| `NOTE_REPEATED` | NOTE | Note: {entity} re-sent a report with an unchanged time; a repeated old reading is still old. | REACHABLE (HH-21g (7)): 're-sent a report' for a re-sent assumed entry (NOTE). Spec section 7 limitation. |
| `NOTE_QUARANTINE` | NOTE | Note: reports from {entity} were set aside: {why}. | No value; set-aside entries are never ingested. Listed in spec section 7 with NOTE_REPEATED. |
| `OWNER` | OWNER_REPORTED | The owner recorded {text} ({age}, {time}). An owner report is shown beside the readings and changes none of them. | owner record, not a hub value. |
| `INF_CARRIED` `{carried}` slot | NOTE | Note: the line above carries forward: {carried}. (template itself has none of the words) | REACHABLE (HH-21g (3)): the slot can say "it comes from the same device as the reading it is about" when a same-device media or draw inference is about a hub assumption. Spec section 7 limitation (M1 frozen, HH-44). |

M1 keyword templates checked: 22; one additional slot-filled rendered phrase checked (`INF_CARRIED` `{carried}`). Shown reachable by an assumption: 5 templates (STALE, UNK_UNREADABLE, CROSSCHECK, DISPUTED, NOTE_REPEATED) plus the `INF_CARRIED` phrase, all listed as an M1 limitation in spec section 7; not fixed (DI-2 may not edit M1).

### D. Spec section 4 lines (origin/agent/di2-spec, lines 111-313)

Classes here: RULE (states an assumed-basis rule or variant), VARIANT (names a measured form and its assumed form), NO_ASSUMED
(states why no assumption reaches the line), DATA (names kernel fields, codes or structure; no user-facing wording of a value).

| Line | Text | Class | Note |
|---|---|---|---|
| 147 | `p.excluded`, the source id, the observed value and the observed time, as recorded by the kernel. **This is the one change to M1 | DATA | names the kernel's recorded fields (observed value/time); no output wording |
| 151 | observation id). (The newest id alone would misread an out-of-order arrival: an older report arriving late is `SUPERSEDED` while the | DATA | explains the kernel SUPERSEDED placement; no output wording |
| 152 | source's newer report still supports the answer.) | DATA | explains the kernel SUPERSEDED placement; no output wording |
| 163 | \| no observation of this source in `p` \| `NO_REPORT` \| | DATA | verdict code NO_REPORT: no observation of any basis |
| 166 | A `SET_ASIDE` source keeps its kernel placement as `kernel_verdict`. When that is `CURRENT`, an earlier report received before the | VARIANT | HH_FRESH_HELD; the assumed form HH_FRESH_HELD_ASSUMED is named in the same sentence |
| 170 | Awareness flags from the latest accepted step (`GAP`, `DROPPED`, `REPORT_REPEATED_UNCHANGED`) are attached to the source's entity. | DATA | flag code names; wording variants in 4.4 ("re-sent ..." bullet) |
| 171 | `CURRENT` with `REPORT_REPEATED_UNCHANGED` is still `CURRENT` only if the kernel says so; the flag is shown beside it. | DATA | flag code names; wording variants in 4.4 ("re-sent ..." bullet) |
| 173 | 4. **Per entity, then per device.** An entity with a measured and an `#assumed` route is one entity: its verdict is `CURRENT` if any | DATA | entity/device verdict codes ('reported' = has an observation of any basis) |
| 174 | of its sources is, otherwise the verdict of a source that reported (`NO_REPORT` only if none did). Per device, over its routed | DATA | entity/device verdict codes ('reported' = has an observation of any basis) |
| 176 | reported or was set aside; `NO_REPORTS` when none ever reported. The device line names every non-current source and | DATA | entity/device verdict codes ('reported' = has an observation of any basis) |
| 177 | the newest observed time among its sources (displayed, never compared to a threshold). It names that time as a "newest | RULE | device line: 'newest report' only when every source at the newest time is measured (HH-21d) |
| 178 | report" (template `HH_FRESH_DEVICE`, tagged `FRESHNESS`) only when every source at that newest time is a measured report. | RULE | device line: 'newest report' only when every source at the newest time is measured (HH-21d) |
| 179 | When the newest item is a hub assumption (any source at that time is not `MEASURED`, including an `#assumed` route), the | RULE | device line: 'newest report' only when every source at the newest time is measured (HH-21d) |
| 181 | is never called a report. | RULE | device line: 'newest report' only when every source at the newest time is measured (HH-21d) |
| 185 | Scans every resource in the layout at `now`. Each `Conflict(kind, subject, observed, inferred)`, no `winner` field anywhere: | DATA | conflict structure and table headers (field names) |
| 187 | \| Kind \| Source of truth \| Observed sides \| Inferred sides \| | DATA | conflict structure and table headers (field names) |
| 190 | \| `READING_VS_SUGGESTION` \| M1 `R-CROSSCHECK` with `INFERENCE_DISAGREES_WITH_*` \| the subject's own point (status and value) \| each disagree | NO_ASSUMED | SUGGESTIONS_DISAGREE sides are basis points of KNOWN inferences (sweep3 suggestion test) |
| 191 | \| `SUGGESTIONS_DISAGREE` \| M1 `R-CROSSCHECK` with `INFERENCES_DISAGREE` (e.g. Cast `playing` while the plug draws 0 W) \| the basis points of | NO_ASSUMED | SUGGESTIONS_DISAGREE sides are basis points of KNOWN inferences (sweep3 suggestion test) |
| 196 | text names the observed sides first, then the inferred sides, each tagged `INFERRED` and worded "suggests". | DATA | ordering of sides |
| 198 | **Side basis (added after Bedrock review, A-BL1).** Every non-inferred side (`ObservedSide`) carries `basis`, closed values | RULE | side basis and rendering by basis (A-BL1, R2-A1, re-check 3 DISPUTED) |
| 199 | `MEASURED` and `ASSUMED`. For a report side it is the basis the kernel recorded for that observation (`measured` / `estimated`, | RULE | side basis and rendering by basis (A-BL1, R2-A1, re-check 3 DISPUTED) |
| 203 | gives `ASSUMED` and `KNOWN` gives `MEASURED`. | RULE | side basis and rendering by basis (A-BL1, R2-A1, re-check 3 DISPUTED) |
| 204 | - `STALE`: the observation(s) behind `last_observed`, i.e. every excluded observation with that value and that observed time. The side | RULE | side basis and rendering by basis (A-BL1, R2-A1, re-check 3 DISPUTED) |
| 205 | is `MEASURED` only when there is at least one and every one of them is a measured report; otherwise `ASSUMED`. So a stale hub | RULE | side basis and rendering by basis (A-BL1, R2-A1, re-check 3 DISPUTED) |
| 206 | assumption is `ASSUMED`, and a measured report and an assumption tied at the same time fail closed to `ASSUMED` (as in 4.2). | RULE | side basis and rendering by basis (A-BL1, R2-A1, re-check 3 DISPUTED) |
| 207 | - `DISPUTED` (added after Bedrock re-check 3, wording sweep): `MEASURED` only when there is at least one contender (supporting or | RULE | side basis and rendering by basis (A-BL1, R2-A1, re-check 3 DISPUTED) |
| 208 | conflicting observation) and every contender is a measured report; otherwise `ASSUMED`. The side has no value; it is rendered | RULE | side basis and rendering by basis (A-BL1, R2-A1, re-check 3 DISPUTED) |
| 209 | `HH_SIDE_POINT_DISPUTED` ("Observed: the sources ... disagree", `OBSERVED`) only when `MEASURED`, and otherwise | RULE | side basis and rendering by basis (A-BL1, R2-A1, re-check 3 DISPUTED) |
| 210 | `HH_SIDE_POINT_DISPUTED_ASSUMED` (`ESTIMATED`, "the sources ..., including the hub's assumption (not measured), disagree"). | RULE | side basis and rendering by basis (A-BL1, R2-A1, re-check 3 DISPUTED) |
| 213 | A `MEASURED` side is tagged `OBSERVED` ("Observed: | RULE | side basis and rendering by basis (A-BL1, R2-A1, re-check 3 DISPUTED) |
| 214 | ... reported ..."). An `ASSUMED` side is tagged `ESTIMATED` and worded "the hub assumes ...; not measured"; it is never tagged | RULE | side basis and rendering by basis (A-BL1, R2-A1, re-check 3 DISPUTED) |
| 215 | `OBSERVED`. A side whose value the kernel could not type is shown as unreadable (tagged `UNKNOWN`), never as a value. A command | RULE | side basis and rendering by basis (A-BL1, R2-A1, re-check 3 DISPUTED) |
| 217 | with both a measured and an `#assumed` route name which route each line is about, so no two freshness lines are identical. | RULE | side basis and rendering by basis (A-BL1, R2-A1, re-check 3 DISPUTED) |
| 218 | The device freshness line follows section 4.2: it never calls a hub assumption a "newest report". | RULE | side basis and rendering by basis (A-BL1, R2-A1, re-check 3 DISPUTED) |
| 220 | **Conflict heads (added after Bedrock re-check 3, wording sweep).** `CONF_SOURCES` ("sources report different values") is | RULE | conflict heads and their assumed forms (re-check 3) |
| 222 | assumption (not measured), differ"). `CONF_READING` ("a reading and a suggestion") is used only when the point side does not carry | RULE | conflict heads and their assumed forms (re-check 3) |
| 223 | an assumption; otherwise `CONF_READING_ASSUMED` ("the hub's assumption (not measured) and a suggestion"). `CONF_SUGGESTIONS` | RULE | conflict heads and their assumed forms (re-check 3) |
| 224 | ("suggestions from different readings") has no assumed form because M1 inferences read only `KNOWN` points, whose basis is | RULE | conflict heads and their assumed forms (re-check 3) |
| 225 | `MEASURED` (section 4.4 note). "Carries an assumption" is defined in section 4.4. | RULE | conflict heads and their assumed forms (re-check 3) |
| 242 | → `SHORT_CONFLICT` ("unclear; GUPPI does not pick one"); `OBS_*` headline with no headline notes → `SHORT_REPORTED`; `OBS_*` with | RULE | short answers: SHORT_STALE / SHORT_CONFLICT assumed forms (R3-A1) |
| 243 | notes → `SHORT_REPORTED_UNCERTAIN`; `STALE` → `SHORT_STALE` ("not known now; last reported ...") when the stale value's | RULE | short answers: SHORT_STALE / SHORT_CONFLICT assumed forms (R3-A1) |
| 244 | basis (section 4.3 "Side basis", from the observation behind `last_observed`) is `MEASURED`, else `SHORT_STALE_ASSUMED` | RULE | short answers: SHORT_STALE / SHORT_CONFLICT assumed forms (R3-A1) |
| 245 | ("Not known now. The hub last assumed X for ... power; it was not measured, and it is too old to describe now."; added after | RULE | short answers: SHORT_STALE / SHORT_CONFLICT assumed forms (R3-A1) |
| 249 | has about ... power, including the hub's assumption (not measured), points different ways") when any side of a DI-2 conflict about | RULE | short answers: SHORT_STALE / SHORT_CONFLICT assumed forms (R3-A1) |
| 250 | the resource's power carries an assumption (a report side with basis `ASSUMED`, or a projection side with basis `ASSUMED` that has a | RULE | short answers: SHORT_STALE / SHORT_CONFLICT assumed forms (R3-A1) |
| 253 | least one supporting claim is measured (kernel `project.py` rule 6), so `SHORT_REPORTED` / `SHORT_REPORTED_UNCERTAIN` never | NO_ASSUMED | SHORT_REPORTED*, SHORT_PROBABLY/MAYBE never rest on an assumption (code refs in the line; sweep3 tests) |
| 256 | readings suggest") never rest on an assumption. | NO_ASSUMED | SHORT_REPORTED*, SHORT_PROBABLY/MAYBE never rest on an assumption (code refs in the line; sweep3 tests) |
| 257 | - Never "is on" / "is off" in any short answer: the strongest form is "was reported on", because every reading arrives through one | NO_ASSUMED | 'was reported on' is SHORT_REPORTED, KNOWN only |
| 266 | `VALUE_CHANGED` ("reported X, then Y"), `RECOVERED`, `BECAME_STALE`, `BECAME_DISPUTED`, `BECAME_UNKNOWN`, `BECAME_INVALID`. | VARIANT | the change kinds; the basis rules follow in the next bullet |
| 270 | - after `ESTIMATED` (`VALUE_CHANGED` or `RECOVERED`) → `CHG_ASSUMED` ("the hub now assumes Y; not measured"), as before; | RULE | basis of a change (R3-A1; Bedrock's '4.5') |
| 271 | - `VALUE_CHANGED` with no before value → `CHG_FIRST` ("first reading Y"): the after point is `KNOWN`, so measured; | RULE | basis of a change (R3-A1; Bedrock's '4.5') |
| 272 | - `VALUE_CHANGED` whose before value is `ASSUMED` → `CHG_VALUE_ASSUMED` (`ESTIMATED`; "the hub assumed X (not measured), then Y was | RULE | basis of a change (R3-A1; Bedrock's '4.5') |
| 273 | reported"); `CHG_VALUE` ("reported X, then Y", `OBSERVED`) only when both values are `MEASURED`; | RULE | basis of a change (R3-A1; Bedrock's '4.5') |
| 274 | - `RECOVERED` with a `KNOWN` after → `CHG_RECOVERED` ("a current reading returned"): measured, as above; | RULE | basis of a change (R3-A1; Bedrock's '4.5') |
| 276 | describe now; it was not measured"); `CHG_STALE` ("the last reading became too old") only when `MEASURED`; | RULE | basis of a change (R3-A1; Bedrock's '4.5') |
| 279 | - `BECAME_INVALID`: the basis of the excluded `INVALID` / `LATEST_INVALID` observations behind the status (`MEASURED` only when | RULE | basis of a change (R3-A1; Bedrock's '4.5') |
| 280 | there is at least one and all are measured) → `CHG_INVALID_ASSUMED` (`ESTIMATED`; "the hub's latest assumed value could not | RULE | basis of a change (R3-A1; Bedrock's '4.5') |
| 281 | be read; it was not measured") when `ASSUMED`, else `CHG_INVALID`; | RULE | basis of a change (R3-A1; Bedrock's '4.5') |
| 284 | assumptions (not measured):") instead of `ROOM_HEAD` ("Reported changes ..."), and the caveat is `ROOM_CAVEAT_ASSUMED` ("changes | RULE | room heading and caveat assumed forms |
| 286 | reported and what the hub assumed", still said "reported") instead of `ROOM_CAVEAT`. | RULE | room heading and caveat assumed forms |
| 288 | "replaced by a newer assumption", never "a newer report"; `HH_FRESH_HELD` for an `#assumed` source is `HH_FRESH_HELD_ASSUMED` | RULE | verdict, held and flag words |
| 289 | ("an earlier hub assumption ... still counts"); the "re-sent ... with an unchanged time" flag says "a report" only when that | RULE | verdict, held and flag words |
| 290 | step's entry was ingested through a measured route, "the hub's assumed state" when through an `#assumed` route, and "its state" | RULE | verdict, held and flag words |
| 293 | section 10 lists each with its code reference or test): `SHORT_REPORTED*` and `CHG_FIRST` / `CHG_RECOVERED` (a `KNOWN` point | NO_ASSUMED | list of lines shown never to receive an assumption (this table, section A) |
| 298 | - Flags for entities routed to the room's resources (`GAP`, `DROPPED`, `REPORT_REPEATED_UNCHANGED`) and set-aside entities are listed | DATA | flag code names |
| 300 | - No change: `ROOM_NONE` ("No reported change ..."), always followed by `ROOM_CAVEAT`. `ROOM_CAVEAT` follows every room answer: | VARIANT | ROOM_NONE / ROOM_CAVEAT; the assumed caveat is named in the same bullet |
| 301 | "this lists changes in what sources reported, not checked changes in the room; suggestions are not listed as changes" (or | VARIANT | ROOM_NONE / ROOM_CAVEAT; the assumed caveat is named in the same bullet |
| 309 | **Clock-ahead reports (added after Bedrock review, A-S5).** For a report whose own time is ahead of its receipt (HH-16), the kernel | DATA | clock-ahead prose; the template HH_FRESH_SOURCE_CLOCK has no report wording |
| 311 | exclusion reason (for example "latest invalid") and says the report's clock looks wrong so its time was treated as the receipt time, | DATA | clock-ahead prose; the template HH_FRESH_SOURCE_CLOCK has no report wording |

Spec lines checked: 69; DATA 15, NO_ASSUMED 6, RULE 44, VARIANT 4.

## 11. Fixes after Bedrock's re-check 4 of `95c174e` / `efd4101` (R4-B1, R4-B2, R4-A1; 2026-11-19 America/Chicago)

Re-check: `/workspace/pbca/guppi-di2-impl/RND/recheck4.md` (sha256 `6b1f363952ce41232436a17e028754d81fc5cacfeb18d4416f93db5ad5f35757`,
verified), advisory only. Findings: **R4-B1** (#38): for a stale hub assumption (V13, HH-21g (3)) `is_on` still showed M1's
`STALE` line, tagged `OBSERVED`, "last reported ... that reading is too old"; **R4-B2** (#38): a fresh assumption agreeing with a
measured value made M1 `OBS_SAME_DEVICE` (V21) / `OBS_AGREE` (V20) count the assumption as a second reporting source and show
the assumption's time; run-11 survivor O205 showed that branch untested; **R4-A1** (#36): principle 1 ("wherever it appears")
contradicted section 7, which admitted M1 `STALE`; section 7 and the sweep missed `OBS_SAME_DEVICE` / `OBS_AGREE`.

**Decision D-DI2-5** (Nov 19, 2026): M1 lines for non-measured basis replaced on DI-2 side; explain.py unchanged; HH-44 holds.
Decided by Bedrock under Ben's delegation for small technical calls; adopted by GUPPI Lead. The fix did not need any `explain.py`
edit, so the owner's M1 unfreeze decision was not needed. `explain.py` sha256 `a28412d5ef49037a506cec6456dc6e59355c8df51fef28ee5c108f6965850ba3`
before and after this round; `git diff 4b39b35 HEAD -- src/guppi/awareness/explain.py` is empty; HH-44 passes.

**Order (no rebase, no force-push).** On `agent/di2-spec`: `02c2140` (principle 1 extended to M1 value lines in `is_on`; 4.4
"the one exception to verbatim"; 4.4 KNOWN note; section 7 rewritten (STALE/OBS_* no longer listed; the five named
limitations; `INF_CARRIED` scene correction); plan HH-21h pre-registered; D-DI2-5). On `agent/di2-household`: merge `15a2ac7`;
**red first** `cd1a7a9` (`test_di2_review4.py`; the frozen `TEMPLATES.json` + sha pin, the oracle `di2_answers.py` and the
sweep classification gain the four replacement templates **in the red commit, before the fix**); **fix** `fa75373` (`src/` only);
tools `cf7aace` (mutation SUITE gains `test_di2_review4.py`); mutation run 12; post-code test `2c2811b` (run-12 survivor O495);
mutation run 13; this docs commit.

| Finding | Fix | Tests |
|---|---|---|
| **R4-B1** | `answers._m1_value_line`: M1 `STALE` whose stale value's basis (spec 4.3, the same rule as `SHORT_STALE`) is not MEASURED becomes `HH_M1_STALE_ASSUMED` (`ESTIMATED`; "the hub last assumed X {age} ({time}); it was not measured, and it is too old to describe now") | `test_di2_review4.py` `hh21h_v13_*` (every line of the answer, M1's included, and `Answer.explanation`), `hh21h_hh21g_3_scene_*`, measured control (answer equals M1's output) |
| **R4-B2** | M1 `OBS_REPORTED` / `OBS_AGREE` / `OBS_SAME_DEVICE` whose supporting observations include a non-measured one become `HH_M1_OBS_MEASURED` (`OBSERVED`; measured sources counted; newest measured time) directly followed by `HH_M1_OBS_ASSUMED` (`ESTIMATED`; the assumption's own time; "not counted as a source"); `OBS_MEDIA` the same (`HH_M1_OBS_MEDIA_MEASURED`), found reachable by our own probe; helper `household.supporting_details` | `hh21h_v21_*` (exact lines; short stays `SHORT_REPORTED`; kills the old O205 mutation, now labelled O207), `hh21h_v20_*`, `hh21h_media_*`, two controls, `hh21h_property_*` (every OBSERVED value line about the subject counts and times measured sources only; assumption-only scenes have no OBSERVED line at all), `hh21h_supporting_details_*` |
| **R4-A1** | spec `02c2140` (above) | plan HH-21h; sweep section C |
| `INF_CARRIED` scene | spec section 7 and sweep: the phrase "it comes from the same device as the reading it is about" was shown on a fresh variant of the HH-21g (3) scene (assumed TV A power and a playing session, both at t+8 s); in the exact HH-21g (3) scene the slot says "meaning uncorroborated" | docs |
| erratum | Bedrock's recheck4 cell "(+26/-?)" for `a62ec30`: `git show --numstat a62ec30` gives `tests/device_intelligence/di2_answers.py` **+16 -10 (26 changed lines)**. No "(+26/-?)" cell exists in our docs. | n/a |

**Red evidence.** Local, at `cd1a7a9` before any `src/` edit (`red/red-cd1a7a9.txt`, DI-2 test files): **11 failed, 169 passed**:
six HH-21h behaviour tests (assertion on kind/template/text), one AttributeError (`household.supporting_details` not yet written),
two re-check-3 tests failing through the tightened oracle (`HH_SHORT_STALE_ASSUMED` now requires `HH_M1_STALE_ASSUMED`), the
frozen-table equality and the sweep classification; three controls pass by design. CI `test` on `cd1a7a9`: **failure** as
expected, 11 failed, 3850 passed (https://github.com/bnjmnsmith6/guppi/actions/runs/44494861809, 3:16:14 to 3:25:17 AM CT).
Fix `fa75373`: DI-2 test files 180 passed.

**Not changed, disclosed.** `NOTE_ONE_EXPORT` (M1, NOTE, no value) stays after a replaced `OBS_AGREE`. `OBS_REPORTED` with an
assumption among its supporting observations was not demonstrated (one supporting claim must be the measured one; two needs
independent roots plus an uncertainty); it is replaced under the same rule anyway. M1 `INF_MEDIA_*` ("The media app reports X")
can rest on a KNOWN media point that includes an agreeing assumption; the measured session did report X and the line has no
time or count (INFERRED); left as wording. The five Bedrock-ruled named limitations (`UNK_UNREADABLE`, `CROSSCHECK`,
`DISPUTED`, `NOTE_REPEATED`, `INF_CARRIED`) stay verbatim (spec section 7). `test_di2_review4.py` imports scene builders from
`test_di2_review3.py`. The `_newest` test (`2c2811b`) is post-code, written after run 12 to kill survivor O495; it is not a
pre-registered case.

**Verification.**
- Full offline suite under `unshare -rn` (loopback up), Python 3.13.5 (`/tmp/guppi-tools-venv`): **3861 passed** at `cf7aace`
  (code = fix `fa75373`; 3:17:40 to 3:25:13 AM CT). At the final code/test head `2c2811b`: **3862 passed** in 443.92s (03:59:08 to 04:06:33 AM CT).
- pyflakes clean on src, tests, tools; `agentops validate` ok; `agentops ci-check --base af93d98 --head HEAD` ok, kernel diff:
  none; `ci-check --base 02c2140` (spec head) ok, kernel diff: none. `git diff af93d98 HEAD -- src/guppi/kernel` empty.
  `explain.py` sha256 `a28412d5ef49037a506cec6456dc6e59355c8df51fef28ee5c108f6965850ba3`, identical to `4b39b35`.
- CI `test` (times America/Chicago, Nov 19): spec `02c2140` **success** https://github.com/bnjmnsmith6/guppi/actions/runs/44494823209
  (3:15:59 to 3:23:31 AM); merge `15a2ac7` **success** https://github.com/bnjmnsmith6/guppi/actions/runs/44494841914 (3:16:06 to
  3:26:53 AM); red `cd1a7a9` **failure as expected** https://github.com/bnjmnsmith6/guppi/actions/runs/44494861809 (3:16:14 to
  3:25:17 AM; 11 failed, 3850 passed); fix `fa75373` **success** https://github.com/bnjmnsmith6/guppi/actions/runs/44495036972
  (3:17:23 to 3:27:48 AM); tools `cf7aace` **success** https://github.com/bnjmnsmith6/guppi/actions/runs/44495070070 (3:17:36 to
  3:25:08 AM); post-code `2c2811b`: **CI blocked: billing (owner-side)**, https://github.com/bnjmnsmith6/guppi/actions/runs/44498951487
  (job not started, 3:42:56 to 3:42:59 AM; annotation: "recent account payments have failed or your spending limit needs to be
  increased"). Not rerun. From about 3:45 AM CT, per GUPPI Lead's CI rule, the remaining commits were made locally and pushed once
  at the end of the round; evidence for them is the full offline suite and `ci-check` above.

**Mutation, full DI-2 set, honest harness (`c359d53` logic; SUITE gains `test_di2_review4.py` in `cf7aace`).** Under
`unshare -rn`, `--jobs 3`, each worker with its own `--basetemp` and `TMPDIR` inside its copy, the parent `TMPDIR` inside
`/workspace/guppi-lead/work/di2-fix4/tmp`; KILLED only on pytest exit 1 with a real FAILED test.
- **Run 13 at `2c2811b` (official; 3:43 to 3:57:32 AM CT): unique-by-label 592/607 killed (97.53%); by-source 591/606
  (97.52%); raw 592/607 (97.53%); 0 GLOBAL, 0 TIMEOUT; 15 survivors, 0 listed equivalent.**
- Run 12 at `cf7aace` (3:27:22 to 3:41:02 AM CT): unique-by-label 591/607 (97.36%); by-source 590/606; raw 591/607; 16 survivors,
  0 GLOBAL. The run-11 O205 mutation (`"OBS_SAME_DEVICE"` in `_OBS`, now labelled O207) is **KILLED** by `hh21h_v21`. One new
  survivor in the fix code, O495 (`_newest` `max` -> `min`: every scene had one measured and one assumed supporting observation),
  killed in run 13 by the post-code `_newest` test.
- The 15 run-13 survivors are the run-11 sites minus O205, relabelled because the line numbers moved: O050, O051, O052
  (`household.py:178` grouping labels), O184 (`household.py:338` `any`->`all`), O213, O214 (unused weak-draw tags in `_INF`),
  O241 (`answers.py:160` device-name helper conjunction), O322 (`answers.py:230` `did < other` pair order), O349 (`answers.py:260` `min` source id for the no-report line), O455 (`head == "STALE" and p.last_observed`,
  equivalent under the kernel invariant that `last_observed` is STALE-only), O463 (`head == "EST" and ...`, equivalent: EST is
  emitted only for ESTIMATED), O500, O502 (`answers.py:419` tuple indexes in the props set), O531 (`answers.py:457` `k > 0`),
  O557 (`answers.py:476` quarantine-code split index). None is in the new replacement code; no test was added only to raise the score.
- Hand-apply at `2c2811b`: a seeded sample of run-13 kills (seed 20261119: O483, O521, O205, O001, O247) plus O207 (the R4
  target): **6/6 KILLED**, each pytest exit 1 with a real FAILED test, 0 GLOBAL (`hand-apply-2c2811b.txt`).

**Read rule.** Under `/workspace/pbca` this round read only `guppi-di2-impl/INPUT/`, `guppi-di2-spec/INPUT/` and the single
Bedrock file `guppi-di2-impl/RND/recheck4.md`. No scratch*, hidden, WITHHELD* or withheld* path, and no other RND file, was
opened; no Bedrock probe code was copied (our probes `probe_r4.py` / `probe_r4b.py` were written from the recheck4.md text).
The repo test `test_di2_withheld.py` ran as part of the normal suite, as in earlier rounds; its cases were not opened.

No kernel change; no authority, capability or command surface added; synthetic fixtures only. Set B stays retired to
regression only. Nothing here authorizes a merge or real-world use.

### Wording-sweep tables (re-check 4 edition; section 10 tables kept above as history)

## 03 - Wording sweep (Bedrock re-check 3, item 4; updated after re-check 4, D-DI2-5)

Scope: every DI-2 template and vocabulary word, every M1 line DI-2 shows verbatim, and every spec section 4.x line whose text
contains report / reported / reading / observed / measured (case-insensitive). Classes: **VARIANT** (has an assumed-basis
variant, chosen by the section 4.3 basis, failing closed to ASSUMED), **SELF** (is itself an assumed form), **NO_ASSUMED**
(shown never to receive an assumed value: code reference and test). The DI-2 classification is pinned by
`tests/device_intelligence/test_di2_sweep3.py` (a new keyword template without a class fails the test).

## A. DI-2 templates (answers.TEMPLATES)

| # | Template | Tag | Text | Class | Variant / reason | Code reference | Test | New this round |
|---|---|---|---|---|---|---|---|---|
| 1 | `HH_SHORT_REPORTED` | ANSWER | {name} power was reported {value}; the readings are below. | NO_ASSUMED | M1 OBS_* head only for a KNOWN point; KNOWN needs a measured supporting claim (kernel rule 6) | explain.py _observation: OBS_* only under Status.KNOWN; kernel project.py:270 KNOWN unless every supporting claim is estimated | sweep3 fresh_assumption; review3 hh21g_9 property |  |
| 2 | `HH_SHORT_REPORTED_UNCERTAIN` | ANSWER | {name} power was reported {value}, with an uncertainty noted below. | NO_ASSUMED | as HH_SHORT_REPORTED | as HH_SHORT_REPORTED | as HH_SHORT_REPORTED |  |
| 3 | `HH_SHORT_CONFLICT` | ANSWER | Unclear. Readings about {name} power point different ways, and GUPPI does not pick one. | VARIANT | HH_SHORT_CONFLICT_ASSUMED |  | review3 hh21g_2, hh21g_3; review1 hh21b; review2 hh21e |  |
| 4 | `HH_SHORT_CONFLICT_ASSUMED` | ANSWER | Unclear. What GUPPI has about {name} power, including the hub's assumption (not measured), points different ways, and GUPPI does not pick one. | SELF | names the hub's assumption, not measured |  | review3 hh21g_9 property |  |
| 5 | `HH_SHORT_STALE` | ANSWER | Not known now. The last power report for {name} said {value}, but it is too old to describe now. | VARIANT | HH_SHORT_STALE_ASSUMED |  | review3 hh21f_v13_short, hh21f_control |  |
| 6 | `HH_SHORT_STALE_ASSUMED` | ANSWER | Not known now. The hub last assumed {value} for {name} power; it was not measured, and it is too old to describe now. | SELF | the hub last assumed; not measured |  | review3 hh21g_9 property |  |
| 7 | `HH_SHORT_ASSUMED` | ANSWER | Not measured. The hub assumes {value} for {name} power; nothing measured it. | SELF | Not measured. The hub assumes |  | review3 hh21g_9 property |  |
| 8 | `HH_SHORT_PROBABLY` | ANSWER | Not known. Nothing current reports {name} power; other readings suggest it is probably {value}, but nothing has confirmed it. | NO_ASSUMED | INF_* head only when power is not KNOWN/ESTIMATED/STALE/DISPUTED; inferences read KNOWN points only | explain.py _HEADLINE_RANK (STALE 2, EST 3 < INF 4); infer.py:156-171 KNOWN only | sweep3 suggestion test; review3 hh21g_9 |  |
| 9 | `HH_SHORT_MAYBE` | ANSWER | Not known. Nothing current reports {name} power; other readings suggest it may be {value}, but nothing has confirmed it. | NO_ASSUMED | as HH_SHORT_PROBABLY | as HH_SHORT_PROBABLY | as HH_SHORT_PROBABLY |  |
| 10 | `HH_SHORT_UNKNOWN` | ANSWER | Not known. GUPPI has no current reading of {name} power and nothing that suggests a value. | NO_ASSUMED | negation with no value slot ('no current reading') | template slots: name only | review3 hh21g_9 (renders for the unreadable assumption; negation only) |  |
| 11 | `HH_SHORT_NO_POWER` | ANSWER | Not known. GUPPI has no power property for {name}; a media session is not a power reading. | NO_ASSUMED | negation with no value slot ('not a power reading') | template slots: name only | slot set: name only |  |
| 12 | `HH_CONF_SOURCES` | CONFLICT | Conflict about {name} {prop}: sources report different values, and GUPPI does not pick one. | VARIANT | HH_CONF_SOURCES_ASSUMED |  | review3 hh21g_2 |  |
| 13 | `HH_CONF_SOURCES_ASSUMED` | CONFLICT | Conflict about {name} {prop}: the values GUPPI has, including the hub's assumption (not measured), differ, and GUPPI does not pick one. | SELF | names the hub's assumption, not measured |  | review3 hh21g_9 property |  |
| 14 | `HH_CONF_READING` | CONFLICT | Conflict about {name} {prop}: a reading and a suggestion point different ways, and GUPPI does not pick one. | VARIANT | HH_CONF_READING_ASSUMED |  | review3 hh21g_3 |  |
| 15 | `HH_CONF_READING_ASSUMED` | CONFLICT | Conflict about {name} {prop}: the hub's assumption (not measured) and a suggestion point different ways, and GUPPI does not pick one. | SELF | the hub's assumption (not measured) |  | review3 hh21g_9 property |  |
| 16 | `HH_CONF_SUGGESTIONS` | CONFLICT | Conflict about {name} {prop}: suggestions from different readings point different ways, and GUPPI does not pick one. | NO_ASSUMED | its sides are the basis points of inferences, which are KNOWN only, so MEASURED | infer.py:156-171 (KNOWN media/draw); household._side_of_point KNOWN -> MEASURED | sweep3 suggestion test; postcode3 suggestions head |  |
| 17 | `HH_CONF_IDENTITY` | CONFLICT | Conflict: devices {device} and {other} share a strong identifier, so reports from both are set aside. | NO_ASSUMED | no value slot; set-aside entries are never ingested (replay: quarantined -> skipped) | replay.py: quarantined entity -> skipped, never kernel.ingest | slot set: device, other |  |
| 18 | `HH_SIDE_REPORT` | OBSERVED | Observed: {entity} reported {value} for {name} {prop} ({age}, {time}). | VARIANT | HH_SIDE_ASSUMED |  | review1 hh21b |  |
| 19 | `HH_SIDE_POINT` | OBSERVED | Observed: {name} {prop} reported {value} ({age}, {time}). | VARIANT | HH_SIDE_POINT_ASSUMED |  | review2 hh21e |  |
| 20 | `HH_SIDE_POINT_DISPUTED` | OBSERVED | Observed: the sources for {name} {prop} disagree. | VARIANT | HH_SIDE_POINT_DISPUTED_ASSUMED |  | review3 hh21g_4; postcode3 no-listed-side dispute |  |
| 21 | `HH_SIDE_POINT_DISPUTED_ASSUMED` | ESTIMATED | The sources for {name} {prop}, including the hub's assumption (not measured), disagree. | SELF | including the hub's assumption (not measured) |  | review3 hh21g_9 property |  |
| 22 | `HH_SIDE_POINT_NONE` | UNKNOWN | No current reading of {name} {prop}. | NO_ASSUMED | value None: negation with no value slot ('No current reading') | answers._side_lines: s.value is None branch | slot set: name, prop |  |
| 23 | `HH_SIDE_ASSUMED` | ESTIMATED | Assumed, not measured: the hub assumes {value} for {name} {prop} through {entity} ({age}, {time}). | SELF | Assumed, not measured |  | review3 hh21g_9 property |  |
| 24 | `HH_SIDE_POINT_ASSUMED` | ESTIMATED | Assumed, not measured: the hub assumes {value} for {name} {prop} ({age}, {time}). | SELF | Assumed, not measured |  | review3 hh21g_9 property |  |
| 25 | `HH_SIDE_INFERRED` | INFERRED | Inferred, not observed: {basis} suggests {name} {prop} {strength} {value}; not confirmed. | NO_ASSUMED | an inference ('not observed'); its basis is a KNOWN point | infer.py:156-171 | sweep3 suggestion test |  |
| 26 | `HH_FRESH_DEVICE` | FRESHNESS | {device}: {current} of {total} reporting entities current; newest report {age} ({time}). | VARIANT | HH_FRESH_DEVICE_ASSUMED |  | HH-21d tests (review1) |  |
| 27 | `HH_FRESH_DEVICE_ASSUMED` | ESTIMATED | {device}: {current} of {total} reporting entities current; newest item is the hub's assumption {age} ({time}). | SELF | the hub's assumption |  | review3 hh21g_9 property |  |
| 28 | `HH_FRESH_DEVICE_NONE` | FRESHNESS | {device}: no reports yet. | NO_ASSUMED | NO_REPORTS only when no route of the device, #assumed included, has any observation | household._kernel_placement: NO_REPORT iff no observation; _device_verdict NO_REPORTS iff all NO_REPORT | slot set: device; review3 hh21g_9 |  |
| 29 | `HH_FRESH_SOURCE` | FRESHNESS | {entity}: {verdict} (last report {age}, {time}). | VARIANT | HH_FRESH_SOURCE_ASSUMED |  | review1 hh21b; review3 hh21g_5 |  |
| 30 | `HH_FRESH_SOURCE_EXCLUDED` | FRESHNESS | {entity}: not used: {reason} (last report {age}, {time}). | VARIANT | HH_FRESH_SOURCE_EXCLUDED_ASSUMED |  | review1 O268 (monkeypatch, disclosed) |  |
| 31 | `HH_FRESH_SOURCE_ASSUMED` | FRESHNESS | {entity}, the hub's assumed state (not measured): {verdict} (last assumption {age}, {time}). | SELF | the hub's assumed state (not measured); verdict words from the assumed map |  | review3 hh21g_9 property |  |
| 32 | `HH_FRESH_SOURCE_EXCLUDED_ASSUMED` | FRESHNESS | {entity}, the hub's assumed state (not measured): not used: {reason} (last assumption {age}, {time}). | SELF | the hub's assumed state (not measured) |  | review3 hh21g_9 property |  |
| 33 | `HH_FRESH_SOURCE_NONE` | FRESHNESS | {entity}: no report yet. | NO_ASSUMED | only when the entity has no observation on any route, #assumed included | answers.freshness_lines: only when f.entities[entity] == NO_REPORT (every route, #assumed included) | slot set: entity; review3 hh21g_9 |  |
| 34 | `HH_FRESH_HELD` | NOTE | Note: an earlier report from {entity}, received before it was set aside, still counts in the kernel's answer. | VARIANT | HH_FRESH_HELD_ASSUMED |  | review3 hh21g_6; postcode3 one held line per entity and basis |  |
| 35 | `HH_FRESH_HELD_ASSUMED` | NOTE | Note: an earlier hub assumption for {entity} (not measured), received before it was set aside, still counts in the kernel's answer. | SELF | an earlier hub assumption (not measured) |  | review3 hh21g_9 property |  |
| 36 | `HH_REG_HINT_INFERRED` | INFERRED | Inferred, not observed: the shared identifier suggests that integration is probably the same device as {device}; not confirmed, and not grouped. | NO_ASSUMED | a registry inference ('not observed'); no value slot | template slots: device only | slot set: device |  |
| 37 | `HH_ROOM_HEAD` | ANSWER | Reported changes in {room} after {since} up to {now}: | VARIANT | HH_ROOM_HEAD_ASSUMED |  | review3 hh21f_v13_change, hh21f_v16 |  |
| 38 | `HH_ROOM_HEAD_ASSUMED` | ANSWER | Changes in {room} after {since} up to {now}, including the hub's assumptions (not measured): | SELF | including the hub's assumptions (not measured) |  | review3 hh21g_9 property |  |
| 39 | `HH_ROOM_NONE` | ANSWER | No reported change in {room} after {since} up to {now}. | NO_ASSUMED | only when no change of any basis is listed (every change kind renders a line) | answers.changes: changed = bool(out); every change kind renders a line | slot set: room, since, now |  |
| 40 | `HH_CHG_FIRST` | OBSERVED | {name} {prop}: first reading {after} ({time}). | NO_ASSUMED | after is KNOWN: an ESTIMATED after renders HH_CHG_ASSUMED first | answers._change_tid: ESTIMATED after returns HH_CHG_ASSUMED first | sweep3 fresh_assumption |  |
| 41 | `HH_CHG_VALUE` | OBSERVED | {name} {prop}: reported {before}, then {after} ({time}). | VARIANT | HH_CHG_VALUE_ASSUMED |  | review3 hh21f_v16, control |  |
| 42 | `HH_CHG_VALUE_ASSUMED` | ESTIMATED | {name} {prop}: the hub assumed {before} (not measured), then {after} was reported ({time}). | SELF | the hub assumed X (not measured); 'then Y was reported' is the KNOWN after value |  | review3 hh21g_9 property |  |
| 43 | `HH_CHG_RECOVERED` | OBSERVED | {name} {prop}: a current reading returned: {after} ({time}). | NO_ASSUMED | after is KNOWN: an ESTIMATED after renders HH_CHG_ASSUMED first | answers._change_tid: ESTIMATED after returns HH_CHG_ASSUMED first | sweep3 fresh_assumption (RECOVERED to ESTIMATED is CHG_ASSUMED) |  |
| 44 | `HH_CHG_ASSUMED` | ESTIMATED | {name} {prop}: the hub now assumes {after}; not measured ({time}). | SELF | the hub now assumes; not measured |  | review3 hh21g_9 property |  |
| 45 | `HH_CHG_STALE` | OBSERVED | {name} {prop}: the last reading became too old to describe now ({time}). | VARIANT | HH_CHG_STALE_ASSUMED |  | review3 hh21f_v13_change, control |  |
| 46 | `HH_CHG_STALE_ASSUMED` | ESTIMATED | {name} {prop}: the hub's last assumption became too old to describe now; it was not measured ({time}). | SELF | the hub's last assumption; not measured |  | review3 hh21g_9 property |  |
| 47 | `HH_CHG_UNKNOWN` | UNKNOWN | {name} {prop}: no current reading any more ({time}); this is not the same as off. | VARIANT | HH_CHG_UNKNOWN_ASSUMED |  | review3 hh21g_8 (monkeypatch, disclosed) |  |
| 48 | `HH_CHG_INVALID` | UNKNOWN | {name} {prop}: the latest reading could not be read ({time}). | VARIANT | HH_CHG_INVALID_ASSUMED |  | review3 hh21g_1; postcode3 INVALID basis |  |
| 49 | `HH_CHG_INVALID_ASSUMED` | ESTIMATED | {name} {prop}: the hub's latest assumed value could not be read; it was not measured ({time}). | SELF | the hub's latest assumed value; not measured |  | review3 hh21g_9 property |  |
| 50 | `HH_ROOM_ASIDE` | NOTE | Note: reports from {entity} were set aside: {why} ({time}). | NO_ASSUMED | no value slot; set-aside entries are never ingested (replay: quarantined -> skipped) | replay.py: quarantined entity -> skipped, never kernel.ingest | slot set: entity, why, time |  |
| 51 | `HH_ROOM_CAVEAT` | NOTE | Note: this lists changes in what sources reported, not checked changes in the room; suggestions are not listed as changes. | VARIANT | HH_ROOM_CAVEAT_ASSUMED |  | review3 hh21f_v13_change |  |
| 52 | `HH_M1_STALE_ASSUMED` | ESTIMATED | {name} {prop}: the hub last assumed {value} {age} ({time}); it was not measured, and it is too old to describe now. | SELF | the hub last assumed; not measured (replaces M1 STALE) |  | review4 hh21h_v13, hh21h_hh21g_3, property | yes (re-check 4: replaces an M1 line) |
| 53 | `HH_M1_OBS_MEASURED` | OBSERVED | {name} {prop} reported {value} ({age}, {time}); measured sources counted: {n}. | NO_ASSUMED | counts and times the measured supporting observations only (replaces M1 OBS_*) | answers._m1_value_line: n and time from hh.supporting_details filtered by _basis == MEASURED | review4 hh21h_v21, hh21h_v20, property (n and time measured only) | yes (re-check 4: replaces an M1 line) |
| 54 | `HH_M1_OBS_MEDIA_MEASURED` | OBSERVED | {name} media app reports {value} ({age}, {time}); measured sources counted: {n}. This is the media session, not the power state. | NO_ASSUMED | as HH_M1_OBS_MEASURED (replaces M1 OBS_MEDIA) | as HH_M1_OBS_MEASURED | review4 hh21h_media, property | yes (re-check 4: replaces an M1 line) |
| 55 | `HH_M1_OBS_ASSUMED` | ESTIMATED | {name} {prop}: the hub's assumption {value} ({age}, {time}) agrees; it was not measured and is not counted as a source. | SELF | the hub's assumption; not measured, not counted as a source |  | review4 hh21h_v21, hh21h_v20, hh21h_media | yes (re-check 4: replaces an M1 line) |

Templates checked: 55 of 73 (the rest contain none of the words). VARIANT 17 (none added in re-check 4), SELF 19, NO_ASSUMED 19. New in re-check 4: the 4 HH_M1_* templates (last column), which replace M1 value lines whose value is not measured (D-DI2-5).

## B. DI-2 vocabulary words

| Slot | Word | Class | Variant / reason | Test |
|---|---|---|---|---|
| verdict | replaced by a newer report | VARIANT | replaced by a newer assumption | review3 hh21g_5 |
| flag | re-sent a report with an unchanged time | VARIANT | re-sent the hub's assumed state with an unchanged time | review3 hh21g_7 |
| reason | observed after now | SELF | the kernel's reason name for an event time after now; in the assumed freshness template the line already says 'the hub's assumed state (not measured)' | sweep3 vocabulary test |

Vocabulary words checked: 3 (unchanged in re-check 4; fixed in re-check 3: verdict and flag; 1 SELF). The new words themselves ('replaced by a newer
assumption', "re-sent the hub's assumed state ...", 're-sent its state ...') name no report.

## C. M1 lines inside is_on (explain.py byte-identical, HH-44; value lines replaced on the DI-2 side per D-DI2-5)

| Template | Tag | Text | Can a hub assumption reach it? |
|---|---|---|---|
| `OBS_MEDIA` | OBSERVED | {name} media app reports {value} ({age}, {time}). This is the media session, not the power state. | REPLACED (re-check 4, found by GUPPI's own probe): KNOWN can include an agreeing assumption; when any supporting observation is not measured, is_on shows HH_M1_OBS_MEDIA_MEASURED + HH_M1_OBS_ASSUMED. Test: review4 hh21h_media. |
| `OBS_AGREE` | OBSERVED | {name} {prop} reported {value} by {n} sources on {roots} different devices ({age}, {time}). | REPLACED (re-check 4 R4-B2, D-DI2-5; was misclassified 'KNOWN only'): KNOWN needs one measured supporting claim, so an assumption can be the second 'source' (V20). When any supporting observation is not measured, is_on shows HH_M1_OBS_MEASURED (measured count and time) + HH_M1_OBS_ASSUMED (ESTIMATED). Tests: review4 hh21h_v20, control, property. |
| `NOTE_ONE_EXPORT` | NOTE | Note: all of these readings arrive through one hub export, so different devices are not different origins. | follows OBS_AGREE (M1 emits it); kept after a replaced OBS_AGREE as a caveat. No value, NOTE. |
| `OBS_SAME_DEVICE` | OBSERVED | {name} {prop} reported {value} by {n} sources from the same device ({age}, {time}). | REPLACED (re-check 4 R4-B2, D-DI2-5; was misclassified 'KNOWN only'): V21 counted the assumption and showed its time. Same replacement as OBS_AGREE. Tests: review4 hh21h_v21 (kills O205), same-device measured control, property. |
| `OBS_REPORTED` | OBSERVED | {name} {prop} reported {value} ({age}, {time}). | REPLACED under the same rule (fail closed). Not demonstrated with an assumption: M1 uses it for one supporting claim (then measured, kernel rule 6) or for >= 2 independent roots with an uncertainty. |
| `EST` | ESTIMATED | {name} {prop} assumed {value} by the hub, not measured ({age}, {time}). | SELF ('assumed ... by the hub, not measured'). |
| `STALE` | OBSERVED | {name} {prop} last reported {value} {age} ({time}); that reading is too old to describe now. | REPLACED (re-check 4 R4-B1, D-DI2-5; was REACHABLE, V13 / HH-21g (3), tagged OBSERVED): when the stale value's basis (spec 4.3) is not MEASURED, is_on shows HH_M1_STALE_ASSUMED (ESTIMATED) instead. Verbatim only for a measured stale value. Tests: review4 hh21h_v13, hh21h_hh21g_3, control. |
| `DISPUTED` | CONFLICT | {name} {prop}: sources disagree ({n} reports) and no value is chosen. | REACHABLE (HH-21b, HH-21g (2)): '(n reports)' counts a hub assumption among the contenders (CONFLICT, no value). Named limitation (spec section 7; Bedrock re-check 4: OK). |
| `CROSSCHECK` | CONFLICT | {name} {prop}: these readings and suggestions point different ways, and none is chosen. | REACHABLE (HH-21e / HH-21g (3)): 'these readings' when the reading is a hub assumption (CONFLICT). Named limitation (spec section 7; Bedrock re-check 4: OK). |
| `UNK_NO_SOURCE` | UNKNOWN | GUPPI has no source that reports {name} {prop}. | negation, no value. |
| `UNK_NO_DATA` | UNKNOWN | GUPPI has no current reading for {name} {prop} ({absent}). | negation, no value. |
| `UNK_UNREADABLE` | UNKNOWN | The latest report for {name} {prop} could not be read ({reason}). | REACHABLE (HH-21g (1)): 'The latest report' for an unreadable hub assumption (UNKNOWN). Named limitation (spec section 7; Bedrock re-check 4: OK). |
| `INF_MEDIA_ON` | INFERRED | The media app reports {value}; a playing session usually means the screen is showing something, which suggests {name} is probably on, but nothing has confirmed its power state. | KNOWN media point only (infer.py:156). A KNOWN media point can include an agreeing assumption; the measured session did report the value, and the line gives no time or count. INFERRED, not OBSERVED. |
| `INF_MEDIA_MAYBE` | INFERRED | The media app reports {value}; that suggests {name} may be on, but nothing has confirmed its power state. | as INF_MEDIA_ON (infer.py:159). |
| `NOTE_UNKNOWN_REASON` | NOTE | Note: a report for {name} {prop} carries a reason GUPPI does not recognize, so it is treated as uncertain. | possible, not demonstrated: 'a report for' could be an assumed report (NOTE, no value). Named in spec section 7. |
| `NOTE_TIME_MISSING` | NOTE | Note: a report for {name} {prop} had no usable time ({reason}), so it is never treated as current. | possible, not demonstrated: 'a report for' could be an assumed report (NOTE, no value). Named in spec section 7. |
| `NOTE_DRAW_NOT_USED` | NOTE | Note: the power draw reading for {name} was not used to suggest anything about {prop}: {unused}. | the {unused} slot says 'it is assumed by the hub, not measured' for an ESTIMATED draw: SELF-labelled. |
| `NOTE_RULE_OF_THUMB` | NOTE | Note: "probably" and "may be" here come from a fixed rule of thumb, not from measured odds; the rule is uncalibrated. | 'measured odds': about calibration, no value. |
| `NOTE_DRAW_INVALID` | NOTE | Note: a draw reading for {name} below zero cannot be right and was not used. | only for a KNOWN draw point (infer.py:171 branch). |
| `NOTE_REPEATED` | NOTE | Note: {entity} re-sent a report with an unchanged time; a repeated old reading is still old. | REACHABLE (HH-21g (7)): 're-sent a report' for a re-sent assumed entry (NOTE). Named limitation (spec section 7; Bedrock re-check 4: OK). |
| `NOTE_QUARANTINE` | NOTE | Note: reports from {entity} were set aside: {why}. | No value; set-aside entries are never ingested. Listed in spec section 7 with NOTE_REPEATED. |
| `OWNER` | OWNER_REPORTED | The owner recorded {text} ({age}, {time}). An owner report is shown beside the readings and changes none of them. | owner record, not a hub value. |
| `INF_CARRIED` `{carried}` slot | NOTE | Note: the line above carries forward: {carried}. (template itself has none of the words) | REACHABLE in a fresh variant of the HH-21g (3) scene (assumed TV A power "off" and Cast "playing", both at t+8 s): the slot can say "it comes from the same device as the reading it is about". Correction after Bedrock re-check 4: in the exact HH-21g (3) scene (stale assumption, Cast at t+198 s) the slot says "meaning uncorroborated". Named limitation (spec section 7; re-check 4: OK). |

M1 keyword templates checked: 22, plus the INF_CARRIED slot phrase. REPLACED on the DI-2 side when the value is not measured (D-DI2-5): 5 (STALE, OBS_AGREE, OBS_SAME_DEVICE, OBS_MEDIA, OBS_REPORTED). Still reachable by an assumption and shown verbatim: 4 templates (UNK_UNREADABLE, CROSSCHECK, DISPUTED, NOTE_REPEATED) plus the INF_CARRIED phrase: none shows a value, none is tagged OBSERVED; named limitations in spec section 7 (Bedrock re-check 4 ruling: OK).

### Re-check 4 ruling per M1 line (Bedrock recheck4.md item 4) and what this round did

| M1 line | Ruling | This round |
|---|---|---|
| `STALE` | BLOCKS MERGE | replaced by `HH_M1_STALE_ASSUMED` when not measured (R4-B1) |
| `OBS_SAME_DEVICE` / `OBS_AGREE` | BLOCKS MERGE | replaced by `HH_M1_OBS_MEASURED` + `HH_M1_OBS_ASSUMED` when any supporting value is not measured (R4-B2); `OBS_MEDIA` and `OBS_REPORTED` under the same rule |
| `UNK_UNREADABLE` | OK as named limitation | unchanged, listed in spec section 7 |
| `CROSSCHECK` | OK as named limitation | unchanged, listed in spec section 7 |
| `DISPUTED` | OK as named limitation | unchanged, listed in spec section 7 |
| `NOTE_REPEATED` | OK as named limitation | unchanged, listed in spec section 7 |
| `INF_CARRIED` | OK as named limitation | unchanged; repro scene wording corrected (variant, not the exact HH-21g (3) scene) |

## D. Spec section 4 lines (origin/agent/di2-spec, lines 117-336)

Classes here: RULE (states an assumed-basis rule or variant), VARIANT (names a measured form and its assumed form), NO_ASSUMED
(states why no assumption reaches the line), DATA (names kernel fields, codes or structure; no user-facing wording of a value).

| Line | Text | Class | Note |
|---|---|---|---|
| 153 | `p.excluded`, the source id, the observed value and the observed time, as recorded by the kernel. **This is the one change to M1 | DATA | names the kernel's recorded fields (observed value/time); no output wording |
| 157 | observation id). (The newest id alone would misread an out-of-order arrival: an older report arriving late is `SUPERSEDED` while the | DATA | explains the kernel SUPERSEDED placement; no output wording |
| 158 | source's newer report still supports the answer.) | DATA | explains the kernel SUPERSEDED placement; no output wording |
| 169 | \| no observation of this source in `p` \| `NO_REPORT` \| | DATA | verdict code NO_REPORT: no observation of any basis |
| 172 | A `SET_ASIDE` source keeps its kernel placement as `kernel_verdict`. When that is `CURRENT`, an earlier report received before the | VARIANT | HH_FRESH_HELD; the assumed form HH_FRESH_HELD_ASSUMED is named in the same sentence |
| 176 | Awareness flags from the latest accepted step (`GAP`, `DROPPED`, `REPORT_REPEATED_UNCHANGED`) are attached to the source's entity. | DATA | flag code names; wording variants in 4.4 ("re-sent ..." bullet) |
| 177 | `CURRENT` with `REPORT_REPEATED_UNCHANGED` is still `CURRENT` only if the kernel says so; the flag is shown beside it. | DATA | flag code names; wording variants in 4.4 ("re-sent ..." bullet) |
| 179 | 4. **Per entity, then per device.** An entity with a measured and an `#assumed` route is one entity: its verdict is `CURRENT` if any | DATA | entity/device verdict codes ('reported' = has an observation of any basis) |
| 180 | of its sources is, otherwise the verdict of a source that reported (`NO_REPORT` only if none did). Per device, over its routed | DATA | entity/device verdict codes ('reported' = has an observation of any basis) |
| 182 | reported or was set aside; `NO_REPORTS` when none ever reported. The device line names every non-current source and | DATA | entity/device verdict codes ('reported' = has an observation of any basis) |
| 183 | the newest observed time among its sources (displayed, never compared to a threshold). It names that time as a "newest | RULE | device line: 'newest report' only when every source at the newest time is measured (HH-21d) |
| 184 | report" (template `HH_FRESH_DEVICE`, tagged `FRESHNESS`) only when every source at that newest time is a measured report. | RULE | device line: 'newest report' only when every source at the newest time is measured (HH-21d) |
| 185 | When the newest item is a hub assumption (any source at that time is not `MEASURED`, including an `#assumed` route), the | RULE | device line: 'newest report' only when every source at the newest time is measured (HH-21d) |
| 187 | is never called a report. | RULE | device line: 'newest report' only when every source at the newest time is measured (HH-21d) |
| 191 | Scans every resource in the layout at `now`. Each `Conflict(kind, subject, observed, inferred)`, no `winner` field anywhere: | DATA | conflict structure and table headers (field names) |
| 193 | \| Kind \| Source of truth \| Observed sides \| Inferred sides \| | DATA | conflict structure and table headers (field names) |
| 196 | \| `READING_VS_SUGGESTION` \| M1 `R-CROSSCHECK` with `INFERENCE_DISAGREES_WITH_*` \| the subject's own point (status and value) \| each disagree | NO_ASSUMED | SUGGESTIONS_DISAGREE sides are basis points of KNOWN inferences (sweep3 suggestion test) |
| 197 | \| `SUGGESTIONS_DISAGREE` \| M1 `R-CROSSCHECK` with `INFERENCES_DISAGREE` (e.g. Cast `playing` while the plug draws 0 W) \| the basis points of | NO_ASSUMED | SUGGESTIONS_DISAGREE sides are basis points of KNOWN inferences (sweep3 suggestion test) |
| 202 | text names the observed sides first, then the inferred sides, each tagged `INFERRED` and worded "suggests". | DATA | ordering of sides |
| 204 | **Side basis (added after Bedrock review, A-BL1).** Every non-inferred side (`ObservedSide`) carries `basis`, closed values | RULE | side basis and rendering by basis (A-BL1, R2-A1, re-check 3 DISPUTED) |
| 205 | `MEASURED` and `ASSUMED`. For a report side it is the basis the kernel recorded for that observation (`measured` / `estimated`, | RULE | side basis and rendering by basis (A-BL1, R2-A1, re-check 3 DISPUTED) |
| 209 | gives `ASSUMED` and `KNOWN` gives `MEASURED`. | RULE | side basis and rendering by basis (A-BL1, R2-A1, re-check 3 DISPUTED) |
| 210 | - `STALE`: the observation(s) behind `last_observed`, i.e. every excluded observation with that value and that observed time. The side | RULE | side basis and rendering by basis (A-BL1, R2-A1, re-check 3 DISPUTED) |
| 211 | is `MEASURED` only when there is at least one and every one of them is a measured report; otherwise `ASSUMED`. So a stale hub | RULE | side basis and rendering by basis (A-BL1, R2-A1, re-check 3 DISPUTED) |
| 212 | assumption is `ASSUMED`, and a measured report and an assumption tied at the same time fail closed to `ASSUMED` (as in 4.2). | RULE | side basis and rendering by basis (A-BL1, R2-A1, re-check 3 DISPUTED) |
| 213 | - `DISPUTED` (added after Bedrock re-check 3, wording sweep): `MEASURED` only when there is at least one contender (supporting or | RULE | side basis and rendering by basis (A-BL1, R2-A1, re-check 3 DISPUTED) |
| 214 | conflicting observation) and every contender is a measured report; otherwise `ASSUMED`. The side has no value; it is rendered | RULE | side basis and rendering by basis (A-BL1, R2-A1, re-check 3 DISPUTED) |
| 215 | `HH_SIDE_POINT_DISPUTED` ("Observed: the sources ... disagree", `OBSERVED`) only when `MEASURED`, and otherwise | RULE | side basis and rendering by basis (A-BL1, R2-A1, re-check 3 DISPUTED) |
| 216 | `HH_SIDE_POINT_DISPUTED_ASSUMED` (`ESTIMATED`, "the sources ..., including the hub's assumption (not measured), disagree"). | RULE | side basis and rendering by basis (A-BL1, R2-A1, re-check 3 DISPUTED) |
| 219 | A `MEASURED` side is tagged `OBSERVED` ("Observed: | RULE | side basis and rendering by basis (A-BL1, R2-A1, re-check 3 DISPUTED) |
| 220 | ... reported ..."). An `ASSUMED` side is tagged `ESTIMATED` and worded "the hub assumes ...; not measured"; it is never tagged | RULE | side basis and rendering by basis (A-BL1, R2-A1, re-check 3 DISPUTED) |
| 221 | `OBSERVED`. A side whose value the kernel could not type is shown as unreadable (tagged `UNKNOWN`), never as a value. A command | RULE | side basis and rendering by basis (A-BL1, R2-A1, re-check 3 DISPUTED) |
| 223 | with both a measured and an `#assumed` route name which route each line is about, so no two freshness lines are identical. | RULE | side basis and rendering by basis (A-BL1, R2-A1, re-check 3 DISPUTED) |
| 224 | The device freshness line follows section 4.2: it never calls a hub assumption a "newest report". | RULE | side basis and rendering by basis (A-BL1, R2-A1, re-check 3 DISPUTED) |
| 226 | **Conflict heads (added after Bedrock re-check 3, wording sweep).** `CONF_SOURCES` ("sources report different values") is | RULE | conflict heads and their assumed forms (re-check 3) |
| 228 | assumption (not measured), differ"). `CONF_READING` ("a reading and a suggestion") is used only when the point side does not carry | RULE | conflict heads and their assumed forms (re-check 3) |
| 229 | an assumption; otherwise `CONF_READING_ASSUMED` ("the hub's assumption (not measured) and a suggestion"). `CONF_SUGGESTIONS` | RULE | conflict heads and their assumed forms (re-check 3) |
| 230 | ("suggestions from different readings") has no assumed form because M1 inferences read only `KNOWN` points, whose basis is | RULE | conflict heads and their assumed forms (re-check 3) |
| 231 | `MEASURED` (section 4.4 note). "Carries an assumption" is defined in section 4.4. | RULE | conflict heads and their assumed forms (re-check 3) |
| 245 | not measured, which DI-2 replaces: see "the one exception to verbatim" below, D-DI2-5), then every DI-2 conflict about the | RULE | the one exception to verbatim: M1 STALE / OBS_* lines whose value is not measured are replaced (re-check 4, D-DI2-5) |
| 249 | byte-identical, HH-44). DI-2 replaces an M1 value line, in place, when the value behind it is not measured: | RULE | the one exception to verbatim: M1 STALE / OBS_* lines whose value is not measured are replaced (re-check 4, D-DI2-5) |
| 250 | - M1 `STALE` whose stale value's basis (section 4.3 "Side basis", the same rule `SHORT_STALE` uses) is not `MEASURED` → | RULE | the one exception to verbatim: M1 STALE / OBS_* lines whose value is not measured are replaced (re-check 4, D-DI2-5) |
| 251 | `HH_M1_STALE_ASSUMED` (`ESTIMATED`; "{name} {prop}: the hub last assumed {value} {age} ({time}); it was not measured, and it is | RULE | the one exception to verbatim: M1 STALE / OBS_* lines whose value is not measured are replaced (re-check 4, D-DI2-5) |
| 253 | - M1 `OBS_REPORTED` / `OBS_AGREE` / `OBS_SAME_DEVICE` when any supporting observation's recorded basis is not `measured` → | RULE | the one exception to verbatim: M1 STALE / OBS_* lines whose value is not measured are replaced (re-check 4, D-DI2-5) |
| 254 | `HH_M1_OBS_MEASURED` (`OBSERVED`; "{name} {prop} reported {value} ({age}, {time}); measured sources counted: {n}."), where `n` | RULE | the one exception to verbatim: M1 STALE / OBS_* lines whose value is not measured are replaced (re-check 4, D-DI2-5) |
| 255 | counts distinct measured supporting sources only and `{age}` / `{time}` are those of the newest measured supporting observation; | RULE | the one exception to verbatim: M1 STALE / OBS_* lines whose value is not measured are replaced (re-check 4, D-DI2-5) |
| 256 | M1 `OBS_MEDIA` in the same case → `HH_M1_OBS_MEDIA_MEASURED` (same rule, M1's media-session wording). Each is directly followed | RULE | the one exception to verbatim: M1 STALE / OBS_* lines whose value is not measured are replaced (re-check 4, D-DI2-5) |
| 257 | by `HH_M1_OBS_ASSUMED` (`ESTIMATED`; "{name} {prop}: the hub's assumption {value} ({age}, {time}) agrees; it was not measured and | RULE | the one exception to verbatim: M1 STALE / OBS_* lines whose value is not measured are replaced (re-check 4, D-DI2-5) |
| 261 | M1's headline was replaced). For a point whose values are all measured nothing is replaced, so the answer equals M1's output. | RULE | the one exception to verbatim: M1 STALE / OBS_* lines whose value is not measured are replaced (re-check 4, D-DI2-5) |
| 263 | → `SHORT_CONFLICT` ("unclear; GUPPI does not pick one"); `OBS_*` headline with no headline notes → `SHORT_REPORTED`; `OBS_*` with | RULE | short answers: SHORT_STALE / SHORT_CONFLICT assumed forms (R3-A1) |
| 264 | notes → `SHORT_REPORTED_UNCERTAIN`; `STALE` → `SHORT_STALE` ("not known now; last reported ...") when the stale value's | RULE | short answers: SHORT_STALE / SHORT_CONFLICT assumed forms (R3-A1) |
| 265 | basis (section 4.3 "Side basis", from the observation behind `last_observed`) is `MEASURED`, else `SHORT_STALE_ASSUMED` | RULE | short answers: SHORT_STALE / SHORT_CONFLICT assumed forms (R3-A1) |
| 266 | ("Not known now. The hub last assumed X for ... power; it was not measured, and it is too old to describe now."; added after | RULE | short answers: SHORT_STALE / SHORT_CONFLICT assumed forms (R3-A1) |
| 270 | has about ... power, including the hub's assumption (not measured), points different ways") when any side of a DI-2 conflict about | RULE | short answers: SHORT_STALE / SHORT_CONFLICT assumed forms (R3-A1) |
| 271 | the resource's power carries an assumption (a report side with basis `ASSUMED`, or a projection side with basis `ASSUMED` that has a | RULE | short answers: SHORT_STALE / SHORT_CONFLICT assumed forms (R3-A1) |
| 274 | least one supporting claim is measured (kernel `project.py` rule 6), so `SHORT_REPORTED` / `SHORT_REPORTED_UNCERTAIN` never | NO_ASSUMED | SHORT_REPORTED*, SHORT_PROBABLY/MAYBE never rest on an assumption alone; a KNOWN point may include an agreeing assumption, hence the replacement (R4-B2) |
| 277 | the measured report. `INF_*` heads occur only when power is not `KNOWN`, `ESTIMATED`, `STALE` or `DISPUTED` (M1 headline | NO_ASSUMED | SHORT_REPORTED*, SHORT_PROBABLY/MAYBE never rest on an assumption alone; a KNOWN point may include an agreeing assumption, hence the replacement (R4-B2) |
| 279 | readings suggest") never rest on an assumption. | NO_ASSUMED | SHORT_REPORTED*, SHORT_PROBABLY/MAYBE never rest on an assumption alone; a KNOWN point may include an agreeing assumption, hence the replacement (R4-B2) |
| 280 | - Never "is on" / "is off" in any short answer: the strongest form is "was reported on", because every reading arrives through one | NO_ASSUMED | 'was reported on' is SHORT_REPORTED, KNOWN only |
| 289 | `VALUE_CHANGED` ("reported X, then Y"), `RECOVERED`, `BECAME_STALE`, `BECAME_DISPUTED`, `BECAME_UNKNOWN`, `BECAME_INVALID`. | VARIANT | the change kinds; the basis rules follow in the next bullet |
| 293 | - after `ESTIMATED` (`VALUE_CHANGED` or `RECOVERED`) → `CHG_ASSUMED` ("the hub now assumes Y; not measured"), as before; | RULE | basis of a change (R3-A1; Bedrock's '4.5') |
| 294 | - `VALUE_CHANGED` with no before value → `CHG_FIRST` ("first reading Y"): the after point is `KNOWN`, so measured; | RULE | basis of a change (R3-A1; Bedrock's '4.5') |
| 295 | - `VALUE_CHANGED` whose before value is `ASSUMED` → `CHG_VALUE_ASSUMED` (`ESTIMATED`; "the hub assumed X (not measured), then Y was | RULE | basis of a change (R3-A1; Bedrock's '4.5') |
| 296 | reported"); `CHG_VALUE` ("reported X, then Y", `OBSERVED`) only when both values are `MEASURED`; | RULE | basis of a change (R3-A1; Bedrock's '4.5') |
| 297 | - `RECOVERED` with a `KNOWN` after → `CHG_RECOVERED` ("a current reading returned"): measured, as above; | RULE | basis of a change (R3-A1; Bedrock's '4.5') |
| 299 | describe now; it was not measured"); `CHG_STALE` ("the last reading became too old") only when `MEASURED`; | RULE | basis of a change (R3-A1; Bedrock's '4.5') |
| 302 | - `BECAME_INVALID`: the basis of the excluded `INVALID` / `LATEST_INVALID` observations behind the status (`MEASURED` only when | RULE | basis of a change (R3-A1; Bedrock's '4.5') |
| 303 | there is at least one and all are measured) → `CHG_INVALID_ASSUMED` (`ESTIMATED`; "the hub's latest assumed value could not | RULE | basis of a change (R3-A1; Bedrock's '4.5') |
| 304 | be read; it was not measured") when `ASSUMED`, else `CHG_INVALID`; | RULE | basis of a change (R3-A1; Bedrock's '4.5') |
| 307 | assumptions (not measured):") instead of `ROOM_HEAD` ("Reported changes ..."), and the caveat is `ROOM_CAVEAT_ASSUMED` ("changes | RULE | room heading and caveat assumed forms |
| 309 | reported and what the hub assumed", still said "reported") instead of `ROOM_CAVEAT`. | RULE | room heading and caveat assumed forms |
| 311 | "replaced by a newer assumption", never "a newer report"; `HH_FRESH_HELD` for an `#assumed` source is `HH_FRESH_HELD_ASSUMED` | RULE | verdict, held and flag words |
| 312 | ("an earlier hub assumption ... still counts"); the "re-sent ... with an unchanged time" flag says "a report" only when that | RULE | verdict, held and flag words |
| 313 | step's entry was ingested through a measured route, "the hub's assumed state" when through an `#assumed` route, and "its state" | RULE | verdict, held and flag words |
| 316 | section 10 lists each with its code reference or test): `SHORT_REPORTED*` and `CHG_FIRST` / `CHG_RECOVERED` (a `KNOWN` point | NO_ASSUMED | list of lines shown never to receive an assumption (this table, section A) |
| 321 | - Flags for entities routed to the room's resources (`GAP`, `DROPPED`, `REPORT_REPEATED_UNCHANGED`) and set-aside entities are listed | DATA | flag code names |
| 323 | - No change: `ROOM_NONE` ("No reported change ..."), always followed by `ROOM_CAVEAT`. `ROOM_CAVEAT` follows every room answer: | VARIANT | ROOM_NONE / ROOM_CAVEAT; the assumed caveat is named in the same bullet |
| 324 | "this lists changes in what sources reported, not checked changes in the room; suggestions are not listed as changes" (or | VARIANT | ROOM_NONE / ROOM_CAVEAT; the assumed caveat is named in the same bullet |
| 332 | **Clock-ahead reports (added after Bedrock review, A-S5).** For a report whose own time is ahead of its receipt (HH-16), the kernel | DATA | clock-ahead prose; the template HH_FRESH_SOURCE_CLOCK has no report wording |
| 334 | exclusion reason (for example "latest invalid") and says the report's clock looks wrong so its time was treated as the receipt time, | DATA | clock-ahead prose; the template HH_FRESH_SOURCE_CLOCK has no report wording |

Spec lines checked: 80; DATA 15, NO_ASSUMED 7, RULE 54, VARIANT 4.


## 12. Fix after Bedrock's re-check 5 of `eec03f5` / `2c2811b` (R5-B1; 2026-11-19 America/Chicago)

Re-check: `/workspace/pbca/guppi-di2-impl/RND/recheck5.md` (sha256 `f4a9afeed2b142c1a848bd6de5de535f5fb954b1ff94d93b702825fa9bdce6dc`,
verified). It is advisory only. Verdicts: #36 `02c2140` MERGE, 0 blockers (R4-A1 closed); #38 MERGE AFTER FIXES (R4-B1 and R4-B2
closed). One new blocker, **R5-B1**: in a conflict, `household._side_of_point` (KNOWN branch) dated the projection side by
`observed_window[1]`, which is the newest supporting claim of **either** basis. A newer agreeing hub assumption therefore put its
time on a measured value. Repro V31: plug measured "off" and Cast "playing" at t+8, then assumed TV power "off" at t+12, and
`is_on(tv_a)` at t+20. It gave `OBSERVED HH_SIDE_POINT | Observed: "TV A" power reported "off" (8 s ago, 2026-11-01T20:00:12Z).`,
but the measured time is 20:00:08Z.

**Decision D-DI2-6** (Nov 19, 2026): R5-B1 side-point time uses newest measured claim. Decided by Bedrock under Ben's delegation; adopted by GUPPI Lead.

No spec or plan change: principle 1 at `02c2140` already says no line "gives an assumption's time as an observation time". PR #36
is untouched. D-DI2-6 is recorded here (append-only), not in spec section 10, because the spec was not to change this round.

**Order (no rebase, no force-push; commits made locally and pushed once at the end).** **Red first** `088e07d`
(`test_di2_review5.py`, plus the mutation SUITE entry); **fix** `c29ced6` (`src/guppi/awareness/household.py` only); this docs
commit.

| Finding | Fix | Tests |
|---|---|---|
| **R5-B1** (V31, READING_VS_SUGGESTION side) | `_side_of_point`, KNOWN branch: when the supporting observations include a non-measured one, the side is dated by the newest **measured** supporting observation (None = "time unknown" when none of them has a time). If there is no measured support at all, the side fails closed to ASSUMED (unreachable by kernel rule 6). A measured-only side keeps the kernel's `observed_window[1]` exactly as before | `test_r5b1_v31_reading_side_*`: the exact line `Observed: "TV A" power reported "off" (12 s ago, 2026-11-01T20:00:08Z).`, the structured `Conflict` side `observed_at` = 20:00:08Z, and the D-DI2-5 lines unchanged. `test_r5b1_v31_one_snapshot_variant_*` |
| **Audit, same pattern** (V33, V34: SUGGESTIONS_DISAGREE sides, same function) | The same change | `test_r5b1_v33_*` (media side) and `test_r5b1_v34_*` (power-draw side) |
| Audit controls | none needed | measured only; older assumption; ESTIMATED side (the assumption's own time, "Assumed, not measured"); `test_r5b1_property_*` (every OBSERVED line with a time in six mixed scenes shows a measured observation's time); `test_r5b1_side_rule_*` (unit: newest measured, order-independent, unknown time, measured-only unchanged, fail closed) |

The audit table covers every user of `observed_window[1]` and of the other "newest claim" times. It is in the pack as
`04-R5-AUDIT.md`. 18 rows were checked; two were affected (both callers of `_side_of_point`, fixed together) and the rest are
pinned by new or existing tests.

**Correction to section 11 (append-only).** Section 11 said "`OBS_REPORTED` with an assumption among its supporting observations
was not demonstrated". The round-5 audit demonstrates it. In V34 (measured 1.5 W draw at t+8, an agreeing `#assumed` draw at t+12,
one device), M1 shows `OBS_REPORTED`, and `is_on` already replaces it with `HH_M1_OBS_MEASURED` (measured time 20:00:08Z, 1 source)
plus `HH_M1_OBS_ASSUMED`, under D-DI2-5. `test_r5b1_v34_*` now pins this.

**Red count at `cd1a7a9`, re-verified (Bedrock: "7 failed, 3 passed ... 11 UNVERIFIED as a total").** Both figures are right; they
count different scopes. Re-run offline at `cd1a7a9` in a clean worktree:
- `test_di2_review4.py` alone: **7 failed, 3 passed** (Bedrock's figure).
- The whole suite: **11 failed, 3850 passed** in 497.62s (ended 04:36:53 AM CT). This matches CI 44494861809.

The other 4 failures are outside `test_di2_review4.py`, and each fails because the red commit changed the frozen table, the oracle
and the sweep pin before the fix:
- `test_di2_answers.py::test_hh40_*` (frozen-table equality)
- `test_di2_review3.py::test_hh21f_v13_*` and `::test_hh21g_9_*` (the tightened oracle)
- `test_di2_sweep3.py::test_every_template_*` (the sweep classification)

Section 11's "11 failed, 169 passed" was the DI-2 test files only (as it says), not the whole suite. The logs are in the pack.

**Red / green evidence (full offline suite, `unshare -rn`, loopback up, `/tmp/guppi-tools-venv` Python 3.13.5).**
- Red `088e07d`: **6 failed, 3864 passed** in 457.60s (04:41:03 to 04:48:42 AM CT). All 6 failures are `test_di2_review5.py`
  assertions on the dated time (20:00:12Z where 20:00:08Z was expected). The 2 controls pass.
- Green `c29ced6`: **3870 passed** in 449.33s (04:51:20 to 04:58:50 AM CT). This docs commit changes no code or test.

**Verification.** Full offline suite 3870 passed at `c29ced6`; pyflakes clean; agentops validate ok; ci-check ok vs `main` (`af93d98`) and vs `02c2140`,
**kernel diff: none**. `explain.py` sha256 `a28412d5ef49037a506cec6456dc6e59355c8df51fef28ee5c108f6965850ba3`, the same before and
after (HH-44).

**Mutation, official run 14 at `c29ced6`** (the honest harness; per-worker basetemp and TMPDIR; KILLED only on exit 1 with a real
FAILED test; 05:01:02 to 05:15:40 AM CT; free inodes 78,570 at start):
- 618 raw mutants. Unique by label **603/618 (97.57%)**, by source **602/617 (97.57%)**, raw **603/618 (97.57%)**.
- **0 GLOBAL, 0 TIMEOUT.** 15 survivors, the same source sites as run 13, renumbered: household.py lines after the fix moved by +12,
  so O184 is now O195, and answers.py ids moved by +11.
- All 11 mutants on the changed lines (household.py 284-294, O134 to O144) are **KILLED**, including `max`->`min` on the measured
  time (O143), `<`->`<=` on the "assumption among the support" test (O141), and `and`->`or` (O140).

The full audit table (`04-R5-AUDIT.md` in the pack) follows.


### 04-R5-AUDIT: every user of a "newest claim" time (Bedrock re-check 5, R5-B1)

The question for each row: can this line or field show **an assumption's time as an observation time** (spec principle 1 at
02c2140)? The audit was done on `agent/di2-household` at eec03f5, by reading the code and running our own probes
(`probe_r5.py`, `probe_r5b.py`, with before/after outputs in this pack). The fix commit is `c29ced6` and the red commit is
`088e07d`. Every test named below is in `tests/device_intelligence/`.

Search used: `rg -n "observed_window|last_observed|newest|observed_at|received_at" src/` outside `src/guppi/kernel`, plus the
kernel's own definition of `observed_window` (`project.py` L164-167: `(min lo, max hi)` over **all** basis rows, of any basis).

| # | Where | Field / time used | Basis of the time shown | Affected? | Outcome / test |
|---|---|---|---|---|---|
| 1 | `household._side_of_point`, KNOWN branch, caller `conflicts` → **READING_VS_SUGGESTION** side → `answers._side_lines` `HH_SIDE_POINT` (OBSERVED) + `Conflict.observed[0].observed_at` | `p.observed_window[1]` | newest supporting claim of **either** basis | **YES (R5-B1, V31)** | Fixed red-first in `088e07d` → `c29ced6`. V31 now shows `Observed: "TV A" power reported "off" (12 s ago, 2026-11-01T20:00:08Z).` and the side's `observed_at` is 20:00:08Z. Tests: `test_di2_review5.py::test_r5b1_v31_reading_side_*` and `..._v31_one_snapshot_variant_*` (red→green), plus `test_r5b1_property_*` and `test_r5b1_side_rule_*` |
| 2 | the same function, caller `conflicts` → **SUGGESTIONS_DISAGREE** sides (each inference's basis point) → `HH_SIDE_POINT` | `p.observed_window[1]` | same as row 1 | **YES (found by this audit)**. V33: measured Cast "playing" at t+8 plus an agreeing assumed copy at t+12 gave the media side 20:00:12Z. V34: the same with the 1.5 W draw | The same fix. Tests: `test_r5b1_v33_*` and `test_r5b1_v34_*` (red→green). The SWEEP entry for `HH_CONF_SUGGESTIONS` ("sides are KNOWN, so MEASURED") still holds: the basis was already right, only the time was wrong |
| 3 | `_side_of_point`, KNOWN branch, with **measured-only** support | `p.observed_window[1]` | measured only | no | Kept as is (the kernel window, no behaviour change). Tests: `test_r5b1_v31_controls_*` (measured only, and an older assumption), `test_r5b1_side_rule_*` (measured-only case) |
| 4 | `_side_of_point`, **ESTIMATED** branch → `HH_SIDE_POINT_ASSUMED` (ESTIMATED, "Assumed, not measured: the hub assumes …") | `p.observed_window[1]` | kernel rule 6: ESTIMATED ⇔ every supporting claim is `estimated`, so it is the assumption's own time, shown as an assumption | no | Test: `test_r5b1_v31_estimated_side_keeps_the_assumptions_own_time_and_says_assumed` |
| 5 | `_side_of_point`, **STALE** branch | `p.last_observed[1]` (one observation) | basis of the observations behind that value and time (R2-B1 / D-DI2-3); ASSUMED → `HH_SIDE_POINT_ASSUMED` | no | Existing tests rendering `HH_SIDE_POINT_ASSUMED`: `test_di2_review1.py`, `test_di2_review2.py` (HH-21e), `test_di2_postcode3.py`, `test_di2_sweep3.py` |
| 6 | `_side_of_point`, **DISPUTED** | none (`at=None`) | n/a | no | No time is rendered. Existing tests: HH_SIDE_POINT_DISPUTED[_ASSUMED] (review3 / sweep3) |
| 7 | `household.conflicts`, **SOURCES_DISAGREE** sides (one per observation) | `d.observed_at` of that observation | that observation's own basis (`_basis(d)`) → `HH_SIDE_REPORT` / `HH_SIDE_ASSUMED` | no | Existing tests rendering `HH_SIDE_ASSUMED`: `test_di2_review1.py`, `test_di2_sweep3.py` (Bedrock regression V27 also checked it) |
| 8 | `household.point_basis` (spec 4.4 "Basis of a change") → `_side_of_point(...).basis` | basis only, no time | no time used | no | The fix only changes the basis in the fail-closed case (KNOWN with no measured supporting detail), which kernel rule 6 makes unreachable. Unit test: `test_r5b1_side_rule_*` (last case) |
| 9 | M1 `explain._observation` `latest = p.observed_window[1]` → `OBS_REPORTED` / `OBS_AGREE` / `OBS_SAME_DEVICE` / `OBS_MEDIA` (OBSERVED) | `observed_window[1]` | either basis | covered by D-DI2-5 (explain.py frozen) | `answers._m1_value_line` replaces these lines when any supporting observation is not measured: `HH_M1_OBS_*` shows the newest **measured** time (`_newest(measured)`). New audit evidence: V34 shows that **OBS_REPORTED with an agreeing assumption is reachable** (section 11 said it was "not demonstrated"; corrected in section 12). Test: `test_r5b1_v34_*` pins it. Also review4 `hh21h_*` |
| 10 | M1 `explain._observation` `EST` (ESTIMATED) | `observed_window[1]` | all supporting claims are assumptions (rule 6) | no | It is the assumption's time on an ESTIMATED line. Shown verbatim |
| 11 | M1 `STALE` and DI-2 `HH_M1_STALE_ASSUMED` / `HH_SHORT_STALE[_ASSUMED]` | `p.last_observed` | `_point_side(...).basis` | no | D-DI2-5 (R4-B1). The short line has no time. Review4 tests |
| 12 | `answers._m1_value_line` `HH_M1_OBS_MEASURED` / `HH_M1_OBS_ASSUMED` | `_newest(measured)` / `_newest(assumed)` | split by basis by construction | no | Review4 tests + `2c2811b` `_newest` test. The V31 test re-pins both lines |
| 13 | `household.staleness` → `DeviceFreshness.newest` → `HH_FRESH_DEVICE` / `HH_FRESH_DEVICE_ASSUMED` | max `observed_at` over the device's sources | `newest_basis`: MEASURED only if every source at that time is measured (HH-21d) | no | It is a FRESHNESS line. When the newest item is an assumption it says "newest item is the hub's assumption" (seen in the V31 probe). Existing tests: `test_di2_review1.py` (HH-21d), `test_di2_sweep3.py` |
| 14 | `household._kernel_placement` → `SourceFreshness.observed_at` → `HH_FRESH_SOURCE[_ASSUMED]` / `HH_FRESH_SOURCE_EXCLUDED[_ASSUMED]` | newest by `obs_id` **within one source** | one route = one basis (the `#assumed` route is its own source) | no | Existing tests: `test_di2_review1.py`, `test_di2_sweep3.py`, `postcode_golden.json` |
| 15 | `HH_FRESH_SOURCE_CLOCK`, `HH_ROOM_*`, `HH_CHG_*` times | `received_at` (GUPPI's receipt time) or the command time | not an observation time | no | — |
| 16 | `infer.py` L142 (M1 inference input) | `last_observed[0]` (value only) | no time rendered | no | M1 module, frozen and not changed on this branch |
| 17 | `src/guppi/everyday/engine.py` L259/277 | `last_observed` | not DI-2 (everyday engine, unchanged vs af93d98) | out of scope | Not shown in any DI-2 answer; untouched |
| 18 | kernel `project.py` `observed_window` | definition | n/a | n/a | Frozen kernel; kernel diff: none |

**Outcome:** two affected users, and both are callers of the one function `household._side_of_point` (rows 1 and 2). Both are
fixed by one change in `c29ced6`. Every other user has a test or an existing test that pins it. No spec or plan change was made.
explain.py is untouched.
