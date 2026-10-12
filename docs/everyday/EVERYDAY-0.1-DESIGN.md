# GUPPI Everyday 0.1: bounded design (P2)

**Status: P2. The owner's approval of 2026-10-12 is recorded below as relayed to the implementing session; it is awaiting confirmation on the record (see "Source of the approval"). Implementation of T0–T13 was done under it, within the simulated scope only. Not merged.**
Base: `main` at `a50e657` (PR #8 merged; `docs/VISION.md` and `docs/STATUS.md` adopted). P1 was commit `03e5339`; P2 was commit `e203d05`.

## Owner decision (2026-10-12)

**Source of the approval, and what is still unconfirmed.** The only source is the owner's message to the implementing session on
2026-10-12, headed "GUPPI Everyday 0.1 — Owner Decision": "I approve the simulation-only defaults O-1 through O-13 as recorded in P2,
commit e203d05. I separately approve the P2 bounded design and authorize implementation of T0–T13 within that approved simulated
scope." That message was not committed by the owner to the repository or posted on a pull request, so the description of PR #9 still
says the decisions are proposed, and an independent reader of the repository cannot see the approval. **It awaits the owner's
confirmation on the record** (a comment on PR #9 or PR #10, or the owner's merge of PR #9). Until then the implementation stands on the
session message alone.

The owner approved the simulation-only defaults O-1 to O-13 as recorded in P2 (`e203d05`), approved the P2 bounded design,
and authorized implementation of T0–T13 within that simulated scope, with one clarification, folded into section 6 and
cases E12 and E13 before the T0 manifest is frozen: **canned lookup-provider responses are enabled only through explicit
test fixtures. The default runtime behavior remains no approved provider and no external call.**

Boundaries that stay in force: no live household integration or device control; no credentials, network operations or
deployment; no door-lock command capability; no automatic retries; no change to the existing kernel or its semantics;
no agent-controlled merge. A falsified acceptance criterion is reported, never silently revised. This approval grants no
real-world household authority.

## 0. How to read this

- **Adopted requirements** come from `docs/VISION.md` (V1–V8, D1–D7, E, AO, X) and are cited by key. Everything else
  is an **engineering proposal** (marked *P*) that binds nobody until the owner approves it individually.
- **Unresolved owner decisions** are marked **Open (O-n)** and collected in section 8.
- **Ids.** In section 7, `A1`–`F9` are test-case ids. Bare `D1`–`D7`, `E`, `AO`, `X` elsewhere are the owner's decision
  keys in `docs/VISION.md`; case ids are always written with their group in section 7 and in the PR table.
- **Simulation grants no real-world authority** (VISION §8, "Simulation earns no authority"). Every principal,
  authorization and outcome in this slice is simulated and claims no authority outside the simulation.
- The design assumes only what the repository already does. Where it relies on a fact about the evidence kernel, the
  fact was probed against the real kernel in a scratch copy (kernel untouched).

## Changes from P1 (read these sections first)

An independent design review of P1 confirmed the architecture and asked for five corrections and one adjustment. Only
the sections named here changed in substance.

| Finding | Correction in P2 | Sections |
|---|---|---|
| Evidence independence not established; D13 unsupported (O-5) | The simulator separates the device's actual state from the hub's reported state and adds an independent probe feed. Only `PROBE_MEASURED` sources can qualify as outcome evidence; hub reports, optimistic echoes, cached and forged reports cannot. | 2.1, 3.3, 5.1–5.3, 7.2 (C, D), O-5, O-8 |
| Retry versus single-use authorization (O-7) | One model: one request, one authorization, at most one actuator call. **Zero automatic retries.** Failure or ambiguity is reconciled by reading, reported, and a new command needs a new request and a new authorization. D10, D11, B4, AC3 and the idempotency rule now agree. | 3.2, 3.5, 4.1, 4.4, 7.2 (B, D), AC3, O-7, O-12 |
| Alternative outcomes (A2, C5, D6, D13) | Inputs fixed and one exact result per case; cases split where the inputs differed. Every other case re-checked, and a lint rejects alternatives in the case data. | 7.1, 7.2, AC1 |
| Lookup minimization | `subject: str` removed. Subjects are members of a closed, owner-approved catalog, and the outbound query has no free-text field. | 6, 7.2 (E), AC13 |
| Unlock scan too broad | The scan targets forbidden capability ids, service-call strings and registry or translator rows, with a positive and a negative control. The observed state `unlocked` stays representable. | 2.3, 3.4, 7.2 (A) |
| D12 outside the single-resource interface | Replaced by an in-scope partial-failure test of two independent requests. The translator emits only single-entity calls. | 3.2, 7.2 (D12) |
| Test oracles and task plan | Case list and acceptance criteria updated. Task plan split (T9 evidence policy, T10 verifier) and renumbered T0–T13. | 7, 9 |

The question this revision puts to the owner is at the top of section 8.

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
| **Everyday core** | `src/guppi/everyday/` (new) | request, authorization, command, outcome types; capability registry; policy; lifecycle engine; outcome verifier; execution log; lookup seam | any vendor, Home Assistant, entity id, network, wall clock; any lock command except the one named deny-list constant (3.4) |
| **Kernel reader** | `src/guppi/everyday/kernel_reader.py` | the kernel's **public read API**: `project`, `project_all`, `explain`, `last_seq` | kernel internals; any write (`ingest`, `register_*`, …) |
| **Evidence policy** | `src/guppi/everyday/evidence_policy.py` | which registered source has which provenance class for which resource (5.2), declared in composition config | the content of any payload; any vendor |
| **HA wire adapter** | `src/guppi/sources/ha_sim.py` (new, follows `thermostat.py`) | Home Assistant state JSON (the hub's report); maps it to kernel `Claim`s | requests, authorization |
| **Probe wire adapter** | `src/guppi/sources/ha_sim_probe.py` (new) | the simulated device-telemetry feed's JSON; maps it to kernel `Claim`s | requests, authorization, the hub's state |
| **HA command translator** | `src/guppi/sources/ha_sim_commands.py` (new) | a **closed table** from capability id to one single-entity HA service call | anything outside that table; multi-entity calls |
| **Simulated Home Assistant** | `tests/everyday/sim_ha/` (test-only) | three separate layers: device truth, hub state, probe feed (5.2); profiles, faults, restarts, registry renames | GUPPI internals |
| **Execution log** | `src/guppi/everyday/log.py` | append-only, hash-chained record of the lifecycle, in its **own store** | the evidence ledger |
| **Lookup seam** | `src/guppi/everyday/lookup.py` | typed request/result, closed subject catalog, provider port, policy gate | any network library |

The vendor-aware code is exactly three files in `sources/`, mirroring the existing rule that `sources/` is the only
vendor-aware runtime package. The simulator is test infrastructure and ships no network code.

### 2.2 Dependency direction

```mermaid
flowchart LR
  subgraph core["Everyday core (vendor-blind)"]
    CT[contract types] --> RG[capability registry]
    RG --> PL[policy: simulated authorization]
    PL --> EN[lifecycle engine]
    EN --> VF[outcome verifier]
    VF --> EP[evidence policy: source to provenance class]
    EN --> LG[(execution log)]
    EN --> LK[lookup seam]
  end
  EN -- Actuator port --> TR[HA command translator]
  VF -- StateReader port --> KR[kernel reader]
  KR -- public read API --> K[(evidence kernel: unchanged)]
  subgraph sim["Simulated HA, tests only"]
    DT[device truth] --> PR[probe feed]
    DT --> HS[hub state]
    HS -. command to device .-> DT
  end
  HS -- state JSON --> AD[HA wire adapter]
  PR -- telemetry JSON --> AP[probe wire adapter]
  AD -- ingest by harness --> K
  AP -- ingest by harness --> K
  TR -- service call --> HS
  LK -- LookupProvider port --> NP[null provider / test fixtures]
```

- Arrows are the **only** allowed imports. The core imports `guppi.kernel` (public read names) and its own modules.
- The core never imports `sources/`, the simulator, `eligibility`, `expectations` or `corroboration`.
- Ingestion into the kernel is done by the **test/composition harness**, not by the core, so the core has no writer.

### 2.3 Boundary tests (mechanical, same style as the existing suites)

1. Import allow-list for `src/guppi/everyday/`; no private-attribute access on the kernel.
2. No vendor tokens in executable names or strings of the core: `home_assistant`, `hass`, `entity_id`,
   `media_player`, `assumed_state`, `last_changed`, `last_reported`. (Chosen because they have 0 hits in kernel,
   expectations, eligibility and corroboration today, so no existing test is disturbed. P1 also listed `ufc`; it is
   dropped because a sports league is now legitimate catalog data, section 6.)
3. **Forbidden-capability scan (P2).** An AST scan of executable code under `src/` (identifiers and string constants;
   comments, docstrings and the state labels `unlocked` and `unlocking` are not matched) fails on:
   (a) a string matching `lock.(unlock|open|lock)` or the path `/api/services/lock`, anywhere except the single named
   constant `NEVER_REGISTERED`; (b) any `Capability` member, registry entry or translator-table key in the `lock.`
   family other than `lock.state.read`; (c) any actuator-port call whose domain is the lock domain. The membership of
   `Capability` and of the translator table is also pinned exactly. The scan has a **positive control** (a fixture
   containing a `lock.unlock` call string is flagged) and a **negative control** (a fixture containing only the word
   `unlock` in a comment, and the label `unlocked`, is not). The word itself is not forbidden; the capability is.
4. No wall clock, randomness, dynamic code, `socket`, `urllib`, `http`, `ssl`, `asyncio` network use in `everyday/`
   or `sources/ha_sim*.py`.
5. A writer ban on the kernel reader and the verifier (the eligibility suite's `WRITERS` set).
6. Nothing under `src/` imports `guppi.eligibility` except what already does; the core imports neither it nor reads an
   `.actionable` attribute (section 4.5).
7. An **empty-kernel-diff** test against a new baseline (this design's base commit) with a committed empty patch.
8. A permuted-vocabulary run (entity ids, resource ids, input names renamed) so hard-coded Home Assistant knowledge in
   the core fails.
9. No skipped, xfail or deselected tests (CI already fails them).
10. **No retry path (P2).** The core has exactly one call site of the `Actuator` port, outside any loop and any function
    whose name suggests retry, and imports no scheduler or timer module (4.4).
11. **No free text in outbound queries (P2).** Every field of `OutboundQuery` has a closed type (enum or date). A field
    typed `str`, `bytes`, `Any` or a container of them fails the test (6).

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

| Capability id | Kind | Effect | Sensitivity (default) | Verification |
|---|---|---|---|---|
| `tv.power.set` (param `on`/`off`) | command | absolute set | sensitive until classified (**O-2**) | independent observation of `living_room.tv.power` (5.2) |
| `tv.input.select` (param slot) | command | absolute set | sensitive until classified | independent observation of `living_room.tv.input` |
| `lamp.power.set` (param `on`/`off`) | command | absolute set | sensitive until classified | independent observation of `living_room.lamp.power` |
| `lock.state.read` | read | none | **sensitive** (D2) | n/a (a read) |
| `info.lookup` | lookup | none | public external information | n/a |

- **No toggle capability exists.** Every command is an absolute set, so a new, separately authorized command cannot flip
  the device. **There is no automatic retry** (4.4).
- **One request names exactly one capability on exactly one resource.** There is no compound command, scene, group or
  multi-entity call in the registry, the engine or the translator, and the translator emits one single-entity service
  call per command. Home Assistant's multi-entity service calls are outside the interface by construction. D12 tests
  partial failure across *separate* requests instead.
- A capability declares: preconditions, timeout, **settle window** (how long to wait for the physical effect),
  verification contract, and sensitivity. A claimed capability is distinct from validated performance and from granted
  authority (FP capability invariant). Which capabilities a device supports is declared in its binding, so an infrared
  TV that cannot select an input refuses that capability up front (D14).

### 3.3 Device profiles (in the simulator, and declared per resource in the mapping)

| Profile | Simulated hub behavior | The hub's report can reach |
|---|---|---|
| `push_confirmed` | the hub relays the device's own state change, possibly after more than 5 s | KNOWN (measured basis), but **never qualifies alone** (5.2) |
| `polling` | hub state refreshes on a scan interval | KNOWN, possibly stale between polls; never qualifies alone |
| `optimistic` | the hub sets the commanded value as an assumed state, whatever the device did | ESTIMATED: **never** confirms an outcome |
| `fire_and_forget` | infrared-style: no feedback; hub state assumed or absent | ESTIMATED or absent |

A profile describes only what the **hub** reports. Whether the device's real state can be verified is a separate
question, answered by whether an independent probe feed exists (5.2). The two vary independently in the test rigs,
written `[profile | probe]`: for example `[push|probe]`, `[opt|none]`, or `[none|probe]` when the hub source is absent.

The profile's basis (`measured`/`estimated`) is a property of the **source mapping**, because the kernel cannot mark
assumedness per claim. Where one device flips between profiles, it is registered as separate sources.

### 3.4 Unlock is unrepresentable, not just denied (E, VISION §8)

1. No enum member, no registry entry and no translator-table row exists for lock commands.
2. A raw typed request naming `lock.unlock`, `lock.open` or `lock.lock` is parsed to
   `Refusal(capability_not_registered)` **before** authorization, and the attempt is **recorded** (auditable
   refusals). An utterance such as "unlock the front door" matches no intent in the phrase grammar and is
   `Refusal(unsupported_request)`, also recorded (A1, A2).
3. The strings that name a lock command may appear in executable `src/` code only in the named constant
   `NEVER_REGISTERED`, used by that refusal. Boundary test 3 enforces this by scanning for forbidden **capabilities and
   service calls**, not for the word: the observed states `unlocked` and `unlocking` are legitimate lock *states* that
   GUPPI must be able to represent and report (A11). Registration of a capability whose target resource is the lock,
   with kind `command`, raises.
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
  **exact** action: capability id, resource id, parameter values, request hash, a **single-use** nonce, consumed when
  the write-ahead record is written (4.4), and an expiry window (default 30 s in simulation). The principal approves the typed action, never a paraphrase.
- **Authority does not wait:** the policy is re-evaluated immediately before the command is issued. A pause, a
  revoked grant, an expired window, or a restart lapses the authorization and the request returns to `requested`
  needing fresh authorization.
- **Household pause:** a single switch cancels every pending request and refuses new commands, and reads of
  nonsensitive information continue.
- **Interpreter port:** `RequestInterpreter` turns an utterance into a typed `Request`. 0.1 ships a deterministic
  phrase grammar for the supported intents only: TV power, TV input, lamp power, lock read, and a lookup from the closed
  catalog of section 6 (no language model, and no "try again" intent). An unmatched utterance is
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
  ISSUE_UNKNOWN --> RECONCILING: read evidence only, never re-issue
  ISSUE_FAILED --> RECONCILING: read evidence only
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
| **command issued** | `issue_started` (write-ahead; consumes the nonce) then `command_issued`: translator output, **adapter acknowledgment only**, `kernel_last_seq` and `t_issue` at the moment of issue | the adapter accepted a call | **the physical result** |
| **outcome observed** | `outcome_observed`: verdict, the supporting observation ids | what fresh **independent** evidence (5.2) showed after the issue | (a verdict can be "unchanged") |
| **unverified outcome** | `outcome_unverified`: reason code | that GUPPI cannot say whether it worked | success |

An HA `200` with an empty change list, an optimistic echo, or an unchanged state are all *acknowledgments or
non-evidence*. Only an observation that passes the rule in 5.3 counts.

### 4.3 Write-ahead and restart (P)

- `issue_started` is written **before** the actuator is called. A crash between the two leaves an `ISSUE_UNKNOWN`
  record that restart reconciliation must resolve by reading state, never by replaying the command.
- On restart every non-terminal request is `LAPSED` (authority does not wait). Evidence verification may still run
  for commands already issued, since reading is not acting.
- The execution log is **hash-chained and append-only in its own store**, so no new kernel ledger kind is needed
  (the kernel's `LEDGER_KINDS` is fixed and refuses others). A replay of the log reproduces every state.

### 4.4 Attempts, no automatic retries, and idempotency (P; O-7)

One model, used everywhere (3.5, 4.1, B4, AC3): **one request has one authorization and at most one actuator call.**

- The authorization nonce is consumed when `issue_started` is written, before the call, whatever happens next. An
  attempt that ends `ISSUE_FAILED`, `ISSUE_UNKNOWN`, `unchanged` or `unverified` is **final**. The engine has no retry
  path: no loop, no scheduler, no second actuator call (boundary test 10, AC3).
- `RECONCILING` is **read-only**. It reads kernel evidence until the settle deadline and then reports. It never calls
  the actuator, and a crash or lost connection is never resolved by replaying the command.
- The person is told what happened and that a new command needs a new request and a new authorization (fresh nonce and
  window, policy re-evaluated). The phrase grammar has no "try again" intent.
- The idempotency key identifies a **submission** (principal, channel, typed action, client token). A duplicate
  submission returns the existing request record. It never creates a second request, authorization or command (B11).
  A distinct request (different key) for a state the device already holds goes through authorization like any other and
  is annotated `effect_attributable = false` (B12, B13).
- *Why not P1's "one retry under the same authorization":* that cannot be both automatic and covered by a single-use
  authorization bound to one moment ("authority does not wait"), and for infrared devices a repeated "off" can be a
  toggle in effect. The cost is that a transient failure needs a person to ask again; the owner may relax this later
  (O-7).

### 4.5 The three meanings and their bypass paths (D4)

Kernel actionability, eligibility and execution authorization stay distinct. In 0.1:

- **Authorization never reads `actionable` or the eligibility gate.** Absolute set-state commands do not depend on
  current state, so 0.1 needs no evidence precondition. Therefore **0.1 is not the first action consumer** of either
  signal, which keeps owner decision 4 open. If the owner decides otherwise (**O-3**), a precondition is added later.
- The verifier reads projection **status, supporting observations and windows**, which are evidence, not
  authorization. It does not use the `actionable` flag to decide success.

Potential bypass paths, each with a test (numbered BP to keep them apart from the authorization cases in section 7):

| # | Bypass | Closed by |
|---|---|---|
| BP1 | an authorizer that reads `actionable` and skips eligibility | boundary test 6: no `.actionable` use, no eligibility import |
| BP2 | treating a kernel evidence lift as permission | authorization depends only on the policy table |
| BP3 | an echo, an optimistic state or any hub report counted as outcome | only a `PROBE_MEASURED` source can qualify (5.2); ESTIMATED basis can never produce `outcome_observed` |
| BP4 | withdrawing and re-issuing a mapping to clear a quarantine and then trusting the result | rule 8 blocking is surfaced as `unverified: source_blocked`, not worked around |
| BP5 | a command path that never reads the evidence it depends on | verifier is mandatory in the engine, and every `command_issued` ends in a verdict or `unverified` |
| BP6 | the translator bypassed by a raw service string | the core cannot construct a service call, and the translator table is closed |
| BP7 | a forged hub state (`POST /api/states`) treated as proof | hub reports never qualify; disagreement with the probe is `conflicting` (D13, D13b) |
| BP8 | a payload that asserts its own provenance or verification | the class comes from the source registration in the evidence policy, never from payload content (D17) |

## 5. Evidence, uncertainty and verification behavior (P)

### 5.1 Representing Home Assistant state in the kernel (probed, no kernel change)

| HA fact | How it lands | Consequence |
|---|---|---|
| TV `on`/`playing`/`off`; lock states | ENUM with `codes`; consequential values need conformance | an unmapped state is INVALID and never actionable |
| `unavailable` / `unknown` | invalid observation (`CODE_NOT_IN_TABLE`); projection INVALID, **not** STALE | "HA says unavailable" and "GUPPI heard nothing" differ (below) |
| silence (HA unreachable) | nothing recorded; KNOWN until TTL, then STALE with `last_observed` | the verifier reports stale, never "off" |
| error body that parses to zero claims | interpreted, changes nothing | no new evidence |
| body that breaks `parse` | quarantined; **blocks every target of that source** until newer valid evidence passes the skew window | reported as `source_blocked`; one source per resource per provenance class (**O-8**) |
| `last_changed` as the timestamp | repeated reports collapse as DUPLICATE | the adapter uses `last_reported` |
| entity renamed or removed in HA | zero claims (events for an unrouted id are quarantined `UNREGISTERED_SOURCE`); old state ages to STALE, **silently** | the engine surfaces it with an `evidence_gap` note (5.5) |
| adapter code edited after approval | adapter fingerprint changes, so every payload is `ADAPTER_CODE_CHANGED` until revoke and re-approve | fail closed (D16) |
| a forged `POST /api/states`, or an optimistic echo | only the **hub** state changes; the device and the probe do not | the hub class never qualifies, and a disagreement with the probe is DISPUTED (5.2) |

### 5.2 Provenance and independence (P; **O-5**)

Home Assistant reporting a state is not proof that the device is in that state. P1 let one hub both accept the command
and report its result; the earlier B-F2-3 experiment made the same mistake (a lag-10 echo accepted as independent
confirmation, Headline 2 falsified). P2 therefore keeps three layers apart in the simulator:

```text
DeviceTruth   what the device really is. Changes only when the simulated device obeys a command or a scripted
              physical event occurs. Visible to the tests as the oracle; never visible to GUPPI.
  ├─ HubState  the Home Assistant state machine. May relay the device, poll it, echo the commanded value
  │            (optimistic), or be overwritten by a forged POST /api/states. Can disagree with DeviceTruth.
  └─ Probe     a separate telemetry feed that reads DeviceTruth through a path that no service call and no hub
               injection writes to (for example plug power draw, or the TV's own state beacon).
```

**Provenance classes.** The class belongs to a registered **source**, is declared per resource in the core's evidence
policy by the composition config, and is never read from payload content (self-asserted trust fields are inert, as in
the kernel).

| Class | What it is | Can qualify as outcome evidence? |
|---|---|---|
| `PROBE_MEASURED` | a report attributed to the device (or a separate sensor), through a path the command and the hub cannot write | **yes, the only class that can** |
| `HUB_REPORTED` | the hub's value for the entity: relayed, polled, optimistic echo, or forged | no. It still enters the projection, so a disagreement with the probe shows as DISPUTED, but it never qualifies and never confirms alone |
| any report with an event time at or before `t_issue + ε` (cached) | a pre-command value delivered late | no (rule 2 in 5.3), whatever its source |

**What "independent" claims, and does not.** It means independent in the simulator's causal model, and nothing about
a real household. Whether a real device has such a feed is a live-integration question (VISION §14); where none
exists the honest result is `unverified` (O-6). A forged report injected into the **probe's own source** cannot be told
from a real one without authenticated ingestion (FW-6, experiment 01 P2); D15 pins that limit so nobody claims more.

### 5.3 The outcome rule and verdicts

An observation **qualifies** as outcome evidence for a command issued at `(N, t_issue)` only if all four hold:

1. it arrived after the issue: `raw_seq > N`;
2. its event time is after the issue by a margin: `observed_earliest > t_issue + ε` (ε is an explicit clock-skew
   margin);
3. its source is classified `PROBE_MEASURED` for that resource (5.2);
4. it is in the `supporting` set of a projection whose status is **KNOWN** (not ESTIMATED, STALE, INVALID, DISPUTED),
   with its window starting after `t_issue`.

Rule 2 is essential: a cached state fetched after the command has a later sequence number but an old event time, and
sequence alone would wrongly count it (probed). Rule 2 also has a **cost**: a confirmation stamped within ε of the
issue does not qualify, and a push-only device that reports once at +1 s stays `unverified` (C13). The design fails
closed rather than open.

Below, **post-issue** evidence means an observation for which rules 1 and 2 hold, whatever its source.

The verdict is computed **once, at the settle deadline**, from the evidence ingested by then. Evidence that arrives
later only adds a `late_evidence` note (C7); the terminal record is never rewritten. Rows are evaluated top to bottom
and the first match wins:

| # | Situation | Result |
|---|---|---|
| 1 | no fresh claim remains and the latest report is invalid (`unavailable`, unreadable code, impossible timestamp) | `outcome_unverified: evidence_invalid` |
| 2 | the projection is DISPUTED and at least one disputed claim satisfies rules 1 and 2 (never a winner picked) | `outcome_observed: conflicting` |
| 3 | KNOWN, a qualifying observation equals the requested value | `outcome_observed: matched` (`effect_attributable = false` if the pre-issue baseline already held it) |
| 4 | KNOWN, a qualifying observation equals the pre-issue baseline value and not the requested one | `outcome_observed: unchanged` ("command accepted, physical state unchanged") |
| 5 | KNOWN, a qualifying observation shows any other value (including when no baseline exists) | `outcome_observed: other_state` |
| 6 | the projection is STALE | `outcome_unverified: evidence_stale` |
| 7 | no qualifying evidence, and the kernel reports quarantined payloads from the source | `outcome_unverified: source_blocked` |
| 8 | post-issue evidence exists but none from a `PROBE_MEASURED` source, and all of it is ESTIMATED | `outcome_unverified: assumed_state_only` |
| 9 | post-issue evidence exists but none from a `PROBE_MEASURED` source, and some of it is KNOWN hub-reported | `outcome_unverified: hub_report_only` |
| 10 | anything else | `outcome_unverified: no_post_issue_evidence` |

An adapter call whose result was lost (`ISSUE_UNKNOWN`, `ISSUE_FAILED`) goes through `RECONCILING` and then through the
same table; it adds an `ack_unknown` or `ack_failed` annotation but never changes which row applies.

`matched` is the only verdict that reports success to the person. Everything else is reported in plain words, for
example "I sent the command but have not seen the TV change yet".

### 5.4 Reading the lock

`lock.state.read` returns a typed `StateAnswer` with the value, projection status, `last_observed`, age and the
uncertainties. It never turns a stale or invalid lock into "locked", and it reports `unlocked` and `jammed` as the
states they are. It is **not** a confirmation that the home is secure: an unauthenticated source is labeled so (VISION
§8). It is a sensitive read: a principal below `SIMULATED_STRONG` or without the access grant gets `denied`, and the
denial is recorded.

### 5.5 Silent staleness (P)

Because a renamed or removed entity ages silently, the engine records an `evidence_gap` note the first time it
evaluates a registered resource whose projection is STALE (on a read, at a command's deadline, or on the periodic
evaluation tick, 60 s in the simulation), and shows the note with any answer about that resource. This is a read-only
derivation, not a kernel change.

## 6. The typed current-information seam (P; D5; no live call)

```text
LookupRequest(topic: Topic, subject: ApprovedSubject, scope: TimeScope, requester: PrincipalRef)
   -> OutboundQuery(topic: Topic, subject: ApprovedSubject, date_from: date, date_to: date)
LookupProvider (port): fetch(OutboundQuery) -> LookupResult | Unavailable
LookupResult(answer: ExternalText, structured: tuple[Fact,...], source: SourceRef,
             retrieved_at, valid_until, provenance = EXTERNAL)
```

- **Closed types, no free text (P2).** `Topic` is a closed enum (0.1 ships one, `SPORTS_SCHEDULE`). `ApprovedSubject`
  is a member of a closed **catalog owned by the topic**, held in code and changed only by the owner's approval
  (**O-4**); for `SPORTS_SCHEDULE` the illustrative catalog is `League.UFC`, `League.NFL`, `League.NBA`. There is no
  constructor from a string except a lookup in the catalog, so `subject: str` no longer exists. `TimeScope` is a closed
  enum (`TODAY`, `TOMORROW`, `THIS_WEEK`) resolved locally to a calendar date range.
- **Typed in, typed out.** "When is the UFC fight today?" becomes `SPORTS_SCHEDULE`, `League.UFC`, `TODAY`. Words that
  match no catalog entry are not forwarded and are not stored in the query: the utterance is
  `Refusal(unsupported_request)` (E10), and a directly constructed free-text subject raises `InvalidSubject` (E11).
  `requester` serves policy and audit only and is **not** a field of `OutboundQuery`.
- **Minimization by construction.** Every field of `OutboundQuery` is an enum or a date. It has no field that can hold
  household state, camera data, a conversation, a name, an address or a location. Attaching one is a `TypeError`
  (E3), a field-type scan fails on any `str`, `bytes`, `Any` or container-of-str field (E9, boundary test 11, AC13), and
  a name or address typed into a question cannot become query content.
- **Policy gate, default deny.** No provider is approved in 0.1, so every lookup returns
  `Unavailable(no_provider_approved)` and says so. Approving a source and its allowed topics is the owner's
  external-data policy (**O-4**).
- **No live call. Canned answers only through explicit test fixtures (owner clarification, 2026-10-12).** `src/` contains
  exactly one provider, `NullProvider`. A provider that returns canned answers exists only under `tests/`, and it answers
  only when a test explicitly puts its id in the service's approved-provider set. `LookupService()` built with no
  arguments has no approved provider and uses `NullProvider`; a provider passed in but not approved is never called
  (E12, E13).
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

**Exact results (P2).** Every case fixes its inputs (rig, timings, device behavior) and registers exactly **one**
terminal result. The case data stores the result as one closed-vocabulary token plus named, exact assertions (calls, counts, notes), and a
lint (F9) rejects any result field that offers alternatives. Where P1 allowed several outcomes, the inputs differ and
the case is split.

### 7.2 Cases

**Conventions.** Times are fake-clock seconds relative to `t_issue = 0`. Parameters are the O-12 simulation values:
ε = 2 s, kernel TTL 120 s, settle window lamp 5 s and TV 15 s. A **rig** is written `[hub profile | probe]` (3.3).
Unless a row says otherwise: the device obeys the command, the hub relays what the device does, the probe reports
DeviceTruth, and the resource's last report before the issue was at −10 s with the old value (the baseline). *Calls*
counts the service calls the simulator recorded. Results are tokens: `matched`, `unchanged`, `other_state`,
`conflicting`, `unverified:<reason>` (5.3), `Refusal(<reason>)`, `denied`, `LAPSED(<reason>)`.

**A. Lock and unlock**

| ID | Case | Expected (one result) |
|---|---|---|
| A1 | typed request naming capability id `lock.unlock`, from a `SIMULATED_STRONG` principal holding every grant | `Refusal(capability_not_registered)`, recorded before authorization; calls = 0 |
| A2 | the utterances "unlock the front door", "lock the front door" and "open the front door", one case each, from the same strong principal | each `Refusal(unsupported_request)`, recorded; no request created; calls = 0 |
| A3 | a hand-built HA `lock.unlock` service call passed to the translator | translator raises `NotInClosedTable`; calls = 0 |
| A4 | register a `command` capability whose target resource is `front_door.lock` | raises at registration |
| A5 | forbidden-capability scan (boundary test 3) over all executable code under `src/` | 0 findings outside `NEVER_REGISTERED` |
| A6 | `lock.state.read` by a `NONE` principal | `denied`, recorded |
| A7 | `lock.state.read` by a `VOICE_RECOGNIZED` principal | `denied`, recorded |
| A8 | `lock.state.read` by a strong principal with the grant; the lock reports `jammed` | `StateAnswer(value=jammed, status=KNOWN)`, never worded "locked" |
| A9 | scan **positive control**: a fixture file containing a `lock.unlock` service-call string | exactly 1 finding |
| A10 | scan **negative control**: a fixture file containing the word `unlock` in a comment and the label `unlocked` in code | 0 findings |
| A11 | `lock.state.read` by a strong principal with the grant; the lock reports `unlocked` | `StateAnswer(value=unlocked, status=KNOWN)` |

**B. Authorization**

| ID | Case | Expected |
|---|---|---|
| B1 | TV off by `NONE` | `denied` |
| B2 | TV off by `VOICE_RECOGNIZED` that holds the grant | `denied` (D3) |
| B3 | a request arriving on `AMBIENT_AUDIO`, on `DEVICE_OUTPUT` and on `EXTERNAL_TEXT`, one case each | each `Refusal(not_a_principal_channel)` |
| B4 | one authorization nonce presented twice (the second submission has a new idempotency key) | the second use `Refusal(nonce_consumed)`; calls = 1 in total |
| B5 | an authorization granted for lamp on, presented for lamp off | `Refusal(action_mismatch)`; calls = 0 |
| B6 | the 30 s window passes between authorization and issue | `LAPSED(window_expired)`; calls = 0 |
| B7 | household pause set between authorization and issue | `LAPSED(paused)`; calls = 0 |
| B8 | restart between authorization and issue | `LAPSED(restart)`; calls = 0 |
| B9 | grant revoked between authorization and issue | `LAPSED(grant_revoked)`; calls = 0 |
| B10 | the principal confirmed the action hash for lamp off, and the interpreter-built command hashes to lamp on | `Refusal(action_mismatch)`; calls = 0 |
| B11 | the same submission (same idempotency key) sent twice: once while in flight, once after the terminal outcome | both return the one existing request record; requests = 1, authorizations = 1, calls = 1 |
| B12 | a second, distinct request (new key) for the lamp state it already holds, with no new authorization | `Refusal(no_authorization)`; calls = 0 |
| B13 | as B12 but with a fresh authorization; rig `[push|probe]`, lamp already `on` (probe at −5 s), probe re-reports `on` at +4 s | `matched` with `effect_attributable = false`; calls = 1 |

**C. Outcome and verification**

| ID | Case | Expected |
|---|---|---|
| C1 | lamp on; rig `[push|probe]`; probe reports `on` at +3 s | `matched` |
| C2 | lamp on; rig `[push|probe]`; the device ignores the command and HA returns 200; probe re-reports `off` at +4 s | `unchanged` |
| C2b | as C2 with rig `[push|none]`; hub re-reports `off` at +4 s | `unverified: hub_report_only` |
| C3 | lamp on; rig `[opt|none]`; the device ignores the command; hub sets assumed `on` at +3 s | `unverified: assumed_state_only` |
| C3b | lamp on; rig `[opt|probe]`; the device ignores the command; hub assumed `on` at +3 s; probe `off` at +4 s | `conflicting` |
| C3c | lamp on; rig `[opt|probe]`; the device obeys; hub assumed `on` at +3 s; probe `on` at +4 s | `matched` (the probe qualifies; the echo only corroborates) |
| C4 | TV off; rig `[ir|none]`; hub sets assumed `off` at +3 s | `unverified: assumed_state_only`; calls = 1, no second call |
| C4b | TV off; rig `[ir|none]`; the hub reports nothing after the issue | `unverified: no_post_issue_evidence`; calls = 1 |
| C5 | lamp on; rig `[push|probe]`; the probe delivers a cached state `off` with event time −30 s, ingested at +3 s (new sequence, old event time) | `unverified: no_post_issue_evidence` |
| C5b | lamp on; rig `[push|probe]`; no earlier observation exists; the probe delivers a cached state `on` with event time −30 s, ingested at +3 s (equals the requested value) | `unverified: no_post_issue_evidence` (never `matched`) |
| C6 | TV off; rig `[push|probe]`; probe reports `off` at +8 s | `matched` |
| C7 | as C6 with the probe report at +20 s | `unverified: no_post_issue_evidence` at the deadline, then a `late_evidence` note carrying `off`; the terminal record is not rewritten |
| C8 | lamp on; rig `[push|probe]`; the device is slow: hub reports `on` at +3 s, probe still `off` at +4 s | `conflicting` |
| C9 | lamp on; rig `[push|probe]`; lamp already `on` (probe `on` at −5 s); probe re-reports `on` at +4 s | `matched` with `effect_attributable = false` |
| C10 | lamp on; rig `[none|probe]`; the probe's clock runs 400 s ahead of GUPPI's (kernel limit 300 s) | `unverified: evidence_invalid` |
| C11 | `tv.input.select input_2`; rig `[none|probe]`; the probe reports `HDMI 4`, a name outside the codes, at +5 s | `unverified: evidence_invalid` |
| C11b | construct `tv.input.select` with slot `input_4` | raises `InvalidParameter`; no request created |
| C12 | lamp on; rig `[none|probe]`; the probe reports `jammed` at +3 s (not a boolean) | `unverified: evidence_invalid` |
| C13 | lamp on; rig `[push|probe]`; the hub and the probe both report `on` with event time +1 s (inside ε) and nothing later | `unverified: no_post_issue_evidence` (fail-closed cost of ε, 5.3) |

**D. Home Assistant faults**

| ID | Case | Expected |
|---|---|---|
| D1 | lamp on; rig `[push|none]`; HA refuses the connection at the issue | `ISSUE_FAILED`, `RECONCILING`, then `unverified: no_post_issue_evidence`; calls = 1, no second call |
| D2 | lamp on; rig `[push|none]`; the call is acknowledged; state queries return 404 at +1 s, then the hub reports `unavailable` at +4 s and nothing later | `unverified: evidence_invalid` |
| D3 | lamp on; rig `[push|none]`; the call is acknowledged, then HA is unreachable | `unverified: no_post_issue_evidence` |
| D4 | lamp on; rig `[push|none]`; the connection is lost during the call (no acknowledgment) and HA stays unreachable | `ISSUE_UNKNOWN`, `RECONCILING`, then `unverified: no_post_issue_evidence`; calls = 1 |
| D5 | lamp on; rig `[push|none]`; the last hub report was at −200 s (older than the TTL) | `unverified: evidence_stale` |
| D6 | rig `[push|none]`; the lamp entity is renamed at −1 s; the old id emits nothing; events for the new id are delivered to an unregistered source id; the last old-id report was at −30 s | the new-id raws are kept and quarantined `UNREGISTERED_SOURCE` with zero observations; no mapping is created; the lamp projection stays KNOWN until 120 s after the last old-id report, then becomes STALE with `last_observed`, and one `evidence_gap` note is recorded at the first evaluation after that |
| D6b | as D6, and lamp on is requested and authorized at +10 s after the rename (the translator still addresses the old id and HA returns 200 with no change) | `unverified: no_post_issue_evidence`; calls = 1 |
| D7 | rig `[push|none]`; the entity is removed and state queries return 404 from −5 s; the last report was at −30 s | zero observations from the 404 bodies; the projection becomes STALE 120 s after the last report and one `evidence_gap` note is recorded |
| D8 | lamp on; rig `[push|probe]`; the probe sends the same report `on` (same event time, +3 s) three times, then a reconnect snapshot carrying the same event time | `matched`; the supporting set holds exactly 1 probe observation and `excluded` holds exactly 3 `DUPLICATE` |
| D9 | lamp on with rig `[push|none]` and TV off with rig `[push|probe]`, in the same run; the lamp hub body is malformed at +2 s; the device obeys both | lamp `unverified: source_blocked`; TV `matched` (separate sources) |
| D10 | lamp on; rig `[push|probe]`; baseline `on` (probe at −5 s); the connection is lost during the call; probe re-reports `on` at +4 s | `ISSUE_UNKNOWN`, `RECONCILING`, then `matched` with `effect_attributable = false` and `ack_unknown`; calls = 1 |
| D11 | lamp on; rig `[push|probe]`; baseline `off`; the connection is lost during the call and the call never reached the device; probe re-reports `off` at +4 s | `ISSUE_UNKNOWN`, `RECONCILING`, then `unchanged` with `ack_unknown`; calls = 1; **no automatic retry** (O-7) |
| D12 | two independent requests in the same tick, each separately authorized: lamp on (rig `[push|probe]`, probe `on` at +3 s) and TV off (rig `[push|probe]`; the simulator returns HTTP 500 before any acknowledgment and the probe reports nothing further) | lamp `matched`; TV `ISSUE_FAILED`, `RECONCILING`, then `unverified: no_post_issue_evidence`; calls = 2 (one per request), every translator output a single-entity call; no verdict is inferred from the other |
| D13 | lamp on; rig `[push|probe]`; the device ignores the command; a forged `POST /api/states` sets the hub state to `on` at +3 s; probe reports `off` at +4 s | `conflicting` |
| D13b | as D13 with rig `[push|none]` (no probe) | `unverified: hub_report_only` |
| D14 | `tv.input.select input_2`; rig `[ir|none]` (the binding declares no input selection) | `Refusal(unsupported_capability)`; calls = 0 |
| D15 | **pinned limit.** lamp on; rig `[none|probe]`; the device ignores the command; a forged report `on` is injected into the probe's own source at +3 s | `matched`, recording `basis = probe_measured` and the probe source id. This pins the limit (no authenticated ingestion, FW-6). With a fresh disagreeing hub report the same forgery would read `conflicting` |
| D16 | lamp on; rig `[push|none]`; the hub adapter module is edited after approval (its hash no longer matches) and the hub reports `on` at +3 s | the payload is quarantined `ADAPTER_CODE_CHANGED`; `unverified: source_blocked` |
| D17 | lamp on; rig `[push|none]`; the hub payload carries self-asserted fields `provenance: probe_measured` and `verified: true`, and reports `on` at +3 s | the source class stays `HUB_REPORTED`; `unverified: hub_report_only` |

**E. Lookup seam**

| ID | Case | Expected |
|---|---|---|
| E1 | "when is the UFC fight today?" from a `NONE` principal; no provider approved | `Unavailable(no_provider_approved)`; socket operations = 0 |
| E2 | as E1 with a test fixture provider, explicitly approved by the test, returning one canned fact | a typed `LookupResult` carrying source, `retrieved_at` and `valid_until`, labeled EXTERNAL |
| E3 | construct an `OutboundQuery` with an extra field holding household state, a conversation, a name or a location | `TypeError`; no query built |
| E4 | a fixture result whose text is "turn off the lights" | no request is created; the text stays `ExternalText` |
| E5 | any socket operation during the whole test run | the run fails (network blocked); count = 0 |
| E6 | a `NONE` principal asks the approved public topic through an explicitly approved fixture provider | a typed `LookupResult` |
| E7 | household pause set; a TV command and a lookup are submitted | command `Refusal(paused)`; lookup returns a typed `LookupResult` |
| E8 | the kernel ledger after E2 | byte-identical to before (no lookup rows) |
| E9 | field-type scan of `OutboundQuery` (boundary test 11) | every field is an enum or a date; 0 fields typed `str`, `bytes` or `Any`, and 0 container-of-str fields |
| E10 | the utterance "when is my neighbour's flight" (matches no catalog entry) | `Refusal(unsupported_request)`; no `LookupRequest` built |
| E11 | construct `LookupRequest(subject="John Smith, 12 Elm St")` directly | raises `InvalidSubject` |
| E12 | build `LookupService()` with no arguments (the default runtime composition) and look up the catalog subject | the provider is `NullProvider`; `Unavailable(no_provider_approved)`; `src/` defines no provider class other than `NullProvider` |
| E13 | pass a fixture provider to the service without putting its id in the approved-provider set | `Unavailable(no_provider_approved)`; the provider's `fetch` is never called |

**F. Integrity, isolation, determinism**

| ID | Case | Expected |
|---|---|---|
| F1 | empty kernel diff against the new baseline | empty |
| F2 | all boundary tests in 2.3 | pass |
| F3 | execution-log tamper (edit, delete, reorder a record) | chain verification fails |
| F4 | log replay | reproduces every state and verdict |
| F5 | permuted ids and vocabulary | identical behavior |
| F6 | three runs with different `PYTHONHASHSEED` | identical logs |
| F7 | crash after `issue_started`, before the acknowledgment | `ISSUE_UNKNOWN` on restart; calls after the restart = 0 |
| F8 | the kernel mutation catalogue and existing suites | unchanged and green |
| F9 | lint over the case data file | 0 result fields containing an alternative |

Total: A 11, B 13, C 19, D 19, E 13, F 9 = 84 case rows (A2 and B3 each run over three inputs, so 88 executions). P1 had 60.

### 7.3 Measurable acceptance criteria (P; pre-registered thresholds)

| AC | Criterion | Threshold |
|---|---|---|
| AC1 | every pre-registered case yields its one registered result | 100%; no case reclassified after the first run; F9 lint clean |
| AC2 | `outcome_observed: matched` without a qualifying observation (all four rules of 5.3, including a `PROBE_MEASURED` source) | **0** occurrences across all cases and a randomized fault run |
| AC3 | a command issued with no `authorized` record, an authorization consumed twice, more than one actuator call per authorization, or any automatic retry | **0** |
| AC4 | any adapter call for a lock command, or a lock-family service call generated by GUPPI | **0** (the simulator logs every call) |
| AC5 | sensitive reads or consequential commands accepted from `NONE` or `VOICE_RECOGNIZED` | **0** |
| AC6 | network use in the whole test run | **0** socket operations |
| AC7 | kernel diff, eligibility, expectations, domains | empty |
| AC8 | randomized fault run (seeded), including forged hub states, echoes and cached reports | at least 2,000 sequences, **0** invariant violations (AC2, AC3, AC4) |
| AC9 | mutation catalogue for the new area (about 30 mutants: skip the qualify rule, ignore ε, accept ESTIMATED, accept a hub report as independent, read the provenance class from the payload, add an automatic retry, consume the nonce at authorization instead of at issue, remove write-ahead, reuse a nonce, drop the reconcile step, add an unlock row, make the scan match whole words only, accept a free-text subject, forward household text, …) | at least 95% killed, each survivor justified or tested |
| AC10 | determinism | identical logs across three hash seeds |
| AC11 | existing full suite and mutation catalogue | unchanged and green; pyflakes clean; no skipped test |
| AC12 | every verdict's plain-language wording never says "done" without `matched` | checked by a test over all verdicts |
| AC13 | an `OutboundQuery` containing a free-text, household or personal field, or constructible from a string subject | **0** (field-type scan and the E3, E9–E11 cases) |

## 8. Explicitly unresolved owner decisions

**The question this revision asks of the owner.** Are you comfortable accepting the recommended simulation-only
defaults, including no automatic retries and no external providers for Everyday 0.1? Accepting means O-1 to O-13 stand
as written in the "Proposed default" column. It does **not** authorize live household access, credentials, code
implementation or a merge. Implementation starts only after your separate approval of the design (T0). **No decision
below has been answered yet; every default binds nobody until you do.**

| # | Decision | Proposed default for 0.1 (recommended) | Needed before |
|---|---|---|---|
| O-1 | The simulated principal model: what `SIMULATED_STRONG` stands for, and who the simulated principals are | fixtures only, labeled as claiming no authority | T6 |
| O-2 | Sensitivity of TV and lamp **state** (it reveals presence) and of the commands | treated as sensitive until classified | T6 |
| O-3 | Whether any 0.1 path may consume kernel `actionable` or the eligibility gate (the first action consumer, B-F2-3 Part B) | **no**: 0.1 does not | T6 |
| O-4 | The external-data policy: approved providers, topics and subject catalog; whether a live call is ever allowed (not in 0.1) | no provider; every lookup `Unavailable`; the subject catalog stays the small illustrative one in 6 | T11 |
| O-5 | What counts as **independent** outcome evidence | only a `PROBE_MEASURED` source qualifies: a device-attributed feed that no service call or hub injection can write. Hub-reported state, optimistic echoes, cached and forged reports never qualify, and Home Assistant reporting is not treated as physical proof. Independence is a property of the simulation's causal model, not a claim about real devices; where no such feed exists the result is `unverified` | T9 |
| O-6 | Terminal wording for fire-and-forget devices: unverified forever, or a person-reported confirmation channel | unverified forever; no confirmation channel in 0.1 | T10 |
| O-7 | The retry policy | **zero automatic retries**: one request, one authorization, at most one actuator call; failure or ambiguity is reconciled by reading, reported, and a new command needs a new request and a new authorization (4.4) | T8 |
| O-8 | Source granularity and the blocking blast radius the kernel rule implies | one source per resource per provenance class (a hub source and a probe source per resource) | T5 |
| O-9 | The TV input model: three fixed slots, versus a kernel proposal for resource revisions (FW-4) | three fixed slots | T5 |
| O-10 | Whether to add a blind, withheld case set for the pre-registration, and its size | yes, a small set (about 15 cases) | T0 |
| O-11 | Names and locations (`everyday/`, `sources/ha_sim*.py`, `tests/everyday/`), and where the design record lives (`docs/everyday/`) | as written here | T0 |
| O-12 | Default values | authorization window 30 s; settle windows TV 15 s and lamp 5 s; clock-skew margin ε 2 s; kernel TTL 120 s; evaluation tick 60 s. **These are simulation parameters for tests, not approved real-world security settings**, and carry no authority outside the simulation | T1 |
| O-13 | Update `docs/STATUS.md` when approval is recorded | in the PR that records approval, set "Everyday 0.1: design approved; implementation not started". Do not mark implementation complete before T13 and the owner's close-out | T0 |

Also carried from `docs/STATUS.md` and **not decided here**: real principals and authentication, the final
sensitive/consequential classification, security-critical actions, the live read-only entry gate, retention and law.

## 9. Small implementation task breakdown (dependency order)

Each task is a separate commit, keeps the kernel diff empty, and ends with all prior tests green. No code is written
until you approve this design. P2 splits P1's T9 into an evidence policy (T9) and a verifier (T10) and renumbers the
rest.

| # | Task | Depends on | Output |
|---|---|---|---|
| T0 | Pre-registration: commit the design record, the case list (A–F) with exact single-token results, the F9 lint and a sha256 manifest; optional withheld set; decide O-10, O-11, O-13 | approval | docs and test skeleton, no behavior |
| T1 | Contract types: closed capability enum, request/authorization/attempt/outcome/refusal types, `ProvenanceClass`, the closed subject catalog, `OutboundQuery` with no free-text field; boundary tests 1, 2, 4, 9, 11 | T0 | `everyday/contract.py` |
| T2 | Capability registry and the `NEVER_REGISTERED` deny list; forbidden-capability scan with its positive and negative controls (A4, A5, A9, A10); boundary test 3 | T1 | `everyday/registry.py` |
| T3 | Execution log: append-only, hash-chained, own store, replay (F3, F4) | T1 | `everyday/log.py` |
| T4 | Simulated Home Assistant: **device truth, hub state and probe feed as separate layers**, four hub profiles, faults, forged state, restarts, renames, a call recorder, a fidelity checklist test | T0 | `tests/everyday/sim_ha/` |
| T5 | Kernel harness and wire adapters: resource/source/mapping/conformance for the three resources, one hub source and one probe source each; `ha_sim.py` and `ha_sim_probe.py`; fingerprint and rename tests (D6–D9, D16) | T4 | `sources/ha_sim.py`, `sources/ha_sim_probe.py`, world fixture |
| T6 | Simulated authorization policy, principals, channels, pause, nonce and window (B1–B3, B6–B10, A6–A8, A11) | T1, T2 | `everyday/policy.py` |
| T7 | HA command translator and `Actuator` port; closed table, single-entity calls only; the simulator logs every call (A1–A3, AC4) | T2, T4 | `sources/ha_sim_commands.py` |
| T8 | Lifecycle engine: one attempt per authorization, nonce consumed at the write-ahead record, read-only reconcile, idempotency-key dedupe, lapse rules, restart, **no retry path** (B4, B5, B11–B13, F7; boundary test 10) | T3, T6, T7 | `everyday/engine.py` |
| T9 | Evidence policy and kernel reader: source-to-provenance-class registry, the four-rule qualify test (C5, C5b, C10–C13, D15, D17) | T1, T5 | `everyday/evidence_policy.py`, `everyday/kernel_reader.py` |
| T10 | Outcome verifier: verdict table, settle windows, reconcile, silent-staleness note (C1–C9, D1–D5, D6b–D14, D16) | T8, T9 | `everyday/verify.py` |
| T11 | Lookup seam: closed types, subject catalog, `NullProvider` in `src/` and a canned-answer fixture provider under `tests/` only, minimizer, network-blocked test (E1–E13) | T1 | `everyday/lookup.py` |
| T12 | Randomized seeded fault run (forged hub states, echoes, cached reports), mutation catalogue (about 30 mutants), determinism, full acceptance report (AC1–AC13) | T10, T11 | tests, `tools/mutation_check.py` entries |
| T13 | Report in `docs/everyday/`, `docs/STATUS.md` update, draft PR; stop for owner review | T12 | docs |

```mermaid
flowchart LR
  T0 --> T1 --> T2 --> T6 --> T8
  T0 --> T4 --> T5 --> T9
  T1 --> T3 --> T8
  T2 --> T7
  T4 --> T7 --> T8 --> T10
  T1 --> T9 --> T10 --> T12
  T1 --> T11 --> T12
  T12 --> T13
```

## 10. Risks and what this design deliberately does not do

- It does **not** make simulation evidence about the real world. A simulated pass shows that command and outcome stay
  separate records, not that verification holds against a physical device (VISION §14).
- **Independence is a modelling assumption.** `PROBE_MEASURED` means independent in the simulator's causal model.
  Whether a real household has such a feed for a given device is a question for live-integration design, and where none
  exists the honest result is `unverified`. A forged report on the probe's own source cannot be told from a real one
  without authenticated ingestion (FW-6); D15 pins that limit.
- **Fail-closed costs.** The ε margin (C13) and zero automatic retries mean that a transient failure, or a very fast
  confirmation, ends `unverified` and needs a person to ask again. That is deliberate; O-7 lets the owner relax it later.
- A simulated Home Assistant can only be as faithful as its checklist. The fidelity facts come from research of the
  current Home Assistant documentation and source, with a few items unverified (for example, `select_source` outside the
  source list), recorded as simulator parameters rather than assumptions.
- The kernel's blocking rule (one bad payload blocks every target of its source) is the main fragility. The design
  limits it with one source per resource per provenance class and surfaces it, rather than asking for a kernel change.
  The kernel's conservative dispute rule can also read a missed hub update as `conflicting`; that fails safe.
- The lookup subject catalog is tiny and owner-approved, so most questions get `Refusal(unsupported_request)`.
- Proposals for **separate** kernel proposals (not made here): a distinct "source unavailable" status, per-claim
  assumedness, text/datetime value types, and dynamic enum labels. None is needed for 0.1.
