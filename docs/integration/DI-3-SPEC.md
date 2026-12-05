# DI-3 (offline observation tracking): build spec

**Status: proposed build spec, 2026-11-25 America/New_York, written by a GUPPI builder for GUPPI Lead during the owner's power run.
Not owner-adopted; not authorization for any real-world use.** Base: `bnjmnsmith6/guppi` `main` `2588fba` (spec PR);
the implementation PR builds on the DI-2 code at `agent/di2-spec` `990ebc8` (PR #39) and lands after #39.
Companion: [`DI-3-ADVERSARIAL-TEST-PLAN.md`](DI-3-ADVERSARIAL-TEST-PLAN.md) (pre-registered cases, acceptance criteria, mutations)
and the held-back case file `tests/device_intelligence/di3_heldback/cases.json` (sha256 in `cases.sha256`), committed before any DI-3 code.

**Authorization relied on.** The owner's DI-1 authorization (offline, simulated work only; recorded in `M1-AWARENESS-SPEC.md`) and the
owner's power-run instruction of 2026-11-25 relayed by GUPPI Lead ("hard stretch goals inside the current boundaries"). Nothing here
authorizes Home Assistant access, credentials, network access, devices, household data, enrollment, merges or approvals.

**Name.** "DI-3" collides with open owner decision **DI-3** in `DEVICE-INTELLIGENCE-PROPOSAL.md` section 12. This milestone does not
decide it. Case ids are `T3-*` and acceptance ids `DI3-AC*`.

## 0. Gap analysis (what DI-2 already covers, what remains)

The requested milestone: Home Assistant-style observation and device awareness on simulated snapshots that recognizes devices,
tracks state changes over a snapshot sequence, flags stale or conflicting reports, explains uncertainty plainly, keeps observation
apart from inference, and keeps a command apart from a verified physical outcome; acceptance case: a TCL Google TV Cast session
reporting `playing` is not independent proof the TV is powered on.

| Requirement | Already covered (where) | Remaining gap |
|---|---|---|
| Recognize devices, group entities | M1 `recognize.py`; DI-2 `household.registry` (STRONG / HINT / NONE, set-aside reasons), HH-1..10 | none; DI-3 reuses it |
| Flag stale reports | DI-2 `household.staleness`: the kernel's own verdict per source / entity / device at one `now` (HH-11..19) | **across a sequence**: nothing says that one source has stopped arriving while the other sources of the same device or resource keep arriving. M1's `GAP` flag only marks the one step where an entity first goes missing, and only against the step before |
| Flag conflicting reports | DI-2 `household.conflicts`, no winner (HH-20..25) | none |
| Track state changes over a sequence | M1 `timeline.timeline`; DI-2 `answers.changes` per room in `(since, now]` | per-source arrival history (above); DI-3 adds no second change tracker |
| Observation apart from inference | M1 P1; DI-2 tags and side basis (`MEASURED` / `ASSUMED`) | none; DI-3 keeps the same tags and basis rule |
| Command apart from a verified outcome | M1 P2 and DI-2 `HH_ROOM_COMMAND`: "a command was recorded ...; a command is not evidence of its result" | **what came after the command** is never examined. `VISION.md` section 8 ("Outcomes, not acknowledgments") says an outcome is observed only from evidence that does not derive from the command, "not the command's acknowledgment, and not a state the integration assumed or echoed", else "command issued, outcome unverified". Nothing classifies later evidence as derived (hub assumption, same device, media session) or separate |
| Cast `playing` is not proof of power | DI-2 principle 2: `is_on` with only a Cast session is "Not known" (HH-26..28); media changes carry `NOTE_MEDIA_NOT_POWER` | **independence**: nothing states, for a power answer, how many separate devices stand behind it and that a Cast session on the same device as a power report is not a second, independent confirmation |

**Conclusion.** DI-2 covers the single-horizon milestone. DI-3 adds the three adjacent offline gaps: (1) per-source arrival
tracking across a snapshot sequence ("silent while its siblings report"), (2) command follow-up classification under the VISION
rule, always ending "outcome unverified", and (3) a power-basis ledger that counts separate devices behind a power answer and never
counts a media session. It changes no M1, DI-2 or kernel behavior.

## 1. Principles (M1's and DI-2's principles carry over unchanged)

1. **A command is never an outcome.** Every command follow-up has `outcome = "UNVERIFIED"`, a constant. A snapshot's command event
   carries no requested state that GUPPI reads (service names are not parsed, M1 static guard), so GUPPI cannot even tell what success
   would look like. The strongest statement is "a separate device reported X after it; offline, this is not a verified physical
   outcome". No DI-3 text says "worked", "succeeded", "confirmed", "verified that", "turned on" or "turned off".
2. **Derived evidence is labeled as derived.** A later item is *separate* only when all of these hold: it is a measured report
   (kernel basis `measured`, so never an `#assumed` route), it is not a media session, its source's root was verified by recognition
   (`replay.verified_roots`), and that root differs from the commanded entity's device. Otherwise it is one of `HUB_ASSUMPTION`,
   `MEDIA_SESSION`, `ROOT_UNVERIFIED`, `DEVICE_UNKNOWN` or `SAME_DEVICE`, tested in that order (fix round 1, G3: the order the code
   uses; `SAME_DEVICE` needs a known commanded device, so `DEVICE_UNKNOWN` is decided first). The commanded entity's own report is
   never separate: an item from the commanded entity whose verified root differs from the commanded device is refused with
   `ValueError` (fix round 1, F6; replay's `DEVICE_MISMATCH` / `IDENTITY_CHANGED` skips make it unreachable today, so this is
   defense in depth).
3. **"After" is bounded by receipt, not only by the hub's clock.** An item is after a command only when its observed time is strictly
   later than the command's time *and* it was received no earlier than the snapshot that first carried the command. A hub that
   back-dates a command cannot turn an earlier report into a follow-up. A command whose time cannot be read has no follow-ups.
4. **Silence counts snapshots, never ages.** A source is `SILENT` when it reached the kernel in some accepted snapshot but not in the
   latest accepted one; DI-3 shows how many accepted snapshots since then did not carry it, and which other sources of the same
   resource did. It never compares a count or an age to a threshold, and it never changes or replaces the kernel's freshness verdict:
   the DI-2 verdict (`household.staleness`) is shown beside it, never combined. A refused snapshot is not counted as silence (nothing
   arrived), and is counted separately.
5. **A media session is never power evidence, and never a second device.** The power basis counts the distinct recognition-verified
   devices behind *measured, supporting* power observations only. Media-session observations of the same resource are listed as
   `NOT_COUNTED`, with their device, and never raise the count. Two power reports from one device are one device.
6. **No new authority, no winner, explicit `now`, deterministic** (DI-2 principles 4, 5, 7, 8 unchanged).
7. **Nothing after `now` counts** (fix round 1, F2). Every DI-3 answer is computed from the steps received at or before `now`: the
   longest prefix of `scene.steps` whose `received_at <= now`. Silence counts, refused counts, siblings, commands, follow-up items,
   kernel reads (`upto_seq` of that prefix), recognition (device names, verified roots) and the kernel verdict shown beside silence
   all come from that prefix, which DI-3 takes from DI-2's `household.upto` (one cut rule, in one place); DI-2's `household.point`
   then reads only up to the prefix's last step (DI-2 principle 7). **Early `now` (Ben, 2026-11-26):** DI-2 refuses a `now` before
   the first receipt with `household:NOW_BEFORE_FIRST`; DI-3 answers it as "nothing yet" and never builds an empty scene. (In DI-2 that refusal comes from its six
   now-reading functions; DI-2's `changes` is the one exception and answers "no change", DI-2 principle 7.) A `now`
   before the first step sees no step at all: `silence` gives every source `NEVER_REPORTED`, `power_basis` gives `NOT_CURRENT`
   and `followups` gives none. `tracking._upto` catches only its `household:NOW_BEFORE_FIRST` refusal (any other refusal is
   raised) and returns no cut, as it does for a scene with no steps; no empty scene is ever handed to DI-2.

## 2. Inputs

The DI-2 inputs only (spec DI-2 section 2): synthetic `guppi.sim-ha-snapshot/1` snapshots, the DI-2 governance manifest and layout
(`tests/device_intelligence/fixtures/di2/`, unchanged), M1 `Scene`. DI-3 adds no manifest. Test-local manifest variants are built in
test code (as DI-2's `manifest_with_assumed`). Every identifier is a placeholder.

## 3. Module layout

```
src/guppi/awareness/tracking.py   silence (per-source arrival across steps), command follow-ups, power basis; structured output
                                  and DI-3's own closed template table TRACK_TEMPLATES (text), frozen in fixtures/di3/TEMPLATES.json
```

Inside `guppi.awareness`, so M1's static guard, choke-point guard and gate guards cover it with no test edited. It reads the kernel
only through `timeline.observe`, `timeline.observation_details` and `replay.verified_roots`; it reuses DI-2's `household.staleness`
and `household.latest_step`, and M1's formatting helpers (`_q`, `_time`, `_value`, `_PROP`) by name. It never accesses `.project`,
`.explain`, `.events`, writes to the kernel, registers anything, reads the wall clock or opens a file. `explain.py`,
`fixtures/m1/TEMPLATES.json`, the `m1_answers.py` pin, `household.py`, `answers.py`, `fixtures/di2/TEMPLATES.json` and the kernel
are **not edited**.

## 4. Behavior

### 4.1 Source silence (`tracking.silence(scene, *, now)`)

For every routed source (one per route; an entity's measured and `#assumed` routes are separate sources):
- `last_step`: index of the last accepted step whose `ingested` contains the source; `None` if none.
- `verdict`: `REPORTING` (in the latest accepted step), `SILENT` (reported before, not in the latest accepted step) or `NEVER_REPORTED`.
- `silent_steps`: number of accepted steps after `last_step` (0 when `REPORTING`; for `NEVER_REPORTED`, every accepted step).
- `refused_steps`: refused steps after `last_step` (shown, never counted as silence).
- `siblings`: other sources feeding the same resource that were ingested in at least one accepted step after `last_step`, sorted,
  each with its basis (`MEASURED` / `ASSUMED`). A sibling that is only a hub assumption is named as such in text.
- `kernel_verdict`: DI-2's `household.staleness(prefix, now=now).sources[source].verdict` (the kernel's word, unchanged), where
  `prefix` is the scene bounded to `now` (principle 7). A routed source missing from it raises `ValueError` (fix round 1, F7: no
  silent fallback); with no step at or before `now` there is nothing to ask, and it is `NO_REPORT`.
- `basis`: `ASSUMED` for an `#assumed` route, else `MEASURED`.

No accepted step at or before `now`: every source is `NEVER_REPORTED` with `silent_steps = 0`.

### 4.2 Command follow-ups (`tracking.followups(scene, *, now)`)

One `Followup` per distinct `(target entity, command time text)` across accepted steps received at or before `now` (principle 7),
in order of first appearance:
- `entity_id`, `at` (parsed, timezone-aware; `None` when unreadable or naive), `first_step`, `device_id` (recognition's device for the
  entity in `first_step`; `None` when unknown or quarantined), `resources` (resources the commanded entity feeds through its routes).
- `evidence`, closed: `NOT_TRACKED` (the entity feeds no route), `TIME_UNKNOWN` (no readable time), `NONE_AFTER` (no item),
  `SEPARATE_DEVICE_AFTER`, `SEPARATE_NOT_COUNTED`, `DERIVED_ONLY`, decided in that order. **Counted separate item** (fix round 1,
  F1 / G1 / BH-C17): an item with `relation = SEPARATE_DEVICE` whose `placement` is `supporting` or `conflicting` (not excluded:
  never superseded, TTL-expired or otherwise set aside) and that is readable (a typed value, and the kernel reason is not
  `INVALID` / `LATEST_INVALID`). `SEPARATE_DEVICE_AFTER` needs at least one counted separate item; an excluded or unreadable report
  never produces it. `SEPARATE_NOT_COUNTED`: there are `SEPARATE_DEVICE` items but none is counted. `DERIVED_ONLY`: every item has
  another relation. Every item is still listed (its own line is unchanged: an unreadable one renders as unreadable); only the
  summary and `evidence` count.
- `items`: for every routed `(resource, property)` of every resource in `resources`, every observation from
  `timeline.observation_details` of the projection at `now` (supporting, conflicting and excluded) that is after the command
  (principle 3), each a `FollowupItem(target, source_id, entity_id, device_id, value, observed_at, basis, relation, placement, reason)`
  with `relation` per principle 2.
- `outcome`: always `"UNVERIFIED"`.

### 4.3 Power basis (`tracking.power_basis(scene, resource, *, now)`)

- No `power` property declared for the resource: `verdict = "NO_POWER_PROPERTY"`.
- Otherwise from the power projection at `now` over the steps received at or before `now` (principle 7; `timeline.observe` with
  that prefix's `upto_seq`) and its `observation_details`. No step at or before `now`: `NOT_CURRENT` with status `UNKNOWN`, no
  devices and no media:
  - `devices`: sorted distinct verified roots of supporting observations whose recorded basis is `measured` (a root that recognition
    did not verify counts as unverified and is not counted).
  - `verdict`: `SEPARATE_DEVICES` (`KNOWN` and two or more devices), `ONE_DEVICE` (`KNOWN` and exactly one), `UNVERIFIED_DEVICE`
    (`KNOWN`, no verified device), `ASSUMED_ONLY` (`ESTIMATED`), `NOT_CURRENT` (any other status, with the status named).
  - `media`: every `media_state` observation of the resource in its projection at `now` (supporting or conflicting), with value, source
    and device; each is `NOT_COUNTED`. `media_same_device` lists media devices that are also in `devices`.

### 4.4 Text (`tracking.silence_lines`, `followup_lines`, `power_lines`)

One closed table `TRACK_TEMPLATES` (tag, text), hand-frozen in `tests/device_intelligence/fixtures/di3/TEMPLATES.json` with its sha256
pinned in test code. Untrusted text (names, entity ids, device names) appears only JSON-quoted (`_q`); values only through `_value`.
Tags reuse DI-2's: `FRESHNESS`, `COMMAND_RECORDED`, `OBSERVED`, `ESTIMATED`, `UNKNOWN`, `NOTE`. A hub assumption is always `ESTIMATED`
and worded "the hub assumed"; only a measured report is `OBSERVED` or "reported". Every follow-up block ends with a line containing
"Outcome unverified". Every media session in a power-basis block has one line: `TR_PWR_MEDIA_SAME` when its device is also a counted power device,
else `TR_PWR_MEDIA` (fix round 1, G2: the IDs the code emits). The follow-up summary is `TR_FU_NONE`, `TR_FU_SEPARATE`,
`TR_FU_SEPARATE_NOT_COUNTED` or `TR_FU_DERIVED` per `evidence`. `TR_FU_SEPARATE_NOT_COUNTED` (new in fix round 1, tag `UNKNOWN`) reads
exactly: "Outcome unverified: a separate device sent something about {names} after it, but none of it is readable and current, as
listed above, so it is not counted as separate evidence." A kernel verdict with no word in the closed vocabulary raises
`ValueError` (F7), never a fallback word. Every silence line says that it counts
snapshots and names the kernel's own freshness verdict. **Every template is new user-facing wording and needs Ben's approval
(listed in the PR body, like HH-44).** None is added to an M1 or DI-2 file.

## 5. Kernel and authority check

- Kernel diff: none (`git diff 2588fba -- src/guppi/kernel` empty; ci-check "kernel diff: none").
- Authority: none. No DI-3 dataclass has a field named like `actionable`, `action`, `approve`, `grant`, `command`; nothing imports
  `guppi.everyday`, `guppi.eligibility` or the DI registrar; `di-enrollment-gate.json` untouched.
- M1 / DI-2 code: unchanged. New files only: `tracking.py`, `tests/device_intelligence/test_di3_*.py`, `di3_*.py` helpers,
  `fixtures/di3/`, `di3_heldback/`, `tools/di3_mutation_check.py`, docs.

## 6. Non-goals

No Home Assistant client, credentials, network, scanning, pairing, device command, household data or recordings; no enrollment;
no change to the requested-state model (GUPPI still does not parse service names); no thresholds, TTLs, calibration or probabilities;
no presence reasoning; no decision of proposal decision DI-3.

## 7. Known limitations (stated up front)

- **"Separate device" is the registry's word and the owner's routing.** Plug B is "separate" from TV A because the synthetic hub
  registry lists it as another device and the simulated owner routed it to TV A power. All of it arrives through one simulated hub
  export, so even `SEPARATE_DEVICE_AFTER` is not independent of the hub (DI-2's one-export note still applies).
- **Command times are the hub's claims.** Principle 3 stops back-dating across snapshots, not within one snapshot.
- **Silence is not failure.** A source may be silent because nothing changed and the hub does not re-send; DI-3 says "did not
  include it", never "failed" or "offline".
- **No requested state.** Because commands are not parsed, DI-3 cannot say whether a later report matches what was asked.
- **M1's `explain`, called directly, is not cut at `now`** (M1 is frozen). DI-3 never calls it, and DI-2 calls it only with a
  scene already cut at `now` (DI-2 principle 7). The earlier inherited limitation (DI-2's `household.point` reading steps after
  `now`) is fixed by DI-2's "Answers at now" rule (#44).
- All DI-2 limitations (section 7 of DI-2) carry forward; the held-back set is written by the implementing agent (not independent).

## 8. PR split

| PR | Branch | Base | Contents |
|---|---|---|---|
| PR-A (this) | `agent/di3-spec` | `main` | this spec, the adversarial test plan, the held-back cases file and its sha256 |
| PR-B | `agent/di3-impl` | `main` (built on `agent/di2-spec` `990ebc8` plus `main` and `agent/di3-spec` by merge; lands after #39 and PR-A) | `tracking.py`, red-first tests, fixtures, the held-back run, mutation tool, `DI-3-RESULTS.md` |

Both are drafts. Neither is merged or approved by an agent. This spec authorizes nothing live.
