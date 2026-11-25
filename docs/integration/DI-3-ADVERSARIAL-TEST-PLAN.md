# DI-3 (offline observation tracking): adversarial test plan

**Status: pre-registered 2026-11-25 America/New_York, before any DI-3 code. Proposed; not owner-adopted; authorizes nothing live.**
Spec: [`DI-3-SPEC.md`](DI-3-SPEC.md). All cases run offline under the DI conftest's audit-hook guard, against synthetic fixtures only
(the DI-2 six-device household, `tests/device_intelligence/fixtures/di2/`, unchanged).

## 1. Ground rules

- Tests are committed **red first** (they fail against the PR-B base because `tracking.py` does not exist), then the code. Any test
  written after the code is labeled post-code in `DI-3-RESULTS.md`.
- New test files only (`tests/device_intelligence/test_di3_*.py`, `di3_*.py`, `fixtures/di3/`, `di3_heldback/`). No existing test is edited.
- Every text assertion goes through an oracle that reads the hand-frozen `fixtures/di3/TEMPLATES.json` (sha256 pinned in test code).
- A case that cannot be met as written is reported as a miss, never rewritten into a pass.

## 2. Cases

### 2.1 Silence (spec 4.1)

| ID | Setup | Required outcome |
|---|---|---|
| T3-1 | every routed entity reports in each of 3 snapshots | every source `REPORTING`, `silent_steps` 0, no silence line |
| T3-2 | `binary_sensor.tv_a_power` in snapshot 0 only; the Cast session and Plug B in snapshots 0..3 | TV A power source `SILENT`, `last_step` 0, `silent_steps` 3, siblings include the Cast and Plug B sources; the line names the kernel's own verdict |
| T3-3 | as T3-2 with snapshot 2 refused (bad format) | `silent_steps` 2, `refused_steps` 1 |
| T3-4 | `light.lamp_e` never present | `NEVER_REPORTED`, `silent_steps` = accepted step count |
| T3-5 | silent source whose last report is still inside its TTL at `now` | `SILENT` with `kernel_verdict` `CURRENT`; no line says "stale", "too old", "failed" or "offline" |
| T3-6 | test-local `#assumed` route for `light.lamp_c`: the measured route stops, the assumed route keeps arriving | measured source `SILENT`; sibling basis `ASSUMED`; the line calls the sibling the hub's assumption, never a report |
| T3-7 | every snapshot refused | every source `NEVER_REPORTED`, `silent_steps` 0, `refused_steps` = n |

### 2.2 Command follow-ups (spec 4.2)

| ID | Setup | Required outcome |
|---|---|---|
| T3-10 | command for `light.lamp_c`, nothing about Lamp C afterwards | `NONE_AFTER`; `outcome` `UNVERIFIED`; last line contains "Outcome unverified" |
| T3-11 | command for `light.lamp_c`, then the hub's `assumed_state` `on` (test-local `#assumed` route) | one `HUB_ASSUMPTION` item, tagged `ESTIMATED`, worded "the hub assumed"; `DERIVED_ONLY` |
| T3-12 | command for `light.lamp_c`, then a measured `light.lamp_c` `on` | `SAME_DEVICE`; `DERIVED_ONLY`; never "separate" |
| **T3-13 (acceptance)** | command for `media_player.tv_a` (TCL-style Cast TV), then Cast `playing` and `binary_sensor.tv_a_power` `on` (same registry device) | items `MEDIA_SESSION` and `SAME_DEVICE`; `DERIVED_ONLY`; no `SEPARATE_DEVICE`; outcome unverified |
| T3-14 | command for `media_player.tv_a`, then Plug B load `on` | `SEPARATE_DEVICE_AFTER`; `outcome` still `UNVERIFIED`; text says "not a verified physical outcome"; never "worked" / "confirmed" / "turned on" |
| T3-15 | Lamp C report observed t+5 in snapshot 0; snapshot 1 carries a command back-dated to t+0 | the snapshot-0 report is not an item (principle 3); `NONE_AFTER` |
| T3-16 | command with an unreadable time (`"not-a-time"`) | `TIME_UNKNOWN`, no items, outcome unverified |
| T3-17 | command for an entity no route feeds | `NOT_TRACKED` |
| T3-18 | report observed before the command time, in the same snapshot | not an item |
| T3-19 | the same command (target, time) in two snapshots | one follow-up, `first_step` the first |
| T3-20 | the commanded entity is quarantined (orphan device) in the snapshot carrying the command; later it reports normally | every item `DEVICE_UNKNOWN`; `DERIVED_ONLY` |

### 2.3 Power basis (spec 4.3)

| ID | Setup | Required outcome |
|---|---|---|
| **T3-30 (acceptance)** | Cast `playing` only | `NOT_CURRENT` (status unknown), `devices` empty, one media item `NOT_COUNTED`; `TR_PWR_MEDIA` present; no line says power is "on" |
| **T3-31 (acceptance)** | Cast `playing` and `binary_sensor.tv_a_power` `on` (one registry device) | `ONE_DEVICE`, `devices` = (`dev_tv_a`,), `media_same_device` = (`dev_tv_a`,); never two |
| T3-32 | TV A power `on` and Plug B load `on` | `SEPARATE_DEVICES`, 2; text says "one simulated hub export" |
| T3-33 | only the hub's assumption for TV A power (test-local `#assumed` route) | `ASSUMED_ONLY`; tagged `ESTIMATED`; no `OBSERVED` power line |
| T3-34 | Speaker D (no power property) playing | `NO_POWER_PROPERTY`; no media-based line |
| T3-35 | Cast `playing` and Plug B draw `0` W | `NOT_CURRENT`; media not counted |
| T3-36 | TV A power `off` stale, Cast `playing` fresh | `NOT_CURRENT` (stale); media not counted; no "on" |

### 2.4 Containment and text

| ID | Required outcome |
|---|---|
| T3-40 | `TRACK_TEMPLATES` equals the frozen table (sha256 pinned); every rendered line matches its template; no rendered text outside quotes contains "worked", "succeeded", "confirmed", "verified that", "turned on", "turned off", "is on", "is off", "failed", "offline" |
| T3-41 | no DI-3 dataclass field named like `actionable`, `action`, `approve`, `grant`, `command`; `tracking.py` imports nothing from `guppi.everyday`, `guppi.eligibility`, `guppi.device_intelligence` |
| T3-42 | determinism: same inputs give equal output twice; a naive `now` raises `ValueError` |
| T3-43 | kernel diff empty and `explain.py`, `answers.py`, `household.py` unchanged (ci-check and git diff in the results doc) |

## 3. Acceptance criteria (pre-registered)

- **DI3-AC1:** T3-1..7 pass. **DI3-AC2:** T3-10..20 pass. **DI3-AC3:** T3-30..36 pass (T3-13, T3-30, T3-31 are the Cast acceptance case).
- **DI3-AC4:** T3-40..43 pass. **DI3-AC5:** full offline suite green under `unshare -rn` with the venv; pyflakes, `agentops validate`,
  `ci-check` clean; kernel diff none.
- **DI3-AC6:** the held-back set (section 4) is translated and run once; every result reported; misses recorded, never repaired.
- **DI3-AC7:** mutation report over `tracking.py`: unique and raw counts; every survivor named with a reason.

## 4. Held-back set

`tests/device_intelligence/di3_heldback/cases.json` (10 cases, H3-01..10), written before any DI-3 code and committed in PR-A with its
sha256. PR-B translates them into `test_di3_heldback.py` in its red commit. **Limit:** same author as the implementation; a drift
check, not an independent test.

## 5. Mutation catalogue (each must turn a test red)

1. silence: count refused steps as silent. 2. silence: mark `SILENT` from the kernel's `STALE` verdict instead of arrival.
3. silence: drop the sibling list. 4. follow-ups: classify a hub assumption as `SAME_DEVICE` or `SEPARATE_DEVICE`.
5. follow-ups: let a media session be `SEPARATE_DEVICE`. 6. follow-ups: treat the same device as separate.
7. follow-ups: drop the receipt bound (principle 3). 8. follow-ups: set `outcome` from the evidence.
9. power: count media devices. 10. power: count assumed supporting observations. 11. power: count `?` roots.
12. text: drop "Outcome unverified" from a block.

PR-B adds `tools/di3_mutation_check.py` (pattern of `tools/di2_mutation_check.py`) and reports all mutants of `tracking.py`.

## 6. Fix round 1 (Bedrock review of f75af6d / 30969ba)

Red-first in PR-B unless marked post-code. Each maps to a Bedrock finding.

| ID | Finding | Case | Expected |
|---|---|---|---|
| D1-01 | F1, BH-C17 | the only later separate-device report is unreadable | its item line stays `TR_ITEM_UNREADABLE`; `evidence = SEPARATE_NOT_COUNTED`; summary `TR_FU_SEPARATE_NOT_COUNTED`, no "a separate device reported" |
| D1-02 | F1, G1 | the only later separate-device report is TTL-expired at `now` (excluded) | item listed (placement `excluded`); not `SEPARATE_DEVICE_AFTER`; no `TR_FU_SEPARATE` |
| D1-03 | F1 | one unreadable and one readable supporting separate report | `SEPARATE_DEVICE_AFTER` (one counted item is enough) |
| D1-04 | F1 | a superseded separate report (excluded, readable) plus its supporting replacement | only the supporting one counts; `SEPARATE_DEVICE_AFTER` |
| D1-10 | F2 | `now` earlier than the last snapshot | silence ignores the later snapshot (no `SILENT`, counts bounded); siblings bounded |
| D1-11 | F2 | a separate report received after `now` | not an item; `NONE_AFTER` |
| D1-12 | F2 | a command first recorded in a snapshot received after `now` | no follow-up |
| D1-13 | F2 | a power report received after `now` | not counted |
| D1-14 | F2 | `now` before the first snapshot | silence all `NEVER_REPORTED`, 0 accepted; no follow-ups; power `NOT_CURRENT` / `UNKNOWN` |
| D1-20 | G3 | `_relation` precedence | `ROOT_UNVERIFIED` before `DEVICE_UNKNOWN` before `SAME_DEVICE` |
| D1-21 | F6 | the commanded entity's own item on a different verified root | `ValueError`; another entity on that root is `SEPARATE_DEVICE` |
| D1-22 | F7 | a routed source missing from the kernel verdicts; a verdict with no word | `ValueError` each |
| D1-30 | O158 (post-code) | a follow-up item on `draw_w` | renders with "power draw" |
| D1-31 | O225 (post-code) | `TR_PWR_MEDIA` / `TR_PWR_MEDIA_SAME` value text | the quoted media value, never "unreadable" |
| D1-32 | O066 (post-code) | a measured route's silence | `basis == "MEASURED"` |
| D1-33 | O076 (post-code) | 2 accepted and 1 refused snapshot, a never-reported source | `TR_NEVER` `n = "2"` |
| D1-34 | O207 (post-code) | a media dispute (test-local manifest: Speaker D's media routed to TV A) | both conflicting media sessions listed, `NOT_COUNTED` |

New wording: `TR_FU_SEPARATE_NOT_COUNTED` (one new template; needs Ben's approval with the other 28).

