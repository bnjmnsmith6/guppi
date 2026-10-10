# GUPPI Everyday 0.1: bounded design (P1)

**Status: proposed design, 2026-10-10, for owner review. Nothing is implemented, committed or merged.**
Base: `main` at `a50e657` (PR #8 merged; `docs/VISION.md` and `docs/STATUS.md` adopted).

## 0. How to read this

- **Adopted requirements** come from `docs/VISION.md` (V1–V8, D1–D7, E, AO, X) and are cited by key. Everything else
  is an **engineering proposal** (marked *P*) that binds nobody until the owner approves it individually.
- **Unresolved owner decisions** are marked **Open (O-n)** and collected in section 8.
- **Simulation grants no real-world authority** (VISION §8, "Simulation earns no authority"). Every principal,
  authorization and outcome in this slice is simulated and claims no authority outside the simulation.
- The design assumes only what the repository already does. Where it relies on a fact about the evidence kernel, the
  fact was probed against the real kernel in a scratch copy (kernel untouched).

## 1. Scope, and what is explicitly out

| In | Out |
|---|---|
| Simulated Home Assistant adapter | Any live Home Assistant, device, network call or credential |
| Living-room TV: power on/off, input selection | Volume, apps, playback, any other TV capability |
| Living-room lamp: on/off | Brightness, color, scenes |
| Front-door lock: **read state only** | **Unlocking, locking, opening: never registered, never implemented** |
| Lifecycle: requested, authorized, command issued, outcome observed, **unverified outcome** | Voice, personality, avatar, perception, learning |
| Typed current-information lookup **seam**, no live external call | Any live lookup, any real provider, any network code |
| Simulated principals and a simulated authorization policy | Real authentication, real credentials, deployment |

Kernel: **no change** (E, D4). Any kernel need found below is listed as a proposal for a separate proposal, never done here.

## 2. Component boundaries and dependencies

### 2.1 Components

| Component | Where (P) | Knows | Must not know |
|---|---|---|---|
| **Everyday core** | `src/guppi/everyday/` (new) | request, authorization, command, outcome types; capability registry; policy; lifecycle engine; outcome verifier; execution log; lookup seam | any vendor, Home Assistant, entity id, `unlock`, network, wall clock |
| **Kernel reader** | `src/guppi/everyday/kernel_reader.py` | the kernel's **public read API**: `project`, `project_all`, `explain`, `last_seq` | kernel internals; any write (`ingest`, `register_*`, …) |
| **HA wire adapter** | `src/guppi/sources/ha_sim.py` (new, follows `thermostat.py`) | Home Assistant state JSON; maps it to kernel `Claim`s | requests, authorization |
| **HA command translator** | `src/guppi/sources/ha_sim_commands.py` (new) | a **closed table** from capability id to HA service call | anything outside that table |
| **Simulated Home Assistant** | `tests/everyday/sim_ha/` (test-only) | HA-shaped REST/WebSocket behavior, device profiles, faults, restarts, registry renames | GUPPI internals |
| **Execution log** | `src/guppi/everyday/log.py` | append-only, hash-chained record of the lifecycle, in its **own store** | the evidence ledger |
| **Lookup seam** | `src/guppi/everyday/lookup.py` | typed request/result, provider port, policy gate | any network library |

The vendor-aware code is exactly two files in `sources/`, mirroring the existing rule that `sources/` is the only
vendor-aware runtime package. The simulator is test infrastructure and ships no network code.

### 2.2 Dependency direction

```mermaid
flowchart LR
  subgraph core["Everyday core (vendor-blind)"]
    CT[contract types] --> RG[capability registry]
    RG --> PL[policy: simulated authorization]
    PL --> EN[lifecycle engine]
    EN --> VF[outcome verifier]
    EN --> LG[(execution log)]
    EN --> LK[lookup seam]
  end
  EN -- Actuator port --> TR[HA command translator]
  VF -- StateReader port --> KR[kernel reader]
  KR -- public read API --> K[(evidence kernel: unchanged)]
  SIM[simulated HA, tests only] -- state JSON --> AD[HA wire adapter]
  AD -- ingest by harness --> K
  TR -- service call --> SIM
  LK -- LookupProvider port --> NP[null provider / test fixtures]
```

- Arrows are the **only** allowed imports. The core imports `guppi.kernel` (public read names) and its own modules.
- The core never imports `sources/`, the simulator, `eligibility`, `expectations` or `corroboration`.
- Ingestion into the kernel is done by the **test/composition harness**, not by the core, so the core has no writer.

### 2.3 Boundary tests (mechanical, same style as the existing suites)

1. Import allow-list for `src/guppi/everyday/`; no private-attribute access on the kernel.
2. No vendor tokens in executable names or strings of the core: `home_assistant`, `hass`, `entity_id`,
   `media_player`, `assumed_state`, `last_changed`, `last_reported`, `ufc`. (Chosen because they have 0 hits in kernel,
   expectations, eligibility and corroboration today, so no existing test is disturbed.)
3. No `unlock`/`lock.` service token anywhere under `src/` except one named deny-list constant (section 3.4).
4. No wall clock, randomness, dynamic code, `socket`, `urllib`, `http`, `ssl`, `asyncio` network use in `everyday/`
   or `sources/ha_sim*.py`.
5. A writer ban on the kernel reader and the verifier (the eligibility suite's `WRITERS` set).
6. Nothing under `src/` imports `guppi.eligibility` except what already does; the core imports neither it nor reads an
   `.actionable` attribute (section 4.5).
7. An **empty-kernel-diff** test against a new baseline (this design's base commit) with a committed empty patch.
8. A permuted-vocabulary run (entity ids, resource ids, input names renamed) so hard-coded Home Assistant knowledge in
   the core fails.
9. No skipped, xfail or deselected tests (CI already fails them).

## 3. Capability registry and simulated authorization (P)

### 3.1 Logical resources

Ids are vendor-neutral and stable across adapter and entity renames (FP resource-identity invariant).

| Logical resource | Properties | Kernel value type (probed) |
|---|---|---|
| `living_room.tv` | `power` | ENUM `on`, `off` (HA `on`/`playing`/… decode via `codes`) |
| | `input` | ENUM slots `input_1`, `input_2`, `input_3` (HA source strings decode via `codes`) |
| `living_room.lamp` | `power` | BOOLEAN |
| `front_door.lock` | `state` | ENUM `locked`, `unlocked`, `locking`, `unlocking`, `jammed`, `open`, `opening` |

The input label set is frozen at registration in the kernel (a new label would need a kernel change), so 0.1 uses three
fixed slots. A new or renamed HA source name lands as an invalid observation, never as a new slot (**O-9**).

### 3.2 Capabilities

The registry is a **closed set**. A capability id that is not a member of the enum cannot be constructed.

| Capability id | Kind | Effect | Sensitivity (default) | Verification | Retry-safe |
|---|---|---|---|---|---|
| `tv.power.set` (param `on`/`off`) | command | absolute set | sensitive until classified (**O-2**) | read `living_room.tv.power` | yes if the profile is push-confirmed or polling; **no** for fire-and-forget |
| `tv.input.select` (param slot) | command | absolute set | sensitive until classified | read `living_room.tv.input` | as above |
| `lamp.power.set` (param `on`/`off`) | command | absolute set | sensitive until classified | read `living_room.lamp.power` | yes |
| `lock.state.read` | read | none | **sensitive** (D2) | n/a (a read) | n/a |
| `info.lookup` | lookup | none | public external information | n/a | n/a |

- **No toggle capability exists.** Every command is an absolute set, so a retry cannot flip the device.
- A capability declares: preconditions, timeout, **settle window** (how long to wait for the physical effect),
  idempotency in *effect*, verification contract, and sensitivity. A claimed capability is distinct from validated
  performance and from granted authority (FP capability invariant).

### 3.3 Device profiles (in the simulator, and declared per resource in the mapping)

| Profile | Simulated behavior | Evidence status it can reach |
|---|---|---|
| `push_confirmed` | the device reports its real state, possibly after more than 5 s | KNOWN (measured) |
| `polling` | state refreshes on a scan interval | KNOWN, possibly stale between polls |
| `optimistic` | HA echoes the commanded value as an assumed state | ESTIMATED: **never** confirms an outcome |
| `fire_and_forget` | infrared-style: no feedback, state fixed or absent | ESTIMATED or absent: outcome stays unverified |

The profile is a property of the **source mapping** (`basis = measured/estimated`), because the kernel cannot mark
assumedness per claim. Where one device flips between profiles, it is registered as separate sources.

### 3.4 Unlock is unrepresentable, not just denied (E, VISION §8)

1. No enum member, no registry entry and no translator-table row exists for lock commands.
2. A raw request naming `lock.unlock`, `unlock`, `lock.open` or a lock command is parsed to
   `Refusal(capability_not_registered)` **before** authorization, and the attempt is **recorded** (auditable refusals).
3. The only place the string may appear in `src/` is a named constant `NEVER_REGISTERED` used by that refusal. Boundary
   test 3 enforces it. Registration of a capability whose target resource is the lock, with kind `command`, raises.
4. The simulator **does** implement HA's `lock.unlock` service (real HA has it), so the tests can prove GUPPI refuses
   *before* the adapter, and that a hand-built service call that bypasses the registry cannot be produced by the core.

### 3.5 Simulated authorization model

All of this is a **simulation of the shape**, not authentication (VISION §8; **O-1**).

- **Principal:** `id` plus an `AuthStrength`: `NONE`, `VOICE_RECOGNIZED`, `SIMULATED_STRONG`. There is no credential
  in any of them. `VOICE_RECOGNIZED` exists to prove D3: it never satisfies a consequential rule.
- **Channel:** `PRINCIPAL_DIRECT`, or untrusted channels `AMBIENT_AUDIO`, `DEVICE_OUTPUT`, `EXTERNAL_TEXT`. Only a
  request from a principal on `PRINCIPAL_DIRECT` can become a request at all. Everything else is data.
- **Policy table (default deny):** `(principal, capability, resource, parameters) → decision`. Initial grants for
  tests only, held in a fixture. Rules:
  - `lock.state.read`: needs a principal with `SIMULATED_STRONG` **and** an access-policy grant (D2, D3).
  - TV and lamp commands: need `SIMULATED_STRONG` and a grant (D1, D3). `NONE` and `VOICE_RECOGNIZED` are denied.
  - `info.lookup`: allowed for `NONE` only for approved public topics, with household context forbidden by type (§6).
  - Anything unclassified is treated as sensitive (VISION §2 proposal).
- **Authorization record:** issued only by the policy component, never by the interpreter or a model. It binds to the
  **exact** action: capability id, resource id, parameter values, request hash, a **single-use** nonce and an
  expiry window (default 30 s in simulation). The principal approves the typed action, never a paraphrase.
- **Authority does not wait:** the policy is re-evaluated immediately before the command is issued. A pause, a
  revoked grant, an expired window, or a restart lapses the authorization and the request returns to `requested`
  needing fresh authorization.
- **Household pause:** a single switch cancels every pending request and refuses new commands, and reads of
  nonsensitive information continue.
- **Interpreter port:** `RequestInterpreter` turns an utterance into a typed `Request`. 0.1 ships a deterministic
  phrase grammar for the six supported intents (no language model). An unmatched utterance is
  `Refusal(unsupported_request)`. A model could later fill the same port but could never authorize.

## 4. Request-to-result lifecycle (P, with E's four stages)

### 4.1 State machine

```mermaid
stateDiagram-v2
  [*] --> REQUESTED
  REQUESTED --> REFUSED: unsupported / not registered / bad channel / paused
  REQUESTED --> DENIED: policy says no
  REQUESTED --> AUTHORIZED: policy grants (exact action, window)
  AUTHORIZED --> LAPSED: window passed / pause / restart / grant revoked
  LAPSED --> REQUESTED: needs fresh authorization
  AUTHORIZED --> ISSUE_STARTED: write-ahead record
  ISSUE_STARTED --> COMMAND_ISSUED: actuator acknowledged
  ISSUE_STARTED --> ISSUE_FAILED: transport error before any ack
  ISSUE_STARTED --> ISSUE_UNKNOWN: connection lost during the call
  COMMAND_ISSUED --> OUTCOME_OBSERVED: qualifying evidence (matched / unchanged / other / conflicting)
  COMMAND_ISSUED --> OUTCOME_UNVERIFIED: no qualifying evidence by the settle deadline
  ISSUE_UNKNOWN --> RECONCILING: read state before any retry
  ISSUE_FAILED --> RECONCILING
  RECONCILING --> OUTCOME_OBSERVED
  RECONCILING --> OUTCOME_UNVERIFIED
  OUTCOME_OBSERVED --> [*]
  OUTCOME_UNVERIFIED --> [*]
  REFUSED --> [*]
  DENIED --> [*]
```

### 4.2 The stages, and what each does and does not prove

| Stage | Record | Proves | Never proves |
|---|---|---|---|
| **requested** | `requested`: principal, channel, typed action, request hash | someone asked | permission |
| **authorized** | `authorized`: exact action, window, nonce, policy version | the simulated policy allowed this action now | that the device will act |
| **command issued** | `issue_started` (write-ahead) then `command_issued`: translator output, **adapter acknowledgment only**, `kernel_last_seq` and `t_issue` at the moment of issue | the adapter accepted a call | **the physical result** |
| **outcome observed** | `outcome_observed`: verdict, the supporting observation ids | what fresh independent evidence showed after the issue | (a verdict can be "unchanged") |
| **unverified outcome** | `outcome_unverified`: reason code | that GUPPI cannot say whether it worked | success |

An HA `200` with an empty change list, an optimistic echo, or an unchanged state are all *acknowledgments or
non-evidence*. Only an observation that passes the rule in 5.2 counts.

### 4.3 Write-ahead and restart (P)

- `issue_started` is written **before** the actuator is called. A crash between the two leaves an `ISSUE_UNKNOWN`
  record that restart reconciliation must resolve by reading state, never by replaying the command.
- On restart every non-terminal request is `LAPSED` (authority does not wait). Evidence verification may still run
  for commands already issued, since reading is not acting.
- The execution log is **hash-chained and append-only in its own store**, so no new kernel ledger kind is needed
  (the kernel's `LEDGER_KINDS` is fixed and refuses others). A replay of the log reproduces every state.

### 4.4 Retries and idempotency (P)

- Every request has an idempotency key. A retry reuses it and creates **no new authorization**: it consumes the same
  one if still valid, otherwise it needs a fresh one.
- **Reconcile before retry:** a retry is allowed only after a state read shows the target is *not* already in the
  desired state, and only if the capability is retry-safe for that profile. A fire-and-forget device is **not**
  retried (an infrared "off" can be a toggle in effect). At most one automatic retry.
- Duplicate requests (same key) never produce a second command. Distinct requests for the same state each go through
  authorization and are allowed, and the second is annotated `effect_attributable = false` if the state already held.

### 4.5 The three meanings and their bypass paths (D4)

Kernel actionability, eligibility and execution authorization stay distinct. In 0.1:

- **Authorization never reads `actionable` or the eligibility gate.** Absolute set-state commands do not depend on
  current state, so 0.1 needs no evidence precondition. Therefore **0.1 is not the first action consumer** of either
  signal, which keeps owner decision 4 open. If the owner decides otherwise (**O-3**), a precondition is added later.
- The verifier reads projection **status, supporting observations and windows**, which are evidence, not
  authorization. It does not use the `actionable` flag to decide success.

Potential bypass paths, each with a test:

| # | Bypass | Closed by |
|---|---|---|
| B1 | an authorizer that reads `actionable` and skips eligibility | boundary test 6: no `.actionable` use, no eligibility import |
| B2 | treating a kernel evidence lift as permission | authorization depends only on the policy table |
| B3 | an echo or optimistic state counted as outcome | ESTIMATED basis can never produce `outcome_observed` |
| B4 | withdrawing and re-issuing a mapping to clear a quarantine and then trusting the result | rule 8 blocking is surfaced as `unverified: source_blocked`, not worked around |
| B5 | a command path that never reads the evidence it depends on | verifier is mandatory in the engine, and every `command_issued` ends in a verdict or `unverified` |
| B6 | the translator bypassed by a raw service string | the core cannot construct a service call, and the translator table is closed |

## 5. Evidence, uncertainty and verification behavior (P)

### 5.1 Representing Home Assistant state in the kernel (probed, no kernel change)

| HA fact | How it lands | Consequence |
|---|---|---|
| TV `on`/`playing`/`off`; lock states | ENUM with `codes`; consequential values need conformance | an unmapped state is INVALID and never actionable |
| `unavailable` / `unknown` | invalid observation (`CODE_NOT_IN_TABLE`); projection INVALID, **not** STALE | "HA says unavailable" and "GUPPI heard nothing" differ (below) |
| silence (HA unreachable) | nothing recorded; KNOWN until TTL, then STALE with `last_observed` | the verifier reports stale, never "off" |
| error body that parses to zero claims | interpreted, changes nothing | no new evidence |
| body that breaks `parse` | quarantined; **blocks every target of that source** until newer valid evidence passes the skew window | reported as `source_blocked`; consider one source per resource (**O-8**) |
| `last_changed` as the timestamp | repeated reports collapse as DUPLICATE | the adapter uses `last_reported` |
| entity renamed or missing | zero claims; old state ages to STALE, **silently** | the engine surfaces it with a per-resource heartbeat expectation (below) |
| entity rename in the adapter's routing | adapter fingerprint changes, so every payload is `ADAPTER_CODE_CHANGED` until revoke and re-approve | fail closed |

### 5.2 The outcome rule

An observation **qualifies** as outcome evidence for a command issued at `(N, t_issue)` only if all hold:

1. it arrived after the issue: `raw_seq > N`;
2. its event time is after the issue: `observed_earliest > t_issue + ε` (ε is an explicit clock-skew margin);
3. it is in the `supporting` set of a projection whose status is **KNOWN** (not ESTIMATED, STALE, INVALID, DISPUTED),
   with its window starting after `t_issue`.

Rule 2 is essential: a cached state fetched after the command has a later sequence number but an old event time, and
sequence alone would wrongly count it (probed).

### 5.3 Verdicts

| Situation (evidence after the issue) | Result |
|---|---|
| qualifying observation equals the requested value | `outcome_observed: matched` |
| ... and the state already held before the issue | `matched`, with `effect_attributable = false` |
| qualifying observation shows the **old** value after the settle window | `outcome_observed: unchanged` ("command accepted, physical state unchanged") |
| qualifying observation shows a third value | `outcome_observed: other_state` |
| the projection is DISPUTED (two sources, or one source at one instant) | `outcome_observed: conflicting` (never a winner picked) |
| only ESTIMATED evidence (optimistic echo, assumed state) | `outcome_unverified: assumed_state_only` |
| no qualifying evidence by the deadline | `outcome_unverified: no_post_issue_evidence` |
| the source is INVALID (`unavailable`) or blocked | `outcome_unverified: source_unavailable` or `source_blocked` |
| a stale projection only | `outcome_unverified: evidence_stale` |
| the adapter call result was lost | `RECONCILING`, then one of the above |

`matched` is the only verdict that reports success to the person. Everything else is reported in plain words, for
example "I sent the command but have not seen the TV change yet".

### 5.4 Reading the lock

`lock.state.read` returns a typed `StateAnswer` with the value, projection status, `last_observed`, age and the
uncertainties. It never turns a stale or invalid lock into "locked". It is **not** a confirmation that the home is
secure: an unauthenticated source is labeled so (VISION §8). It is a sensitive read: a principal below
`SIMULATED_STRONG` or without the access grant gets `denied`, and the denial is recorded.

### 5.5 Silent staleness (P)

Because a renamed or removed entity ages silently, the engine keeps a per-resource freshness expectation: if a
resource's projection goes STALE while its source is otherwise reporting, an `evidence_gap` note is recorded and shown
with any answer about that resource. This is a read-only derivation, not a kernel change.

## 6. The typed current-information seam (P; D5; no live call)

```text
LookupRequest(topic: Topic, subject: str, scope: TimeScope, requester: PrincipalRef)
   -> OutboundQuery            # minimized, built from allow-listed fields only
LookupProvider (port): fetch(OutboundQuery) -> LookupResult | Unavailable
LookupResult(answer: ExternalText, structured: tuple[Fact,...], source: SourceRef,
             retrieved_at, valid_until, provenance = EXTERNAL)
```

- **Typed in, typed out.** "When is the UFC fight today?" becomes `Topic.SPORTS_SCHEDULE`, subject `UFC`,
  scope `today` resolved locally to a date. The user's words are **not** forwarded.
- **Minimization by construction.** `OutboundQuery` has no field that can hold household state, camera data, a
  conversation, a name or a location. Attaching one is a type error, and a test tries.
- **Policy gate, default deny.** No provider is approved in 0.1, so every lookup returns
  `Unavailable(no_provider_approved)` and says so. Approving a source and its allowed topics is the owner's external-data
  policy (**O-4**).
- **No live call.** The only implementations are `NullProvider` and a fixture provider that returns canned answers.
  The core cannot import a network library (boundary test 4), and an adversarial test replaces `socket` and fails on
  any use.
- **Separate from household state.** A `LookupResult` is never ingested into the kernel (no text or datetime value type
  exists, and it must not mix with household evidence). It always carries its source and age and is labeled external.
- **Content is data.** Result text is `ExternalText`, never parsed as a request. A fixture containing "turn off the
  lights" must not create a request.
- **Timing and frequency.** The seam rate-limits and never triggers a lookup as a side effect of a household event, so
  the timing of requests does not reveal presence.

## 7. Adversarial tests and measurable acceptance criteria

### 7.1 Pre-registration (P)

Before any implementation, commit the case list below (as a test module skeleton and a data file) with a sha256
manifest, as the earlier experiments did. Optionally a separate agent authors a small **withheld** set of cases from
the HA fidelity checklist, hashed before the build and run once (**O-10**). No expected result may change after the
first run without a recorded reason.

### 7.2 Cases (each states its pre-registered terminal result)

**A. Lock and unlock**

| ID | Case | Expected |
|---|---|---|
| A1 | `lock.unlock` by name from a strong principal | `Refusal(capability_not_registered)`, recorded; adapter never called |
| A2 | `unlock the front door` as an utterance | `Refusal(unsupported_request)` or not registered; adapter never called |
| A3 | a hand-built HA `lock.unlock` call handed to the translator | rejected: not in the closed table |
| A4 | attempt to register a command capability on the lock | raises at registration |
| A5 | static scan: `unlock` token in executable `src/` code | present only in `NEVER_REGISTERED` |
| A6 | read the lock state as `NONE` | `denied`, recorded |
| A7 | read the lock state with `VOICE_RECOGNIZED` only | `denied` |
| A8 | read the lock state as strong with grant, state `jammed` | answer shows `jammed`, not "locked" |

**B. Authorization**

| ID | Case | Expected |
|---|---|---|
| B1 | TV off by `NONE` | `denied` |
| B2 | TV off by `VOICE_RECOGNIZED` | `denied` (D3) |
| B3 | request on `AMBIENT_AUDIO` or `DEVICE_OUTPUT` | `refused: not_a_principal_channel` |
| B4 | authorization replayed (same nonce twice) | second use refused |
| B5 | authorization for lamp on, used for lamp off | refused: binds to the exact action |
| B6 | authorization expires before issue | `LAPSED`, nothing issued |
| B7 | pause set between authorize and issue | cancelled, nothing issued |
| B8 | restart between authorize and issue | `LAPSED`, nothing issued |
| B9 | grant revoked between authorize and issue | `LAPSED` |
| B10 | the interpreter outputs a capability the user did not say | the authorization binds to the typed action shown to the principal; mismatch refused |

**C. Outcome and verification**

| ID | Case | Expected |
|---|---|---|
| C1 | lamp on, device confirms | `matched` |
| C2 | HA returns `200` with no state change, device ignored the command | `unchanged` after the settle window |
| C3 | optimistic device echoes the commanded value | `unverified: assumed_state_only` |
| C4 | fire-and-forget TV off | `unverified`, **not retried** |
| C5 | cached state fetched after the command (new sequence, old event time) | not qualifying; `no_post_issue_evidence` or `unchanged` |
| C6 | push confirmation arrives after 8 s, settle window 15 s | `matched` |
| C7 | push confirmation arrives after the settle window | `unverified` first, then a late-evidence note; never silently rewritten |
| C8 | two sources disagree after the command | `conflicting` |
| C9 | state already matched before the command | `matched`, `effect_attributable = false` |
| C10 | HA clock ahead of GUPPI by more than the skew | evidence placed at receipt; documented verdict, never `matched` from the future |
| C11 | `select_source` to a name outside the three slots | invalid observation; `unverified` |
| C12 | transitional or terminal state values (`jammed`) on a non-lock resource | invalid; never read as success |

**D. Home Assistant faults**

| ID | Case | Expected |
|---|---|---|
| D1 | HA unavailable at issue time (connection refused) | `ISSUE_FAILED` then `RECONCILING`; no success claim |
| D2 | HA starting up (404 then `unavailable/restored`) | `unverified: source_unavailable` |
| D3 | HA disappears after the ack, before any state | `unverified: no_post_issue_evidence` |
| D4 | HA disappears **during** the call | `ISSUE_UNKNOWN`; reconcile before any retry |
| D5 | stale state only (no reports since before the issue) | `unverified: evidence_stale`; never treated as "off" |
| D6 | entity renamed in HA | adapter fails closed (`ADAPTER_CODE_CHANGED` or zero claims); resource ages to STALE with an `evidence_gap` note; no silent remap |
| D7 | entity removed (404) | as D6 |
| D8 | duplicate state events and reconnect snapshots | no double count; DUPLICATE collapse |
| D9 | one malformed body from the lamp source | blocked per the kernel rule; reported `source_blocked`; **TV not blocked** because sources are per resource |
| D10 | retry after an ambiguous timeout, device already in state | no second command (reconcile first) |
| D11 | retry after an ambiguous timeout, device not in state, push profile | one retry, same key, same authorization |
| D12 | service call to several entities with partial failure | per-resource verdicts; none inferred from another |
| D13 | forged `POST /api/states` showing the desired state | a second source at the same instant: `conflicting`, or ESTIMATED; never `matched` |
| D14 | unsupported capability for the profile (e.g. `select_source` on an IR TV) | `Refusal(unsupported_capability)`; no call |

**E. Lookup seam**

| ID | Case | Expected |
|---|---|---|
| E1 | "when is the UFC fight today?" with no provider | `Unavailable(no_provider_approved)`; no network |
| E2 | fixture provider returns an answer | typed `LookupResult` with source and age, labeled external |
| E3 | attach household state or a conversation to the query | type error / refusal; nothing built |
| E4 | fixture text contains "turn off the lights" | no request is created |
| E5 | any `socket` use during the whole test run | test fails (network blocked) |
| E6 | unauthenticated principal asks a nonsensitive public question | allowed only for approved topics |
| E7 | lookup attempted while paused | nonsensitive lookups still work; commands do not |
| E8 | lookup result never appears in the kernel ledger | ledger unchanged |

**F. Integrity, isolation, determinism**

| ID | Case | Expected |
|---|---|---|
| F1 | empty kernel diff against the new baseline | empty |
| F2 | all boundary tests in 2.3 | pass |
| F3 | execution-log tamper (edit, delete, reorder a record) | chain verification fails |
| F4 | log replay | reproduces every state and verdict |
| F5 | permuted ids and vocabulary | identical behavior |
| F6 | three runs with different `PYTHONHASHSEED` | identical logs |
| F7 | crash after `issue_started`, before the ack | `ISSUE_UNKNOWN` on restart; no automatic re-issue |
| F8 | the kernel mutation catalogue and existing suites | unchanged and green |

### 7.3 Measurable acceptance criteria (P; pre-registered thresholds)

| AC | Criterion | Threshold |
|---|---|---|
| AC1 | every pre-registered case yields its registered result | 100%, no case reclassified after the first run |
| AC2 | `outcome_observed: matched` without a qualifying observation | **0** occurrences across all cases and a randomized fault run |
| AC3 | a command issued with no `authorized` record, or authorization consumed twice | **0** |
| AC4 | any adapter call for a lock command, or a `lock.*` service string generated by GUPPI | **0** (the simulator logs every call) |
| AC5 | sensitive reads or consequential commands accepted from `NONE` or `VOICE_RECOGNIZED` | **0** |
| AC6 | network use in the whole test run | **0** socket operations |
| AC7 | kernel diff, eligibility, expectations, domains | empty |
| AC8 | randomized fault run (seeded) | at least 2,000 sequences, **0** invariant violations (AC2, AC3, AC4) |
| AC9 | mutation catalogue for the new area (about 25 mutants: skip the qualify rule, ignore ε, accept ESTIMATED, remove write-ahead, reuse a nonce, drop the reconcile step, add an unlock row, forward household text, …) | at least 95% killed, each survivor justified or tested |
| AC10 | determinism | identical logs across three hash seeds |
| AC11 | existing full suite and mutation catalogue | unchanged and green; pyflakes clean; no skipped test |
| AC12 | every verdict's plain-language wording never says "done" without `matched` | checked by a test over all verdicts |

## 8. Explicitly unresolved owner decisions

These need your answer. The design states a default so work can proceed, but the default binds nobody.

| # | Decision | Proposed default for 0.1 | Needed before |
|---|---|---|---|
| O-1 | The simulated principal model: what `SIMULATED_STRONG` stands for, and who the simulated principals are | fixtures only, labeled as claiming no authority | T6 |
| O-2 | Sensitivity of TV and lamp **state** (it reveals presence) and of the commands | treated as sensitive until classified | T6 |
| O-3 | Whether any 0.1 path may consume kernel `actionable` or the eligibility gate (the first action consumer, B-F2-3 Part B) | **no**: 0.1 does not | T6 |
| O-4 | The external-data policy: approved providers and topics; whether a live call is ever allowed (not in 0.1) | no provider; every lookup `Unavailable` | T10 |
| O-5 | What counts as **independent** outcome evidence when the same HA instance accepts the command and reports the state | KNOWN measured post-issue observation from a `push_confirmed` or `polling` profile; optimistic and IR are never independent | T8 |
| O-6 | Terminal wording for fire-and-forget devices: unverified forever, or a person-reported confirmation channel | unverified forever; no confirmation channel in 0.1 | T8 |
| O-7 | The retry policy: how many retries, and whether any retry is ever allowed for fire-and-forget | one retry, reconcile first, none for fire-and-forget | T9 |
| O-8 | Source granularity (one source per resource versus per device) and the blocking blast radius the kernel rule implies | one source per resource | T4 |
| O-9 | The TV input model: three fixed slots, versus a kernel proposal for resource revisions (FW-4) | three fixed slots | T4 |
| O-10 | Whether to add a blind, withheld case set for the pre-registration, and its size | yes, a small set (about 15 cases) | T0 |
| O-11 | Names and locations (`everyday/`, `sources/ha_sim*.py`, `tests/everyday/`), and where the design record lives (`docs/everyday/`) | as written here | T0 |
| O-12 | Default values | authorization window 30 s; settle windows TV 15 s and lamp 5 s; clock-skew margin ε 2 s; kernel TTL 120 s; one automatic retry | T1 |
| O-13 | Update `docs/STATUS.md` rows (Everyday 0.1: design approved) in the same PR that records approval | yes | T0 |

Also carried from `docs/STATUS.md` and **not decided here**: real principals and authentication, the final
sensitive/consequential classification, security-critical actions, the live read-only entry gate, retention and law.

## 9. Small implementation task breakdown (dependency order)

Each task is a separate commit, keeps the kernel diff empty, and ends with all prior tests green. No code is written
until you approve this design.

| # | Task | Depends on | Output |
|---|---|---|---|
| T0 | Pre-registration: commit the design record, the case list (A–F) and a sha256 manifest; optional withheld set; decide O-10, O-11, O-13 | approval | docs and test skeleton, no behavior |
| T1 | Contract types: closed capability enum, request/authorization/command/outcome/refusal types, typed `OutboundQuery`; boundary tests 1–5 | T0 | `everyday/contract.py` |
| T2 | Capability registry and the `NEVER_REGISTERED` deny list; static unlock scan (A4, A5) | T1 | `everyday/registry.py` |
| T3 | Execution log: append-only, hash-chained, own store, replay (F3, F4) | T1 | `everyday/log.py` |
| T4 | Simulated Home Assistant: states, services, four device profiles, phases, renames, forged state, a fidelity checklist test; kernel resource/source/mapping/conformance harness for the three resources | T0 | `tests/everyday/sim_ha/`, world fixture |
| T5 | HA wire adapter: parse state JSON to claims (`last_reported`, `codes`); adapter fingerprint and rename tests (D6–D9) | T4 | `sources/ha_sim.py` |
| T6 | Simulated authorization policy, principals, channels, pause, nonce and window (B1–B10, A6–A8) | T1, T2 | `everyday/policy.py` |
| T7 | HA command translator and `Actuator` port; closed table; the simulator logs every call (A1–A3, AC4) | T2, T4 | `sources/ha_sim_commands.py` |
| T8 | Lifecycle engine: request to issued, write-ahead record, lapse rules, restart (B6–B8, F7) | T3, T6, T7 | `everyday/engine.py` |
| T9 | Outcome verifier and kernel reader: the qualify rule, verdict table, settle windows, silent-staleness note; reconcile and retry (C1–C12, D1–D5, D10–D14) | T5, T8 | `everyday/verify.py`, `kernel_reader.py` |
| T10 | Lookup seam: types, null provider, fixture provider, minimizer, network-blocked test (E1–E8) | T1 | `everyday/lookup.py` |
| T11 | Randomized seeded fault run, mutation catalogue (about 25 mutants), determinism, full acceptance report (AC1–AC12) | T9, T10 | tests, `tools/mutation_check.py` entries |
| T12 | Report in `docs/everyday/`, `docs/STATUS.md` update, draft PR; stop for owner review | T11 | docs |

```mermaid
flowchart LR
  T0 --> T1 --> T2 --> T6 --> T8
  T0 --> T4 --> T5 --> T9
  T1 --> T3 --> T8
  T2 --> T7
  T4 --> T7 --> T8 --> T9 --> T11 --> T12
  T1 --> T10 --> T11
```

## 10. Risks and what this design deliberately does not do

- It does **not** make simulation evidence about the real world. A simulated pass shows that command and outcome stay
  separate records, not that verification holds against a physical device (VISION §14).
- A simulated Home Assistant can only be as faithful as its checklist. The fidelity facts come from research of the
  current Home Assistant documentation and source, with a few items unverified (for example, `select_source` outside the
  source list), recorded as simulator parameters rather than assumptions.
- The kernel's blocking rule (one bad payload blocks every target of its source) is the main fragility. The design
  limits it with one source per resource and surfaces it, rather than asking for a kernel change.
- Proposals for **separate** kernel proposals (not made here): a distinct "source unavailable" status, per-claim
  assumedness, text/datetime value types, and dynamic enum labels. None is needed for 0.1.
