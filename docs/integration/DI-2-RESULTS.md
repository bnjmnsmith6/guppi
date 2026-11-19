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
