# DI-3 (offline observation tracking): results

**Status: implementation results, 2026-11-25 America/New_York, by a GUPPI builder. Proposed; not owner-adopted; not reviewed by
Bedrock yet. Authorizes nothing live.** Spec: [`DI-3-SPEC.md`](DI-3-SPEC.md). Plan: [`DI-3-ADVERSARIAL-TEST-PLAN.md`](DI-3-ADVERSARIAL-TEST-PLAN.md).

## 1. What was built

`src/guppi/awareness/tracking.py` (new file only): `silence` / `silence_lines` (spec 4.1), `followups` / `followup_lines` (4.2),
`power_basis` / `power_lines` (4.3), and DI-3's own closed template table `TRACK_TEMPLATES` (28 templates, frozen by hand in
`tests/device_intelligence/fixtures/di3/TEMPLATES.json`, sha256 pinned in `di3_text.py`). No M1, DI-2 or kernel file is edited.

## 2. Commits (branch `agent/di3-impl`)

| Commit | What |
|---|---|
| `f75af6d` | spec, plan, held-back cases + sha256 (also PR-A, `agent/di3-spec`) |
| `1ebb8a4`, `50b6c24` | merges: `main` `2588fba`, then `agent/di3-spec` into the branch built on `agent/di2-spec` `990ebc8` (#39) |
| `7a24670` | **red**: tests T3-1..43, held-back H3-01..10, frozen templates (no `tracking.py`) |
| `4984c3a` | **red**, still before code: `TR_FU_SEPARATE` reworded ("offline" is on the oracle's own forbidden list) |
| `16afde8` | **green**: `tracking.py`; T3-1 setup corrected post-code (see section 5) |
| `5885d05` | mutation tool `tools/di3_mutation_check.py` |
| `65705e7` | post-code fix (section 5) and post-code tests PC1..10 after mutation run 1 |

## 3. Runs (all under `unshare -rn`, `/tmp/guppi-tools-venv`, Python 3.13.5, pytest 9.1.1; TMPDIR/basetemp on `/dev/shm`)

| Run | Head | Result |
|---|---|---|
| Full suite, red | `4984c3a` | collection stops: 5 errors (`ImportError: cannot import name 'tracking'`), exit 2; with `--continue-on-collection-errors`: **3892 passed, 5 errors**, exit 1 |
| Full suite, green (pre-check) | `5885d05` | **3932 passed**, exit 0 |
| DI-3 tests | `65705e7` | 50 passed (40 pre-registered + 10 post-code) |
| Mutation run 1 | `5885d05` | 238 mutants: **188 killed, 50 survived (78.99%)**; catalogue 10/12 (C10, C11 survived) |
| Mutation run 2 | `65705e7` | 240 mutants: **228 killed, 12 survived (95.00%)**; catalogue **12/12**; 0 GLOBAL, 0 timeouts |

A kill counts only when pytest exits 1 with a real FAILED test. Final-head full-suite, pyflakes, `agentops validate`, `ci-check` and
kernel-diff results are in the PR body.

## 4. Acceptance (pre-registered criteria)

- DI3-AC1 (T3-1..7), DI3-AC2 (T3-10..20), DI3-AC3 (T3-30..36), DI3-AC4 (T3-40..42): pass. T3-43 (kernel / M1 / DI-2 files unchanged):
  `git diff origin/agent/di2-spec -- src/guppi/kernel src/guppi/awareness/explain.py src/guppi/awareness/answers.py src/guppi/awareness/household.py`
  is empty; ci-check reports the kernel diff.
- **Cast acceptance case (T3-13, T3-30, T3-31): met.** A Cast session `playing` after a TV command is `MEDIA_SESSION`, never
  separate evidence, and the follow-up ends "Outcome unverified". `power_basis` with only `playing` is `NOT_CURRENT` with zero devices
  and the session listed `NOT_COUNTED`; with `playing` plus the TV's own power sensor `on` it is `ONE_DEVICE` (`dev_tv_a`), never two,
  with `TR_PWR_MEDIA_SAME` ("comes from the same device as a power report, so it is not a second, independent confirmation").
  DI-2's `is_on` for the same scene still says "Not known ... probably "on", but nothing has confirmed it" (unchanged).
- DI3-AC6 held-back: H3-01..10 translated in the red commit (before code) and run: **10/10 passed** at `16afde8` and at `65705e7`.
  Same author; a drift check only.
- DI3-AC7: section 3 and 6.

## 5. Disclosures (changed after the code)

- **T3-1 setup corrected after the code** (`16afde8`): the first version used `fresh_all`'s default, which leaves
  `binary_sensor.tv_a_power` out, contrary to the plan's "every routed entity reports". The assertion is unchanged.
- **Real bug found by post-code work** (`65705e7`): a kernel-invalid value after a command (`LATEST_INVALID`, e.g. `"banana"` for a
  boolean) was rendered as 'reported "banana"'. Now any item excluded `INVALID` / `LATEST_INVALID` renders `TR_ITEM_UNREADABLE` (DI-2's
  rule: an unreadable value is never shown as a value). Pinned by PC10. Spec 4.4 should say so explicitly (follow-up doc fix).
- **Spec precision:** `power_basis.devices` is filled only when the power status is `KNOWN` (the dataclass comment says so; spec 4.3
  says "supporting observations"). Follow-up doc fix.
- Post-code tests `test_di3_postcode.py` (PC1..10): pin required behavior after mutation run 1; not independent. PC2 monkeypatches
  `tracking.verified_roots` because an unverified root is unreachable through replay today (it refuses `DEVICE_MISMATCH` entries).

## 6. Surviving mutants (run 2), each with a reason

| Mutant | Reason |
|---|---|
| O029 `step is not None and did is not None` → `or` (L162) | equivalent: `devices.get(None)` is `None` either way |
| O047 `after = -1` → `-2` | equivalent: step indices are ≥ 0 |
| O066 `"MEASURED"` (SourceSilence.basis) → `"MUTATED"` | fixture gap: text branches test only `== "ASSUMED"`; the structured label for measured routes is not asserted. **Closed in fix round 1 (D1-32, killed)** |
| O071 refused `s.index > after` → `>=` | equivalent: a refused step never has the index of an accepted step |
| O073 `"NO_REPORT"` fallback | unreachable: `household.staleness` covers every route |
| O076 accepted count `is None` → `is not None` | fixture gap: PC4's scene has 1 accepted and 1 refused step. **Closed in fix round 1 (D1-33, killed)** |
| O089 `"excluded"` word fallback | unreachable: every DI-2 verdict has a word |
| O158, O160 `_PROP.get(t[1], t[1])` default index | O160: equivalent (the default is used only for an unmapped property, which the vocabulary refuses). **O158: this reason was wrong** (Bedrock): O158 mutates the key index, not the default, and a follow-up item on `draw_w` then raises. A real test gap, closed in fix round 1 (D1-30, killed) |
| O173 `fu.entity_id or ""` → `and` | equivalent: `_q(None)` renders `""` as `_q("")` does |
| O207 media `"conflicting"` | fixture gap. "Cannot be built" was wrong (Bedrock): a test-local manifest routing Speaker D's media to TV A builds it. **Closed in fix round 1 (D1-34, killed)** |
| O225 media value `is not None` → `is None` | **This reason was wrong** (Bedrock): flipping it renders a valid media value as "unreadable" on the common path. A real test gap, closed in fix round 1 (D1-31, killed) |

## 7. Known limitations

Spec section 7 applies in full: "separate device" is the registry's word and the owner's routing, all through one simulated hub
export; command times are the hub's claims (receipt-bounded across snapshots only); silence is not failure; commands carry no requested
state, so DI-3 never says whether a later report matches what was asked; templates are not user-tested; synthetic registry only;
held-back cases by the same author. Nothing here is evidence about a real home, a real Home Assistant, Cast device or plug.

## 8. Fix round 1 (Bedrock review of `f75af6d` / `30969ba`: PASS WITH FIXES)

Bedrock memo `/workspace/pbca/guppi-di3/RND/di3-review.md` (sha256 af68f58a…). New commits only.

| Commit | What |
|---|---|
| `7448db3` (di3-spec) | spec and plan fixes: F1/G1/BH-C17 counted separate items, F2 principle 7 plus the inherited DI-2 limitation, G2, G3, F6, F7, plan section 6 |
| `c0eb5f1` | merge of `agent/di3-spec` `7448db3` |
| `6331b80` | post-code tests D1-30..34 (O158, O225, O066, O076, O207), passing on the unchanged `tracking.py`; run-2 mutants re-run by their original ids: **5/5 killed** |
| `3149a26` | **red**: D1-01..22, D1-40 and the frozen table with `TR_FU_SEPARATE_NOT_COUNTED` (pin `05158593…`). Full suite **13 failed, 3948 passed** |
| `0a57359` | **green**: the `tracking.py` fix. Full suite **3961 passed** |
| `2c43e16` | post-code D1-35, D1-36 for the two non-equivalent run-3 survivors (O042, O158), re-run: **2/2 killed** |

Finding → test:
- **F1, G1, BH-C17** (separate items): D1-01 (only later separate report unreadable: item line stays `TR_ITEM_UNREADABLE`, summary is `TR_FU_SEPARATE_NOT_COUNTED`, no "a separate device reported"), D1-02 (TTL-expired, excluded), D1-03 (one readable is enough), D1-04 (superseded vs its replacement), D1-36.
- **F2** (nothing after `now`): D1-10 (silence), D1-11 (follow-up items), D1-12 (commands), D1-13 (power), D1-14 (`now` before the first snapshot), D1-35 (receipt exactly at `now` counts). DI-2 `household.point` unchanged; the pattern is recorded as an inherited limitation (spec section 7).
- **G2**: spec 4.4 now names `TR_PWR_MEDIA_SAME`; pinned by T3-31 and D1-31.
- **G3**: spec P2 order now `ROOT_UNVERIFIED`, `DEVICE_UNKNOWN`, `SAME_DEVICE` (the code's); D1-20 pins it (red only by the new keyword signature).
- **F6**: D1-21. Scope: `_relation` raises when the item's entity is the commanded entity **and** its verified root differs from the commanded device (the only case that could become `SEPARATE_DEVICE`). The commanded entity's own report on its own device stays `SAME_DEVICE` (T3-12, T3-13), because raising there would refuse the core Cast acceptance case.
- **F7**: D1-22 (missing kernel verdict raises), D1-22b (a verdict with no word raises).

Mutation run 3 at `0a57359` (266 mutants; the file grew): **258 killed, 7 survived, 1 TIMEOUT**; catalogue 12/12. After `2c43e16`: **260/266 (97.74%)**.
Remaining: O029, O056, O080, O186, O197 are the run-2 equivalents O029, O047, O071, O160, O173 at their new lines (same reasons as section 6).
O043 (`k += 1` → `k += 0` in `_upto`) never terminates, so the 900 s timeout catches it; a hang is not a FAILED test, so it is not
counted as a kill. The run-2 fallback mutants O073 and O089 no longer exist (F7 replaced the fallbacks with raises).

New wording: **one** template, `TR_FU_SEPARATE_NOT_COUNTED`. The total needing Ben is now **29**.


## 9. Delta 2 (Bedrock followups-delta3 review, check 2 residual)

Residual (Bedrock): the private `tracking._upto` returned a 0-step cut that still held the whole kernel; fed into `answers.is_on` or
`answers.freshness_lines` it answered from snapshots received after `now`. No caller did this; DI-3 guarded its empty cut.

Fix (fail closed, no new template, wording or reason label; M1 freeze, kernel and DI-2 untouched):
- `_upto` returns `None` when no step was received at or before `now`; an empty cut is never built. Each DI-3 caller answers
  "nothing yet" itself (`silence` uses no steps and no kernel verdict, `followups` returns `()`, `power_basis` returns `NOT_CURRENT`),
  and no DI-3 function hands DI-2 a step-less scene.
- `_upto` walks the steps with a bounded `for` loop (same prefix); the run-3 O043 hang mutant, which could only TIMEOUT, is gone.

Red then green: `test_di3_delta2.py`, 27 tests. At `460cc02` 8 fail (D2-01 ×3: a cut exists; D2-02, D2-03: `is_on` and
`freshness_lines` answer from it; D2-04 ×3: `followups` passes the empty cut to `household.roots_of` and `verified_roots`) and 19
pass (D2-05 prefix, D2-06 pinned early answers, D2-10..15 Cast "playing" at early, before-first-receipt and exact-receipt times:
never power evidence, never a device, never listed before its receipt). After the fix all 27 pass.

Identity check (not a test): every public DI-3 answer (`silence`, `silence_lines`, `followups`, `followup_lines`, `power_basis`,
`power_lines` for every resource) over 4 scenes × 16 `now` values, 768 answers, is byte-identical at `460cc02` and at this head.

Mutation run 4 (the tool now also runs `test_di3_delta2.py`): **268/273 killed (98.17%)**, catalogue 12/12, 0 TIMEOUT. Every
mutant on the changed lines is killed. The 5 survivors are the run-3 equivalents at their new lines (section 6): O029 (O029),
O058 (O047), O082 (O071), O191 (O160), O203 (O173).

## 10. Delta 3 (Bedrock di3-delta2 review: PASS, should-fix S1, S2)

- **S1:** `power_lines` no longer rebinds to the full scene when there is no cut. It takes the name from `scene.names` only and,
  with no cut, returns the same `TR_PWR_NOT_CURRENT` line without holding any scene. `silence_lines` names siblings from the cut.
  New contract (D3-01): no DI-3 helper (`_name`, `_device`, `_entity_of`, `_item_line`) and no DI-2 function DI-3 calls
  (`roots_of`, `point`, `staleness`, `latest_step`, `conflicts`, `verified_roots`) receives a scene holding a step received after
  `now`. Only exemption: `household.resources` in the unknown-resource check, which must work before any receipt and reads only
  specs and routes. D3-02 replaces post-`now` steps with poison steps (only `received_at` readable); every answer is unchanged.
- **S2:** `_upto(scene: Scene, now) -> Scene | None`.
- D2-04 is a **contract breach** test, not a leak test: what it caught (`roots_of`, `verified_roots` on the empty cut) read nothing
  from after `now`.
- **O135 (run 4):** already killed by the visible D1-37. The tool runs pytest with `-x` and the held-back set ran before D1-37, so
  the log named the held-back test. The held-back set now runs last; in run 5 no kill is credited to it.

Red then green: `test_di3_delta3.py`, 15 tests. At `42cfcbf` 5 fail (D3-01 at the 5 times where a later step exists:
`power_lines` → `_name` and `silence_lines` → `_entity_of` get the full scene), 10 pass. After the change all 15 pass.

Identity check (not a test), grid extended with a scene with no steps and an unknown resource for every function: 1120 answers
over 5 scenes × 16 `now` values (160 of them the `household:RESOURCE_UNKNOWN` refusal), byte-identical at `460cc02`, `42cfcbf` and
this head.

Mutation run 5: **270/275 killed (98.18%)**, catalogue 12/12, 0 TIMEOUT, every changed-line mutant killed, no kill credited to the
held-back set. Survivors: the same 5 equivalents (O029, O058, O082, O192, O204; section 6).
