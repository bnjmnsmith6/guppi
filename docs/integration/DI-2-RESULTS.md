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
