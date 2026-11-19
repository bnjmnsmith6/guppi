# DI-2 (offline household awareness): results

**Status: results of a draft implementation, 2026-11-18 America/Chicago. Not owner-adopted; not reviewed by Bedrock yet; authorizes
nothing live.** Spec: [`DI-2-SPEC.md`](DI-2-SPEC.md). Plan: [`DI-2-ADVERSARIAL-TEST-PLAN.md`](DI-2-ADVERSARIAL-TEST-PLAN.md).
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

Runs 1 and 2 were made by the earlier worker; the tool then printed raw kill counts only, so run 2's unique figure is taken from
run 3, which ran the same production code and tests. All 21
catalogue mutants are killed in runs 2..4.

**Survivors at run 4 (30), not proven equivalent, so they stay counted as survivors:**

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
