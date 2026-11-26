# DI-2 (offline household awareness): build spec

**Status: proposed build spec, 2026-11-18 America/Chicago, written by the engineering lead (GUPPI Lead) for the overnight push.
Not owner-adopted; not authorization for any real-world use.** Base: `bnjmnsmith6/guppi` `main` `4b39b35`.
(The PR base is `main` `af93d98`; every kernel and M1 file is byte-identical at both commits, so either diff below must be empty.
Amended after Bedrock review, A-S4.)
Companion: [`DI-2-ADVERSARIAL-TEST-PLAN.md`](DI-2-ADVERSARIAL-TEST-PLAN.md) (pre-registered cases, acceptance criteria, mutations).

**Name.** "DI-2" collides with open owner decision **DI-2** in `DEVICE-INTELLIGENCE-PROPOSAL.md` section 12 ("first inventory source").
This milestone does **not** decide that question: it uses synthetic snapshots only, as M1 did. Case ids here are `HH-*` (household)
and `DI2-AC*`, so they cannot be confused with the proposal's decision ids or with M1's `M1-ADV-*` / `TCL-*`.

**Authorization relied on.** The owner's DI-1 authorization (2026-11-17 16:21 CT, "You decide. You know the end goal. Work with bedrock
and horizon and just BUILD!", recorded in `M1-AWARENESS-SPEC.md`) covers offline, simulated work only, and the overnight instruction
relayed by the lead asks for DI-2 as draft PRs. Nothing here authorizes Home Assistant access, credentials, network access, devices,
household data, enrollment, merges or approvals.

## 0. What DI-2 adds, in one paragraph

M1 answers questions about **one resource at a time** (the TV, the lamp). DI-2 answers questions about **a simulated household of
several devices in several rooms**: which entities belong to which device and how sure that grouping is; where sources disagree;
which sources and devices are out of date; and two plain-language questions, "is the TV on?" and "what changed in the living room?".
It builds only on M1's existing layers (snapshot, recognition, replay, the `timeline.observe` choke point, inference and explanation)
and on the frozen evidence kernel through its public observation API. It adds **no** kernel change, **no** authority or control
semantics, **no** command path and **no** new kernel writer.

## 1. Principles (testable; M1's six principles carry over unchanged)

1. **Observation is not inference** (M1 P1). Every DI-2 line is tagged `OBSERVED`, `INFERRED`, `UNKNOWN`, `CONFLICT`, `NOTE`,
   `REGISTRY`, `FRESHNESS`, `COMMAND_RECORDED`, `ESTIMATED` or `ANSWER`. An inferred side of a conflict is never shown as an observed side.
   **An `#assumed` side is never observed** (added after Bedrock review, A-BL1): a value that reached GUPPI through an entity's
   `#assumed` route (HA `assumed_state`, for example the hub's own guess after a command) is the hub's assumption, not a measurement.
   Wherever it appears (a conflict side, a freshness line, a change, a short answer) it is tagged `ESTIMATED`, worded "the hub
   assumes", and never tagged `OBSERVED` or worded "Observed" / "reported", even when it disagrees with a measured report.
   This holds after the assumption goes stale too (added after Bedrock re-check 2, R2-A1): a `STALE` projection whose last value
   came from an `#assumed` route is still the hub's assumption, never an old observation.
   The same holds for the short answer and the "what changed" lines (added after Bedrock re-check 3, R3-A1): a stale assumption is
   "not known now; the hub last assumed ...", a change whose before value was an assumption says "the hub assumed X", and a
   conflict head, a room heading or a note about an assumption names it as the hub's assumption. Each such line takes its basis
   from the same rule as a conflict side (section 4.3 "Side basis") and fails closed to `ASSUMED`; section 4.4 lists the variants.
   It holds for M1's own value lines inside an `is_on` answer too (added after Bedrock re-check 4, R4-A1, decision D-DI2-5): when
   the value behind M1's `STALE`, `OBS_REPORTED`, `OBS_AGREE`, `OBS_SAME_DEVICE` or `OBS_MEDIA` line is not (only) measured, DI-2
   replaces that line with its own lines (section 4.4, "the one exception to verbatim"), so no line of the answer, DI-2's or M1's,
   tags an assumed value `OBSERVED`, counts an assumption as a reporting source, or gives an assumption's time as an observation
   time. The M1 lines DI-2 still shows verbatim and that can mention an assumption (section 7) show no value and are not tagged
   `OBSERVED`; they are named wording limitations, not observations.
   The device freshness line names a "newest report" only when the newest item really is a measured report; when the newest item
   is a hub assumption it says the newest item is the hub's assumption, tagged `ESTIMATED`, and never calls that assumption a report.
2. **Playing is never proof the TV is on.** A media session (`media_state`) never yields a power answer. "Is the TV on?" with only a
   Cast session gives a short answer that starts "Not known" and a labeled suggestion. A media-state change in "what changed" is
   described as a change in the media session, never as the TV turning on or off.
3. **Grouping is the registry's word, never a name and never an inference.** Entities are grouped under one device only when the
   snapshot's hub registry lists them under that device and M1 recognition does not quarantine them. Confidence is a closed, ordinal
   label with its basis, never a number (M1 non-goal: no probabilistic confidence).
4. **No winner.** A conflict lists every side and never chooses one, in structured output and in text.
5. **The kernel is the only judge of freshness.** DI-2 computes no TTL, window or age threshold. Per-source staleness is the kernel's
   own verdict on that source's latest observation (`supporting`, `conflicting`, or `excluded` with `TTL_EXPIRED`,
   `FRESHNESS_UNCERTAIN`, `SUPERSEDED`, ...). Ages are displayed, never compared to anything.
6. **Rooms are reviewed configuration, never device data.** A resource's room comes from a household layout supplied by the
   (simulated) owner. HA `area` / `suggested_area` or any name text in a snapshot is never a room.
7. **Explicit `now`; deterministic.** Every query takes a timezone-aware `now`. Same inputs, same output, byte for byte.
   **Answers at now** (added after the DI-3 review, Bedrock F2, which found DI-3 inherited the gap from DI-2): every DI-2 answer at
   `now` is the answer of the scene as it stood at `now`: the longest run of replay steps, in arrival order, received at or before
   `now` (`household.upto`). A receipt exactly at `now` counts; one received a microsecond later does not, nor does anything after it
   (a later snapshot, its observations, a later refusal). Arrival order, not the receipt stamp: a step refused as `BACKWARDS` stays
   after the later snapshot it followed. A `now` at or after the last receipt reads exactly what it read before (the scene is not
   cut). A `now` before the first receipt of a scene that has receipts is refused with `ValueError("household:NOW_BEFORE_FIRST")` by
   every function that reads the kernel at `now` (`point`, `staleness`, `conflicts`, `is_on`, `freshness_lines`, `conflict_lines`), and
   `household.upto` itself refuses that `now` with the same error, so its result is never an empty scene that reads as one with no
   receipts (Bedrock follow-ups delta 2, SF1):
   the kernel's horizon before the first step is not recorded on any step, and M1's `explain` reads every observation when given
   no step, so that answer cannot be bounded without changing M1. It fails closed rather than reading later data. `changes` answers
   it, catching that refusal explicitly (nothing had arrived, so there is no change). A scene with no receipts at all is answered as before. **Early-now split (Ben, 2026-11-26):** DI-2 refuses a `now` before the first receipt with
   `household:NOW_BEFORE_FIRST`; DI-3 answers it as "nothing yet" and never builds an empty scene (DI-3 principle 7). In DI-2, the six functions that read the kernel at `now`
   refuse it: `household.point`, `household.staleness`, `household.conflicts`, `answers.is_on`, `answers.freshness_lines` and
   `answers.conflict_lines`. The one explicit exception is `answers.changes`: it answers "no change" (nothing had arrived),
   catching only that exact `household:NOW_BEFORE_FIRST` refusal from `household.upto` and raising any other. DI-3's
   `tracking._upto` calls `household.upto` and catches only that refusal.
8. **Unknown stays unknown.** Missing, unavailable, gap, set aside or no mapped source is never "off" and never "nothing changed".

## 2. Inputs (all synthetic)

| Input | Where it comes from | Trust |
|---|---|---|
| Snapshots (`guppi.sim-ha-snapshot/1`, `synthetic: true`) | test fixtures under `tests/device_intelligence/fixtures/di2/` | untrusted device data (M1 rules) |
| Governance manifest | `fixtures/di2/governance.json`, built with the existing `m1_world.build` (test harness; unchanged) | simulated owner; every source `simulated_owner: true`, `di_enrolled: false` |
| Household layout | `fixtures/di2/layout.json`: `{"rooms": {"<resource id>": "<room label>"}}` | simulated owner; reviewed configuration |
| Inference links | `infer.Link` (M1), checked with `infer.check_links` | reviewed configuration |
| M1 `Scene` | `explain.Scene(kernel, names, routes, links, steps, specs)` | as in M1 |

**Synthetic household (placeholders only; no real id, no real network data, nothing from the R0 trial or the withheld R0 pack):**

| Device (registry id) | Room (layout) | Entities | Feeds (resource / property) |
|---|---|---|---|
| `dev_tv_a` "TV A" (Cast UUID `...00aa`, MAC `02:00:00:00:00:0a`) | living room | `media_player.tv_a`, `binary_sensor.tv_a_power` | `tv_a/media_state`, `tv_a/power` (`requires_corroboration`) |
| `dev_plug_b` "Plug B" (plug id, MAC `...0b`) | living room | `binary_sensor.plug_b_load`, `sensor.plug_b_power` | `tv_a/power`, `tv_a/draw_w` |
| `dev_lamp_c` "Lamp C" | living room | `light.lamp_c` (measured + `#assumed`) | `lamp_c/power` |
| `dev_spk_d` "Speaker D" (Cast UUID `...00dd`) | kitchen | `media_player.spk_d` | `spk_d/media_state` |
| `dev_lamp_e` "Lamp E" | bedroom | `light.lamp_e` | `lamp_e/power` |
| `dev_switch_f` "Switch F" | bedroom | `binary_sensor.switch_f_load` | `lamp_e/power` (second device; makes a two-device dispute possible) |
| discovered flow `flow_r1` (unpaired remote integration, same MAC and model as TV A) | n/a | none | none |

The household reuses M1's placeholder scheme (`02:00:00:00:00:xx` locally administered MACs, all-zero UUIDs) and M1's TV A / Plug B /
Lamp C shapes, so M1's anchor behavior carries over. Room labels ("living room", "kitchen", "bedroom") are generic placeholders already
used in `docs/VISION.md`; they describe no real home.

## 3. Module layout

```
src/guppi/awareness/household.py   registry + grouping confidence, per-source / per-device staleness, conflicts (structured, no text)
src/guppi/awareness/answers.py     closed templates: "is it on?", "what changed in <room>?", conflict / staleness / registry lines
src/guppi/awareness/timeline.py    ONE additive read helper, observation_details(kernel, point) (section 4.2); nothing else changes
```

Why inside `guppi.awareness`: `test_m1_static_guard.py` fails any other `src/` layer that imports `guppi.awareness`, so a separate
package would need a guard edit. Inside `awareness`, both new files fall under M1's static guard, choke-point guard
(`test_m1_choke_point_v2.py`) and gate guards (`test_m1_blockers.py`) automatically, with no test edited.

**Consequences, stated so a reviewer can check them:**
- `household.py` and `answers.py` never access `.project`, `.explain`, `.events`, `.project_all`, `.actionable` or `kernel_actionable`.
  Projections come only from `timeline.observe`, per-observation details only from `timeline.observation_details`, the M1
  explanation only from `explain.explain` imported **by name** (`from .explain import explain as m1_explain`). Importing M1's
  renderer by name is not a kernel read; it is disclosed here because a guard that matches the attribute name `.explain` would
  otherwise be the reason for the import style. `answers.py` also imports M1's formatting helpers (`exact_number`, and the
  private `_q`, `_time`, `_age`, `_value`) by name, so times, ages, numbers and quoted values read exactly as in M1. This couples DI-2
  to M1's private helpers; it is chosen over a second copy that could drift.
- No new entry in `di-enrollment-gate.json` `raw_read_allow`: DI-2 adds no raw read. `observation_details` reads `kernel.explain`,
  which the gate's raw-read fingerprint does not count, and lives in `timeline.py`, which the choke-point guard already allows.
- `replay.py` stays the only kernel writer; DI-2 never calls `ingest`, `register_*`, `propose_mapping`, `approve_mapping`,
  `revoke_mapping` or `reinterpret` (static guard), and never builds a kernel.
- No service-name strings, no network, process, file, pickle, yaml, importlib, eval/exec/open (static guard).
- `explain.py`, `infer.py`, `recognize.py`, `replay.py`, `snapshot.py` and the frozen `fixtures/m1/TEMPLATES.json` are **not edited**.

## 4. Behavior

Template names in this spec drop the code's `HH_` prefix: `SHORT_STALE` is `answers.TEMPLATES["HH_SHORT_STALE"]`. M1's own names (for example `OBS_REPORTED`) are M1 `TEMPLATES.json` keys.

### 4.1 Device registry and grouping confidence (`household.registry`)

Input: the latest accepted replay step's `Recognition`, the routes, and the layout. A layout naming a resource the scene does not
declare, or a room label that is not a non-empty string of at most 64 characters, is refused: `ValueError("household:LAYOUT_INVALID")`. Output: `Registry(devices, set_aside, notes)`.

- One `DeviceEntry` per registry device: device id, quoted display name, room(s) of the resources its routed sources feed, the
  entities listed under it, each entity's `Grouping`, the resources it feeds (from routes), and DI pair links.
- `Grouping(level, basis)`, closed values:

| Level | Basis code | When | Effect |
|---|---|---|---|
| `STRONG` | `REGISTRY_LISTED` | the hub registry lists the entity under this device, the device has a strong identifier, recognition does not quarantine it | grouped under the device |
| `HINT` | `SHARES_IDENTIFIER_WITH_DISCOVERED` | DI pair `SAME_ROOT_ONLY` (or `CORROBORATED`) between the device and a discovered, unpaired flow | shown beside the device in `DeviceEntry.hints`; never grouped; adds no evidence and no inference strength (TCL-2) |
| `NONE` | `NAME_ONLY` | DI `AMBIGUOUS` (shared name only) between two records | not grouped; both shown separately |
| `NONE` | M1 quarantine reason (`DEVICE_CONFLICT`, `ORPHAN`, `UNLISTED`, `NO_STRONG_IDENTITY`, `IDENTITY_SHARED`, `IDENTITY_CHANGED`) | recognition quarantined the entity | listed under `set_aside` with the reason; feeds nothing |

- "Several entities are one device" means exactly: `STRONG` entities under one registry device. It never means "fed the same
  resource": Plug B feeds the TV's power and draw but is a **different device**, and the registry says so ("declared by the simulated
  owner to feed TV A power; not verified").
- `STRONG` is the hub registry's claim, read through one export. Text says "listed together by the hub's device registry", never
  "confirmed" or "verified".
- **HINT form (the contract; added after Bedrock review, A-S2).** A hint is not an entity, so it is never in `DeviceEntry.entities`.
  `DeviceEntry.hints` is a tuple of `Hint(record_id, link, grouping)`, one per discovered unpaired record, where `link` is the DI
  pair status (`SAME_ROOT_ONLY` or `CORROBORATED`) and `grouping` is always `Grouping("HINT", "SHARES_IDENTIFIER_WITH_DISCOVERED")`.
  In text, the shared identifier is a `REGISTRY` fact ("shares a strong identifier with an unpaired discovered integration; it is not
  grouped and adds no evidence"); "probably the same device" is an inference, so it is a separate line tagged `INFERRED`, worded
  "suggests ... probably ...; not confirmed", and never tagged `REGISTRY`.

### 4.2 Per-source and per-device staleness (`household.staleness`)

For every routed source and its target, at `now`, with `upto_seq` of the last replay step received at or before `now` (principle 7,
"Answers at now"):

1. `p = timeline.observe(kernel, *target, now=now, roots=..., upto_seq=..., steps=...)`.
2. `details = timeline.observation_details(kernel, p)`: for every observation id in `p.supporting`, `p.conflicting` and
   `p.excluded`, the source id, the observed value and the observed time, as recorded by the kernel. **This is the one change to M1
   code**: an additive read helper in the choke-point module, in the same style as `observation_reasons`.
3. The source's verdict comes from the kernel's placement of that source's observations in `p`: `CURRENT` if any of them is in
   `supporting`; otherwise `DISPUTED` if any is in `conflicting`; otherwise the exclusion reason of its newest observation (highest
   observation id). (The newest id alone would misread an out-of-order arrival: an older report arriving late is `SUPERSEDED` while the
   source's newer report still supports the answer.)

| Kernel placement | Verdict |
|---|---|
| any in `supporting` | `CURRENT` |
| none supporting, any in `conflicting` | `DISPUTED` |
| `excluded` with `TTL_EXPIRED` | `STALE` |
| `excluded` with `FRESHNESS_UNCERTAIN` | `FRESHNESS_UNCERTAIN` |
| `excluded` with `SUPERSEDED` | `SUPERSEDED` |
| `excluded` with `INVALID` / `LATEST_INVALID` | `UNREADABLE` |
| `excluded` with any other reason | `EXCLUDED` with the kernel reason |
| no observation of this source in `p` | `NO_REPORT` |
| in the latest accepted step, recognition quarantined the source's entity, or the route's device differs from the device recognition found | `SET_ASIDE` with M1's reason (takes precedence over the kernel placement) |

   A `SET_ASIDE` source keeps its kernel placement as `kernel_verdict`. When that is `CURRENT`, an earlier report received before the
   entity was set aside still counts in the kernel's answer, and the staleness output says so (`FRESH_HELD`, or
   `FRESH_HELD_ASSUMED` for an `#assumed` source, section 4.4); DI-2 does not hide it.

   Awareness flags from the latest accepted step (`GAP`, `DROPPED`, `REPORT_REPEATED_UNCHANGED`) are attached to the source's entity.
   `CURRENT` with `REPORT_REPEATED_UNCHANGED` is still `CURRENT` only if the kernel says so; the flag is shown beside it.

4. **Per entity, then per device.** An entity with a measured and an `#assumed` route is one entity: its verdict is `CURRENT` if any
   of its sources is, otherwise the verdict of a source that reported (`NO_REPORT` only if none did). Per device, over its routed
   entities: `CURRENT` only when every entity is `CURRENT`; `PARTLY_CURRENT` when some are; `NOT_CURRENT` when none are but at least one
   reported or was set aside; `NO_REPORTS` when none ever reported. The device line names every non-current source and
   the newest observed time among its sources (displayed, never compared to a threshold). It names that time as a "newest
   report" (template `FRESH_DEVICE`, tagged `FRESHNESS`) only when every source at that newest time is a measured report.
   When the newest item is a hub assumption (any source at that time is not `MEASURED`, including an `#assumed` route), the
   line says the newest item is the hub's assumption (template `FRESH_DEVICE_ASSUMED`, tagged `ESTIMATED`). An assumption
   is never called a report.

   **Route shapes and the "no report yet" line** (after Bedrock follow-ups delta 1). The manifest check (`check_manifest`, in the
   frozen M1 harness) lets one entity's measured and `#assumed` routes name different targets or different devices. An entity with
   no report at all gets exactly one `FRESH_SOURCE_NONE` line, the one of its smallest source id: its measured route when it has one (`#assumed`
   sorts after it), otherwise its `#assumed` route (an entity may have only that one), under that route's device and target; with a device filter it appears only when that device is asked
   for. It is never repeated under the device of the entity's other route.

### 4.3 Conflicts (`household.conflicts`)

Scans every resource in the layout at `now`. Each `Conflict(kind, subject, observed, inferred)`, no `winner` field anywhere:

| Kind | Source of truth | Observed sides | Inferred sides |
|---|---|---|---|
| `SOURCES_DISAGREE` | kernel `DISPUTED` for the subject | one side per conflicting / supporting observation: entity, source, value, time and basis (from `observation_details`) | none |
| `READING_VS_SUGGESTION` | M1 `R-CROSSCHECK` with `INFERENCE_DISAGREES_WITH_*` | the subject's own point (status and value) | each disagreeing inference: rule id, proposition, basis |
| `SUGGESTIONS_DISAGREE` | M1 `R-CROSSCHECK` with `INFERENCES_DISAGREE` (e.g. Cast `playing` while the plug draws 0 W) | the basis points of each inference (e.g. media state `playing`; draw `0` W), as observed values | each inference |
| `IDENTITY` | recognition: two registry devices share a strong identifier (`IDENTITY_SHARED`) | none (the two device ids are the conflict's `devices`; their entities are set aside) | none |

Inferences come from `infer.infer` over points from `timeline.observe`, exactly as `explain.explain` computes them (the same links,
the same carried uncertainties, including `UNRECOGNIZED` from `observation_reasons`). Strength never combines (M1 D8). A conflict's
text names the observed sides first, then the inferred sides, each tagged `INFERRED` and worded "suggests".

**Side basis (added after Bedrock review, A-BL1).** Every non-inferred side (`ObservedSide`) carries `basis`, closed values
`MEASURED` and `ASSUMED`. For a report side it is the basis the kernel recorded for that observation (`measured` / `estimated`,
which is an `#assumed` route); for a projection side it is the recorded basis of the observation behind its value (amended after
Bedrock re-check 2, R2-A1, so it agrees with principle 1):
- `KNOWN` / `ESTIMATED`: the kernel's status states it (`ESTIMATED` only when every supporting observation is estimated), so `ESTIMATED`
  gives `ASSUMED` and `KNOWN` gives `MEASURED`.
- `STALE`: the observation(s) behind `last_observed`, i.e. every excluded observation with that value and that observed time. The side
  is `MEASURED` only when there is at least one and every one of them is a measured report; otherwise `ASSUMED`. So a stale hub
  assumption is `ASSUMED`, and a measured report and an assumption tied at the same time fail closed to `ASSUMED` (as in 4.2).
- `DISPUTED` (added after Bedrock re-check 3, wording sweep): `MEASURED` only when there is at least one contender (supporting or
  conflicting observation) and every contender is a measured report; otherwise `ASSUMED`. The side has no value; it is rendered
  `SIDE_POINT_DISPUTED` ("Observed: the sources ... disagree", `OBSERVED`) only when `MEASURED`, and otherwise
  `SIDE_POINT_DISPUTED_ASSUMED` (`ESTIMATED`, "the sources ..., including the hub's assumption (not measured), disagree").
- anything else, or a basis that cannot be found: `ASSUMED` (fails closed; such a side has no value and is rendered by its status).

A `MEASURED` side is tagged `OBSERVED` ("Observed:
... reported ..."). An `ASSUMED` side is tagged `ESTIMATED` and worded "the hub assumes ...; not measured"; it is never tagged
`OBSERVED`. A side whose value the kernel could not type is shown as unreadable (tagged `UNKNOWN`), never as a value. A command
recorded before the assumption changes none of this (M1 P2: a command is not evidence of its result). Freshness lines for an entity
with both a measured and an `#assumed` route name which route each line is about, so no two freshness lines are identical.
The device freshness line follows section 4.2: it never calls a hub assumption a "newest report".

**Conflict heads (added after Bedrock re-check 3, wording sweep).** `CONF_SOURCES` ("sources report different values") is
used only when no side carries an assumption; otherwise `CONF_SOURCES_ASSUMED` ("the values GUPPI has, including the hub's
assumption (not measured), differ"). `CONF_READING` ("a reading and a suggestion") is used only when the point side does not carry
an assumption; otherwise `CONF_READING_ASSUMED` ("the hub's assumption (not measured) and a suggestion"). `CONF_SUGGESTIONS`
("suggestions from different readings") has no assumed form because M1 inferences read only `KNOWN` points, whose basis is
`MEASURED` (section 4.4 note). "Carries an assumption" is defined in section 4.4.

**Completeness.** A `SOURCES_DISAGREE` conflict lists every observation the kernel did not exclude (today the kernel places every
contender of a dispute as `conflicting`; a side it placed `supporting` is listed too). A cross-check carrying both
`INFERENCES_DISAGREE` and an `INFERENCE_DISAGREES_WITH_*` assumption yields both conflicts.

**Type of a side's value (added after Bedrock hidden set C S3).** `ObservedSide.value` is the kernel's typed canonical value, never
display text: for a `SOURCES_DISAGREE` side it is the observation's recorded value as `timeline.observation_details` decodes it
(kernel `contract.dec_value`), so it is a `fractions.Fraction` for a `number` property, a `bool` for a `boolean` property and a `str`
for an `enum` property; it is `None` when the kernel could not type the value (rendered as unreadable, tagged `UNKNOWN`, never as a
value). A projection side carries the projection's own value (`estimate`, or `last_observed[0]` for `STALE`), of the same kinds, and
`None` for `DISPUTED`. Text is made only when a line is rendered, with M1's `_value` / `exact_number`.

### 4.4 Plain-language answers (`answers.py`)

All text comes from one closed template table, `answers.TEMPLATES`, frozen by hand in `tests/device_intelligence/fixtures/di2/TEMPLATES.json`
with its sha256 pinned in the test code (M1 must-fix 6 pattern). Untrusted or configured text (names, room labels, entity ids)
appears only JSON-quoted through `recognize.display`. Vocabulary slots come from a closed `VOCAB`.

**"Is <resource> on?"** `answers.is_on(scene, layout, resource, *, now)` returns `Answer(short, lines)`:
- `lines` = M1's explanation for the resource (verbatim, `explain.explain(..., prop="power")`, except the M1 value lines whose value is
  not measured, which DI-2 replaces: see "the one exception to verbatim" below, D-DI2-5), then every DI-2 conflict about the
  resource (any property of it, not only power: wider than "about its power" below, and the safer side; A-S3), then the staleness
  line of every device feeding it.
- **The one exception to verbatim** (added after Bedrock re-check 4, R4-B1 / R4-B2, decision D-DI2-5; `explain.py` stays
  byte-identical, HH-44). DI-2 replaces an M1 value line, in place, when the value behind it is not measured:
  - M1 `STALE` whose stale value's basis (section 4.3 "Side basis", the same rule `SHORT_STALE` uses) is not `MEASURED` →
    `M1_STALE_ASSUMED` (`ESTIMATED`; "{name} {prop}: the hub last assumed {value} {age} ({time}); it was not measured, and it is
    too old to describe now.").
  - M1 `OBS_REPORTED` / `OBS_AGREE` / `OBS_SAME_DEVICE` when any supporting observation's recorded basis is not `measured` →
    `M1_OBS_MEASURED` (`OBSERVED`; "{name} {prop} reported {value} ({age}, {time}); measured sources counted: {n}."), where `n`
    counts distinct measured supporting sources only and `{age}` / `{time}` are those of the newest measured supporting observation;
    M1 `OBS_MEDIA` in the same case → `M1_OBS_MEDIA_MEASURED` (same rule, M1's media-session wording). Each is directly followed
    by `M1_OBS_ASSUMED` (`ESTIMATED`; "{name} {prop}: the hub's assumption {value} ({age}, {time}) agrees; it was not measured and
    is not counted as a source."), with the newest assumed supporting observation's age and time. No "same device" / "different
    devices" corroboration wording is kept for such a point; M1's following notes (for example `NOTE_ONE_EXPORT`) stay.
  - Every other M1 line is shown verbatim. `Answer.explanation` carries the same lines (its headline is the replacement line when
    M1's headline was replaced). For a point whose values are all measured nothing is replaced, so the answer equals M1's output.
- `short` is chosen from M1's headline template and DI-2's conflicts, in this precedence: any conflict about the resource's power
  → `SHORT_CONFLICT` ("unclear; GUPPI does not pick one"); `OBS_*` headline with no headline notes → `SHORT_REPORTED`; `OBS_*` with
  notes → `SHORT_REPORTED_UNCERTAIN`; `STALE` → `SHORT_STALE` ("Not known now. The last power report for {name} said {value}, but it is too old to
  describe now."; the template text verbatim, corrected after Bedrock hidden set C S1: it was a paraphrase) when the stale value's
  basis (section 4.3 "Side basis", from the observation behind `last_observed`) is `MEASURED`, else `SHORT_STALE_ASSUMED`
  ("Not known now. The hub last assumed X for ... power; it was not measured, and it is too old to describe now."; added after
  Bedrock re-check 3, R3-A1); `EST` → `SHORT_ASSUMED`;
  `INF_*` "probably" → `SHORT_PROBABLY` ("Not known. Nothing current reports {name} power; other readings suggest it is probably
  {value}, but nothing has confirmed it."); `INF_*` "may be" → `SHORT_MAYBE` ("... it may be {value}, ..."); named as in the code
  (first drafts called them `SHORT_SUGGESTED_PROBABLY` / `SHORT_SUGGESTED_MAYBE`, names no template ever had); anything else → `SHORT_UNKNOWN`. `SHORT_CONFLICT` becomes `SHORT_CONFLICT_ASSUMED` ("What GUPPI
  has about ... power, including the hub's assumption (not measured), points different ways") when any side of a DI-2 conflict about
  the resource's power carries an assumption (a report side with basis `ASSUMED`, or a projection side with basis `ASSUMED` that has a
  value or is `DISPUTED`).
- `OBS_*` headlines occur only for a `KNOWN` power projection (M1 `explain._observation`), and the kernel gives `KNOWN` only when at
  least one supporting claim is measured (kernel `project.py` rule 6), so `SHORT_REPORTED` / `SHORT_REPORTED_UNCERTAIN` never
  carry an assumption alone. A `KNOWN` point can still include an agreeing assumption among its supporting claims (Bedrock
  re-check 4, R4-B2: V20, V21), which is why M1's `OBS_*` line for such a point is replaced as above; the short answer rests on
  the measured report. `INF_*` heads occur only when power is not `KNOWN`, `ESTIMATED`, `STALE` or `DISPUTED` (M1 headline
  rank), and M1 inferences read only `KNOWN` media and draw points (`infer.infer`), so `SHORT_PROBABLY` / `SHORT_MAYBE` ("other
  readings suggest") never rest on an assumption.
- Never "is on" / "is off" in any short answer: the strongest form is "was reported on", because every reading arrives through one
  simulated hub export (M1 PR 4 must-fix 1).
- A resource with no `power` property (e.g. Speaker D) gives `SHORT_NO_POWER` ("GUPPI has no power property for ..."), never a
  media-based answer.

**"What changed in <room>?"** `answers.changes(scene, layout, room, *, since, now)`:
- Unknown room: `ValueError("household:ROOM_UNKNOWN")`; `since` or `now` naive, or `since > now`: `ValueError`.
- Targets: every `(resource, property)` with a route, for resources the layout places in the room.
- Changes: M1 `timeline.timeline(...)` over the steps as they stood at `now` (principle 7), changes whose step receipt time is in
  `(since, now]`, in step order, one line each:
  `VALUE_CHANGED` ("reported X, then Y"), `RECOVERED`, `BECAME_STALE`, `BECAME_DISPUTED`, `BECAME_UNKNOWN`, `BECAME_INVALID`.
- **Basis of a change (added after Bedrock re-check 3, R3-A1; Bedrock calls this part "4.5").** The before value's basis is the
  section 4.3 side basis of the point at the previous step, and the after value's basis that of the point at the change's step
  (same rule, same fail-closed default `ASSUMED`). Then:
  - after `ESTIMATED` (`VALUE_CHANGED` or `RECOVERED`) → `CHG_ASSUMED` ("the hub now assumes Y; not measured"), as before;
  - `VALUE_CHANGED` with no before value → `CHG_FIRST` ("first reading Y"): the after point is `KNOWN`, so measured;
  - `VALUE_CHANGED` whose before value is `ASSUMED` → `CHG_VALUE_ASSUMED` (`ESTIMATED`; "the hub assumed X (not measured), then Y was
    reported"); `CHG_VALUE` ("reported X, then Y", `OBSERVED`) only when both values are `MEASURED`;
  - `RECOVERED` with a `KNOWN` after → `CHG_RECOVERED` ("a current reading returned"): measured, as above;
  - `BECAME_STALE` whose stale value is `ASSUMED` → `CHG_STALE_ASSUMED` (`ESTIMATED`; "the hub's last assumption became too old to
    describe now; it was not measured"); `CHG_STALE` ("the last reading became too old") only when `MEASURED`;
  - `BECAME_UNKNOWN` whose before value is `ASSUMED` → `CHG_UNKNOWN_ASSUMED` (`ESTIMATED`; "the hub's assumption no longer counts,
    and nothing current replaces it"); else `CHG_UNKNOWN`;
  - `BECAME_INVALID`: the basis of the excluded `INVALID` / `LATEST_INVALID` observations behind the status (`MEASURED` only when
    there is at least one and all are measured) → `CHG_INVALID_ASSUMED` (`ESTIMATED`; "the hub's latest assumed value could not
    be read; it was not measured") when `ASSUMED`, else `CHG_INVALID`;
  - `BECAME_DISPUTED` → `CHG_DISPUTED` ("sources began to disagree"), which names no value.
- When any listed change line is tagged `ESTIMATED`, the heading is `ROOM_HEAD_ASSUMED` ("Changes in ... including the hub's
  assumptions (not measured):") instead of `ROOM_HEAD` ("Reported changes ..."), and the caveat is `ROOM_CAVEAT_ASSUMED` ("changes
  in what GUPPI received, including the hub's assumptions"; amended before merge into PR-B: the first wording, "what sources
  reported and what the hub assumed", still said "reported") instead of `ROOM_CAVEAT`.
- Freshness and note words (added after the re-check 3 sweep): an `#assumed` source whose newest observation was superseded is
  "replaced by a newer assumption", never "a newer report"; `FRESH_HELD` for an `#assumed` source is `FRESH_HELD_ASSUMED`
  ("an earlier hub assumption ... still counts"); the "re-sent ... with an unchanged time" flag says "a report" only when that
  step's entry was ingested through a measured route, "the hub's assumed state" when through an `#assumed` route, and "its state"
  otherwise.
- Lines that name no value and whose wording is shown never to receive an assumption (the wording sweep in `DI-2-RESULTS.md`
  section 10 lists each with its code reference or test): `SHORT_REPORTED*` and `CHG_FIRST` / `CHG_RECOVERED` (a `KNOWN` point
  only), `SHORT_PROBABLY` / `SHORT_MAYBE` and `CONF_SUGGESTIONS` (inferences read `KNOWN` points only), the negations
  `SHORT_UNKNOWN`, `SHORT_NO_POWER`, `SIDE_POINT_NONE`, `FRESH_DEVICE_NONE`, `FRESH_SOURCE_NONE` and `ROOM_NONE`, and the set-aside
  lines `ROOM_ASIDE` / `CONF_IDENTITY` (a set-aside entry is never ingested, so no value of any basis is described).
- Each `media_state` change is followed by `NOTE_MEDIA` ("Note: a media-state change is a change in the media session, not
  proof that {name} turned on or off."; named as in the code after Bedrock hidden set C S2: earlier drafts called it
  `NOTE_MEDIA_NOT_POWER`, a name no template ever had).
- Flags for entities routed to the room's resources (`GAP`, `DROPPED`, `REPORT_REPEATED_UNCHANGED`) and set-aside entities are listed
  as notes; commands recorded for those entities are listed as "command recorded; not evidence of its result" (M1 P2).
- No change: `ROOM_NONE` ("No reported change ..."), always followed by `ROOM_CAVEAT`. `ROOM_CAVEAT` follows every room answer:
  "this lists changes in what sources reported, not checked changes in the room; suggestions are not listed as changes" (or
  `ROOM_CAVEAT_ASSUMED` when a listed change is the hub's assumption, above; exactly one caveat, always last).
- If any step in `(since, now]` was refused, `ROOM_REFUSED` ("Note: a snapshot in this window was refused, so a change may have
  been missed."; first drafts called it `NOTE_REFUSED_IN_WINDOW`) is added: a quiet window with a refused snapshot is never "no change".
  **Short line for that case (decision D-DI2-1, section 10):** a window with no listed change and at least one refused step opens
  with `ROOM_UNSURE` ("Not known whether anything changed in <room> ...; a snapshot in this window was refused"), never with
  `ROOM_NONE`. A window with listed changes and a refused step keeps `ROOM_HEAD` plus the note.
- Inferences are never listed as changes (an inferred "probably on" appearing is not "the TV turned on").

**Clock-ahead reports (added after Bedrock review, A-S5).** For a report whose own time is ahead of its receipt (HH-16), the kernel
reason is surfaced in two places: M1's `NOTE_CLOCK` in the explanation, and the source's freshness line, which names the kernel's
exclusion reason (for example "latest invalid") and says the report's clock looks wrong so its time was treated as the receipt time,
with the receipt time shown. It never says only "unreadable (time unknown)".

## 5. Kernel and authority check

- **Kernel code change needed: none.** `git diff 4b39b35 -- src/guppi/kernel` must be empty (DI2-AC6). If implementation finds a
  need, stop and report; do not patch.
- **Authority semantics change needed: none.** No capability, approval, registry, Everyday, eligibility or enrollment path is touched.
  Nothing in DI-2 output is actionable; `Answer`, `Conflict`, `DeviceEntry` and `SourceFreshness` have no actionable field.
  The enrollment gate `DI-ENROLL-GATE-1` stays open and unedited.
- **M1 code change: one additive function** (`timeline.observation_details`). No M1 behavior changes; every M1 test passes unedited.
- **Test placement:** new files only, under `tests/device_intelligence/` (Everyday F8 allows additions only there). No existing test
  file is edited.

## 6. Non-goals

- No Home Assistant client, connection, token or credential; no WebSocket or REST code; no network scanning, mDNS/SSDP or pairing.
- No device command of any kind, no new capability, no Everyday change, no actuator, no "suggested action".
- No household data, no real identifiers, nothing from the R0 trial or `/workspace/pbca/guppi-r0/WITHHELD/`.
- No enrollment wiring (DI stage 4), no change to `di-enrollment-gate.json`, no owner exception anywhere.
- No probabilistic confidence numbers, calibration, LLM, UI or voice.
- No people or presence ("empty room") reasoning: "what changed in the living room" covers device reports only.
- No decision of proposal decision DI-2 (first inventory source).

## 7. Known limitations carried forward (not papered over)

- **DI-AC5** (DI-0) stays formally unmet as originally written.
- **R3** (DI-0) stays the flagged, conservative behavior. **R4** (admission groups multiplied by config entries) and **R7** (aliased-list
  sanitize cost) stay deferred limitations with blockers before any real data. DI-2 reads snapshots through M1's bounded JSON path
  (no aliasing; node budget) but does not fix DI-0's loader.
- **Kernel roots** (gate blocker 1): the kernel still has no device concept; DI-2 relies on M1's choke point and adds nothing that acts.
- **Bedrock hole 8**: `m1_world.build()` still takes any manifest; DI-2's new manifest is a second unreviewed manifest of the same kind.
- **M1 known limits** (`DI-1-M1-RESULTS.md` section 6) all still apply: the one-export note is a constant; the not-enrolled check is a
  substring; the rules are uncalibrated; guards are AST scans that review can bypass; determinism is in-process only.
- **Grouping is only as good as the registry.** `STRONG` means "one hub export said so". A compromised or confused hub registry can
  list a foreign entity under a device; DI-2 detects identity sharing and identity changes (M1) but cannot detect a consistent lie.
- **M1 lines DI-2 still shows verbatim that can mention a hub assumption** (re-check 2 and 3 sweeps; amended after Bedrock re-check
  4, R4-A1, decision D-DI2-5). M1's `STALE`, `OBS_REPORTED`, `OBS_AGREE`, `OBS_SAME_DEVICE` and `OBS_MEDIA` lines are **no longer**
  in this list: when their value is not (only) measured, DI-2 replaces them (section 4.4, "the one exception to verbatim"), so no
  assumed value is tagged `OBSERVED`, counted as a source, or dated as an observation. The lines below stay verbatim, because DI-2
  may not edit M1 (`explain.py` stays byte-identical, HH-44). Each shows no value, none is tagged `OBSERVED`, and each sits beside a
  DI-2 line that names the hub's assumption (Bedrock re-check 4 ruling: acceptable as named limitations): `UNK_UNREADABLE` ("The
  latest report ... could not be read", `UNKNOWN`) for an unreadable hub assumption; `CROSSCHECK` ("these readings and suggestions",
  `CONFLICT`) when the reading is a hub assumption; `DISPUTED` ("sources disagree (n reports)", `CONFLICT`) when a contender is a hub
  assumption; `NOTE_QUARANTINE` / `NOTE_REPEATED` ("reports from", "re-sent a report") for an entity whose entries are the hub's
  assumed state; `NOTE_UNKNOWN_REASON` / `NOTE_TIME_MISSING` ("a report for") could be about an assumed report too (not
  demonstrated); and M1's `INF_CARRIED` note, whose template has none of those words but whose `{carried}` slot can say "it comes
  from the same device as the reading it is about" when a same-device inference is about a hub assumption. That phrase was shown on
  a fresh variant of the HH-21g (3) scene (assumed TV A power `off` and a playing session, both at t+8 s); in the exact HH-21g (3)
  scene (stale assumption, Cast at t+198 s) the slot says "meaning uncorroborated" (correction after Bedrock re-check 4). They are
  listed in `DI-2-RESULTS.md` (wording sweep) and left to an M1 change, which is the owner's unfreeze decision.
- **Rooms are as good as the layout.** A wrong layout gives a wrong room answer; nothing checks rooms against anything physical.
- **M1's own `explain`, called directly, is not bounded by `now`** (it reads up to the scene's last step). DI-2 bounds the scene it
  passes to M1 (principle 7), so DI-2 answers are bounded; fixing M1 itself is an M1 change, which is the owner's unfreeze decision.

## 8. What remains unproven after DI-2 (even if every test passes)

- Anything about a real home, a real Home Assistant export, real Cast or plug behavior, real standby draw or real clock skew.
- That the household templates are understood by the owner as intended (no user study).
- That the grouping rules match how a real HA registry groups entities (synthetic registry only).
- That more than ~6 devices, or realistic churn, behaves well (bounded by M1's snapshot limits; no load test).
- Cross-process determinism (`PYTHONHASHSEED` variation needs a subprocess, which the offline guard forbids).
- Independence: the withheld set (plan section 4) is written by the implementing agent before code, not by a separate author.

## 9. PR split

| PR | Branch | Contents |
|---|---|---|
| **PR-A** (this) | `agent/di2-spec` | this spec, `DI-2-ADVERSARIAL-TEST-PLAN.md`, the withheld-set hash `tests/device_intelligence/di2_withheld/cases.sha256` |
| **PR-B** (stacked on PR-A) | `agent/di2-household` | `household.py`, `answers.py`, the `timeline.observation_details` helper, fixtures under `fixtures/di2/`, red-first tests `test_di2_*.py`, the withheld run, `docs/integration/DI-2-RESULTS.md` with the mutation report |

Both are drafts. Neither is merged or approved by an agent. Every PR description ends "This PR authorizes nothing live."

## 10. Decisions recorded after review

| Id | Decision | By | Basis |
|---|---|---|---|
| **D-DI2-1** | Refused snapshot in a quiet "what changed" window: section 4.4 governs over plan HH-34 as first written. The short line is `ROOM_UNSURE` ("Not known whether anything changed ..."), never `ROOM_NONE`; `NOTE_REFUSED_IN_WINDOW` and `ROOM_CAVEAT` still follow. Chosen because it is the conservative reading: "no reported change" over a window GUPPI could not fully read would overstate what is known (principle 8). HH-34 is amended to match. | GUPPI Lead (engineering lead), 2026-11-18 America/Chicago | Owner delegation for small GUPPI technical calls, relayed verbatim: "Yes, you decide small GUPPI technical calls like these and just tell me" (2026-11-18 7:44 PM CT). Bedrock review A-S1 / B-S1. Not an owner adoption of the spec. |
| **D-DI2-2** | An `#assumed` side is never `OBSERVED` (principle 1, section 4.3 "Side basis"). | GUPPI Lead, same delegation | Bedrock blocker A-BL1. This narrows what may be called observed; it adds no authority. |
| **D-DI2-4** | Every DI-2 line that words a value or an item as a report or reading has an assumed-basis variant, or is shown (code reference or test) never to receive an assumed value; the basis comes from section 4.3 "Side basis" and fails closed to `ASSUMED`. A `DISPUTED` projection side is `MEASURED` only when every contender is measured. Section 4.4 lists the variants. | GUPPI Lead, same delegation | Bedrock re-check 3 blockers R3-A1 / R3-B1 and its request to sweep every template. Narrows what may be called observed or reported; adds no authority. |
| **D-DI2-3** | A projection side's basis is the basis of the observation behind its value, failing closed to `ASSUMED` (section 4.3); for `STALE`, a measured report tied with an assumption at the same observed time is `ASSUMED`. DI-2 does not re-implement the kernel's presentational tie-break to pick one. | GUPPI Lead, same delegation | Bedrock re-check 2 blocker R2-A1. Narrows what may be called observed; adds no authority. |
| **D-DI2-5** | D-DI2-5 (Nov 19, 2026): M1 lines for non-measured basis replaced on DI-2 side; explain.py unchanged; HH-44 holds. In `answers.is_on`, M1 `STALE` for a non-measured stale value becomes `M1_STALE_ASSUMED` (`ESTIMATED`); M1 `OBS_REPORTED` / `OBS_AGREE` / `OBS_SAME_DEVICE` / `OBS_MEDIA` with any non-measured supporting observation become a measured-only line (`OBSERVED`, measured sources counted, newest measured time) followed by `M1_OBS_ASSUMED` (`ESTIMATED`). Spec principle 1, section 4.4 ("the one exception to verbatim") and section 7 amended to match (R4-A1). | Decided by Bedrock under Ben's delegation for small technical calls; adopted by GUPPI Lead. | Bedrock re-check 4 (R4-B1, R4-B2, R4-A1; recheck4.md sha256 6b1f3639...). No M1 unfreeze. If the fix had needed an `explain.py` edit, that would have been Ben's unfreeze decision. Adds no authority. |
