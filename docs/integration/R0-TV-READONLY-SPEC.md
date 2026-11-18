# R0: read-only TV media status from Home Assistant (build spec, step 1)

**Status: proposed build spec, 2026-11-18 America/Chicago, for Bedrock's critique and the owner's review. Spec only: no code.**
**Not authorization for any live use.** Going live needs a separate, explicit final sign-off from the owner (section 11).

- **Authorization.** On 2026-11-18 the owner answered "Yes!" to a one-screen ask: let GUPPI *read* the TCL TV's playing, paused or
  idle status from his Home Assistant, read-only, with no control, built as PRs. That authorizes this spec and offline PRs against
  synthetic fixtures. It does not authorize any connection, credential, network access, touching the owner's Mac or VM, real household
  data, or any control path.
- **Base:** `main` at `2fb785f` (DI-1 / M1 merged through #24; the M1 polish PR #26 is open).
- **Builds on:**
  - `R0-READ-ONLY-HA-DECISION-PACKAGE.md`, called "the package" below: sections 3 to 6, and section 12 "What M1 changes for R0"
  - `M1-AWARENESS-SPEC.md` and `DI-1-M1-RESULTS.md`: observation vs inference, gaps, wording, the choke point, and gate `DI-ENROLL-GATE-1`
- **Name:** "R0 TV read-only" (R0-TV). Case ids below are `R0-TV-*`.

## 0. Principles (each one is tested)

1. **One entity, one property, read-only.**
   - The entity is the TV's Cast media player, owner-reported as `media_player.smart_tv_pro`.
   - The property is its media state.
   - Nothing else is accepted.
2. **GUPPI never holds a Home Assistant credential.** Home Assistant pushes out to GUPPI (the package's Pattern P). GUPPI makes no
   outbound connection for R0, so no GUPPI bug or compromise can, on its own, make Home Assistant do anything.
3. **Media state is not power.**
   - `idle` or `off` from Cast never becomes "TV off". Power stays `unknown`, with M1's labeled, uncalibrated inference.
   - "Probably on" appears only for `playing` with nothing uncertain.
4. **A gap is a gap.** When the Mac sleeps, leaves home, or the VM pauses, GUPPI says "no current reading since T". It never says
   "off" or "idle".
5. **Retention is declared before the first live byte.** The default is a time-boxed trial whose evidence store is deleted as a
   whole at the end.
6. **Three independent kill switches.** Any one of them stops ingestion.
7. **Offline until sign-off.** Every PR runs on synthetic fixtures, under `unshare -rn`, with no HA, network, Mac or VM access.

## 1. Scope

| In | Out (not proposed, not authorized) |
|---|---|
| The media state of one entity: `playing`, `paused`, `idle` (plus the states in 1.1, which are recorded as "not one of the three") | TV power as a fact; volume, input, app, title, artist, artwork or any other attribute; any command to the TV or to HA |
| Pushed by the owner's own HA automation to a receiver on the GUPPI host, on the same machine or the home LAN | Any cloud path, Nabu Casa, remote access, or vendor cloud; GUPPI calling HA in any way |
| Evidence and plain-language answers to the owner only | Any action, any action consumer, kernel actionability for this source, sharing with anyone else |
| Synthetic fixtures until the owner's go-live sign-off | Recordings of the real home before sign-off |

### 1.1 State vocabulary (closed)

| HA state of the entity | Recorded as | Shown as |
|---|---|---|
| `playing`, `paused`, `idle` | that value | e.g. `"TV" media app reports "paused"` (M1 `OBS_MEDIA`), with power still unknown |
| `buffering` | `buffering` | as above. M1's rule says only "may be on" |
| `off`, `standby`, `on` | `other:<state>` | "the media app reports a state outside playing/paused/idle"; **never "TV off"** (Cast `off` usually means no app session; the power mapping is unobserved, package section 11) |
| `unavailable`, `unknown` | no value | "no current reading" with the reason |
| anything else | refused (`STATE_NOT_IN_TABLE`) | the "could not be read" note |

**Attributes are dropped at both ends.** The HA template sends none, and the receiver refuses a body that has any. Media titles,
app names and artwork reveal what the household watches; R0 does not need them.

## 2. The single-entity allow-list (three layers)

1. **HA side (owner config).** The automation triggers only on the one entity, and its payload template names the entity literally.
   Nothing in it iterates over entities.
2. **Receiver.** It accepts only `entity_id == <configured id>`, a closed key set (section 3.2), and a body of at most 1024 bytes.
   Anything else is dropped and counted, never stored.
3. **Kernel governance.** One source, one resource, one property, mapped through the normal propose, conformance and approve path,
   with conformance cases for every row of 1.1. A second entity has no route and is set aside.

The configured entity id is owner data. It lives in an owner config file outside the repo (section 10), never in code. Tests use a
synthetic id.

## 3. Shape: push, so GUPPI never holds an HA credential

### 3.1 Flow

```
HA automation (state change of the one entity, plus a heartbeat every 5 min)
   -> rest_command: HTTP POST, JSON body, HMAC header        [HA's own outbound call; its response is ignored]
   -> GUPPI R0 receiver (listens on one local interface, accepts only POST /r0/tv)
   -> verify (allow-list, HMAC, freshness, replay) -> append to the R0 inbox (JSONL, in the trial directory)
   -> adapter -> kernel observation (one source) -> M1 timeline/explain -> owner-facing answer
```

- **What GUPPI holds:** a receive-only HMAC secret. The secret can only make the receiver *believe* a body. It grants nothing in HA.
- **What the receiver can do:** append to the inbox, or drop. It has no HA client, no outbound socket and no DNS. It answers
  `204 No Content` to everything, accepted or not, so its responses carry no information and no instruction. The HA automation must
  not use the response (no `response_variable`).
- **Why not pull (Pattern X, the gateway):** it needs an HA token somewhere, and HA tokens carry their user's full permissions
  (package 5.2). Pull is kept only as a fallback design if the owner rejects any HA-side change. It is not built in R0.

### 3.2 Push body `guppi.ha-tv-push/1` (closed key set)

```json
{"format": "guppi.ha-tv-push/1", "entity_id": "media_player.example_tv", "state": "playing",
 "last_changed": "2026-11-18T20:09:25.123456+00:00", "last_updated": "2026-11-18T20:09:25.123456+00:00",
 "sent_at": "2026-11-18T20:09:26.004000+00:00", "kind": "change", "seq": 1042}
```

- **`kind`:** `change` or `heartbeat`.
- **`seq`:** a counter kept in an HA `counter` helper and incremented per send. It is used for replay and loss detection, not ordering
  truth.
- **Signature header:** `X-Guppi-R0-Sig: v1=<hex HMAC-SHA256(secret, raw body)>`, compared in constant time.
- **Exactly these keys,** with no extra or missing ones, and no attributes.

### 3.3 Verification (in order; the first failure drops the body, counts the reason, and stores nothing)

`KILLED` (section 6) → `TOO_LARGE` → `NOT_JSON` → `BAD_SIG` → `KEYS` → `FORMAT` → `ENTITY_NOT_ALLOWED` → `STATE_NOT_IN_TABLE` →
`TIME_UNPARSEABLE` → `REPLAY` → `STALE_SEND` → `RATE`.

- **`REPLAY`:** a `seq` at or below the last accepted one, or an identical body hash within 24 h. One exception: if `seq` drops to a
  low value after HA restarts, the receiver accepts it, flagged `SEQ_RESET`, and notes it.
- **`STALE_SEND`:** `sent_at` more than 10 min before receipt. A `sent_at` more than 60 s *after* receipt is accepted but flagged
  `CLOCK_AHEAD`, as M1 does: the receipt time is used and the reading is never treated as fresher than receipt.
- **`RATE`:** more than 30 bodies a minute.
- **Drop counters** are kept in memory and in a daily summary line in the inbox. Dropped bodies are never stored.

### 3.4 Transport

- **Default:** the receiver runs on the MacBook's host OS and listens only on the VirtualBox host-only interface. HA runs in a VM
  on that Mac, so the traffic never leaves the machine.
- **HMAC gives integrity, not secrecy.** On host-only networking no other device sees the traffic. If the owner picks bridged LAN
  instead, TLS with a pinned self-signed certificate is required (section 10, choices C2 and C3).
- **Accepted for the trial:** the Mac is a shared fate. A compromise of the Mac reaches both HA and GUPPI (package section 11).

## 4. Into GUPPI: observation, explanation, and the open gate

- **New source module** (`sources/ha_tv_push.py`). It verifies, maps and appends. Pure functions where possible.
- **Adapter.** It feeds accepted inbox records to the kernel through a replay-style step, reusing M1's `observe` choke point,
  timeline, gap flags and `explain`. A new, non-synthetic format means M1's synthetic-only snapshot reader stays unchanged. R0 gets its
  own format with the same refusals.
- **Kernel timestamps.**
  - `observed_at` is HA's `last_updated`. A heartbeat refreshes it.
  - `received_at` is the receiver clock.
  - TTL is 12 min, two heartbeats plus slack. A reading older than that is stale, and an unchanged `last_changed` alone never makes
    a reading current (the package's 23-minute observation).
- **Answers** use the M1 templates and the frozen oracle.
  - Media state appears as `OBS_MEDIA`.
  - Power appears as unknown plus the labeled inference and the uncalibrated note.
  - Gaps appear as `NOTE_GAP` and "no current reading".
  - New lines (`other:<state>`, `SEQ_RESET`, trial notes) are added to the frozen template set first, red-first.
- **Registration and the open gate (needs Bedrock's view).** `DI-ENROLL-GATE-1` is open, and `test_m1_blockers.py` fails if `src/`
  registers a source. Proposal:
  - The single R0 source is registered by an owner-run command under `tools/`, using the kernel's normal governance with the owner's
    approval. It is not DI enrollment and gets no DI identity.
  - With one device root, M1 never calls it actionable, and R0 has no consumer.
  - The gate's raw-read list is unchanged. R0 code reads projections only through `timeline.observe`.
  - If Bedrock or the owner reads this as entering the gate by the back door, the alternative is to record an owner decision in the
    gate file allowing exactly one non-DI, read-only source.

## 5. Retention and erasure (declared before the first live byte)

- **The trial directory** holds everything R0 stores: the inbox JSONL, the R0 kernel database (a separate file, not shared with
  anything else), and the receiver log. The log has counts only; no bodies, no secrets, no entity ids.
- **Retention defaults** (owner choice C5):
  - inbox records: 7 days, purged daily
  - trial kernel database: kept for the trial (default 14 days) plus 16 days, so 30 days at most, then deleted whole
  - no backups: the trial directory is excluded from Time Machine and any cloud sync
- **Erasure means deleting the file.** The kernel ledger is append-only by design, so erasure works at file level. Forgetting one
  reading is not supported, and this is disclosed to the household.
- **Purge is code with tests.** `r0 purge --older-than` and `r0 erase-trial`.
- **Nothing leaves the Mac.** No telemetry, no cloud model sees the data, and no copy goes into the repo, issues, PRs or chat.
  Fixtures are synthetic.

## 6. Kill switch (three independent layers, plus erase)

| Layer | Who and how | Effect | Independent of GUPPI code? |
|---|---|---|---|
| K1. HA side | The owner turns off the automation in HA (one toggle), or removes the `rest_command` | Nothing is sent | **Yes** |
| K2. Receiver | The owner creates the kill file (`<trial dir>/KILL`), or runs `r0 stop` | Every body is dropped `KILLED` before parsing. The listener exits within 5 s | Partly (receiver code), but trivial and tested |
| K3. Secret | The owner deletes the receiver's secret file, or rotates the HA secret | Every body fails `BAD_SIG`. A receiver started without a secret refuses to start | **Yes** for rotation on the HA side |
| Erase | `r0 erase-trial` | Deletes the trial directory after K2 | — |

- **Drills.** K1, K2 and K3 are each rehearsed once at the start of the first live session and once at its end, the revocation
  drill (package B8).
- **Fail-safe.** A missing config, a missing secret, or more than one configured entity means the receiver refuses to start.

## 7. Threat model (R2, for this source)

**Assets:**
- the household's viewing pattern, which reveals presence and routine (sensitive, package item 2)
- the HA control surface (lock, other devices)
- GUPPI's evidence integrity

| Threat | Path | Mitigation | Residual risk |
|---|---|---|---|
| GUPPI is used to control HA | A GUPPI bug or compromise | No HA credential exists on the GUPPI side. No outbound network in R0 code (static guard plus runtime test). The receiver's responses are constant and ignored by HA | None through R0. A Mac compromise reaches HA directly anyway (shared host) |
| A spoofed push from a LAN device | A POST to the receiver | Host-only interface by default; HMAC; allow-list; freshness; replay; rate | A stolen secret allows lies about one TV's media state until rotated (K3) |
| Replay or reorder | A captured body | `seq` plus body hash plus `sent_at` window | A reordering within one heartbeat is shown as a change, not hidden |
| HA itself is wrong or compromised | The trusted sender lies | Accepted. R0 reports "HA said X", never "X is true". Power is never inferred as fact | An HA compromise is out of R0's reach |
| Over-collection | The owner's template sends more (attributes, other entities) | The receiver refuses extra keys, other entities and oversize bodies, and stores nothing | None stored. The HA config is the owner's |
| Injection via device text | A friendly name or title | No free text is accepted (closed keys; states from a closed table). Names come from GUPPI's own manifest | None |
| Leak at rest | The trial directory on the Mac | Mode 700; no backups or sync; short retention; erase | Disk access on the Mac = access to the data (accepted for the trial) |
| Leak in transit | Bridged LAN | Host-only by default; TLS required if bridged | Same machine: none beyond host compromise |
| Flood or DoS | Many POSTs | 1 KB cap, rate limit, constant reply, no amplification | The receiver can be starved, which shows as a gap, never as a wrong state |
| Misread sleep as "off" | Mac sleep or VM pause | Heartbeat plus TTL; gap wording; tests | None in wording. Long gaps limit usefulness |
| Secret leaks into the repo or chat | Operator error | The secret is generated on the Mac and never shown in output. A repo secret scan in CI; the owner runbook says never paste it | Human error |
| Scope creep | Later PRs widen R0 | Allow-list tests, the frozen vocabulary, and the gate | Each further source or any action reopens the gate (package section 4) |

## 8. Acceptance tests (pre-registered; offline; synthetic fixtures)

Bedrock writes a withheld set of 10 to 15 cases from this spec alone. Its hash is committed before the receiver code, and it is run
once in R0-PR3, with misses recorded and never repaired into passes. The cases below are written red-first in the PRs that build them.

| Id | Case | Expected |
|---|---|---|
| R0-TV-1 | A valid `playing` push | One observation; answer `OBS_MEDIA` "playing" plus "probably on" inference plus uncalibrated note; power `unknown` |
| R0-TV-2 | `paused`, `idle`, `buffering` | Exact values; `idle` never yields "off"; paused/buffering only "may be on" |
| R0-TV-3 | `off`, `standby`, `on` | `other:<state>`; no "TV off"; power `unknown` |
| R0-TV-4 | `unavailable`, `unknown`, an unlisted state | No value / no value / refused, each with its own wording |
| R0-TV-5 | A different `entity_id` | `ENTITY_NOT_ALLOWED`; nothing stored |
| R0-TV-6 | An extra key (`attributes`, `media_title`) or a missing key | `KEYS`; nothing stored |
| R0-TV-7 | A bad, missing or wrong-version signature; a signature over a different body | `BAD_SIG`; constant-time compare checked by a test seam |
| R0-TV-8 | A replayed body; a lower `seq`; `SEQ_RESET` after an HA restart | Dropped / dropped / accepted and flagged |
| R0-TV-9 | `sent_at` 11 min old; 2 min ahead of receipt | `STALE_SEND`; accepted with `CLOCK_AHEAD`, never fresher than receipt |
| R0-TV-10 | Heartbeats stop for 13 min (the Mac sleeps) | Stale, then "no current reading since T"; never "off" or "idle" |
| R0-TV-11 | Resume burst: stale queued sends, then a fresh change | Ordered by receipt; old sends dropped `STALE_SEND`; the gap is noted |
| R0-TV-12 | Unchanged `last_changed` with heartbeats for 30 min | Current while heartbeats arrive (from `last_updated`); stale when they stop |
| R0-TV-13 | A 2 KB body; 40 bodies in a minute; non-JSON | `TOO_LARGE` / `RATE` / `NOT_JSON` |
| R0-TV-14 | The kill file present; `r0 stop` | Every body `KILLED`; the listener exits within 5 s |
| R0-TV-15 | No secret, or two entities configured | The receiver refuses to start |
| R0-TV-16 | Static guard: the R0 modules import no HTTP client, socket connect, DNS, websocket or HA library | Passes. A mutation adding `urllib.request` fails it |
| R0-TV-17 | Runtime: the receiver under `unshare -rn` with a loopback-only test socket | Works; any outbound attempt raises |
| R0-TV-18 | The receiver response is constant | The same status and empty body for accept, drop and kill |
| R0-TV-19 | Retention: `purge --older-than 7d`; `erase-trial` | Exact files removed; the kernel database is deleted whole; nothing else touched |
| R0-TV-20 | The receiver log | Contains counts only; no body, secret or entity id (scanned) |
| R0-TV-21 | A secret-shaped string anywhere in the repo or fixtures | The CI secret scan fails |
| R0-TV-22 | A second resource or entity in the R0 manifest | The governance check refuses it |
| R0-TV-23 | Every R0 answer | Passes the frozen M1 oracle (`conforms`), including the hub-export and "probably" structure rules |
| R0-TV-24 | The HA-side YAML templates in the runbook | Parse; name exactly one entity; no `response_variable`; no attribute fields; placeholders only, no secrets |

**Mutation run (AC):** at least 30 mutations across the verifier, receiver, adapter and purge, reported with survivors.

## 9. PR split (each reviewable in under 15 minutes; each gets red tests first, a Bedrock red-team, the full offline suite and CI)

| PR | Branch | Contents | Not in it |
|---|---|---|---|
| R0-PR1 | `agent/r0-tv-format` | `guppi.ha-tv-push/1`: closed keys, the state table (1.1), the verifier (3.3) as pure functions with an injected clock and secret; synthetic fixtures; R0-TV-1..9, 13, 21 at verifier level; the Bedrock withheld-set hash | No sockets, no kernel |
| R0-PR2 | `agent/r0-tv-receiver` | Local receiver: one route, constant reply, kill file, secret and config loading, refuse-to-start rules, counts-only log, inbox append; the static and runtime no-outbound guards; R0-TV-14..18, 20 | No kernel |
| R0-PR3 | `agent/r0-tv-adapter` | Inbox to kernel through the M1 choke point; the TTL and heartbeat rules; gap wording; new frozen templates; the `tools/` owner registration command; purge and erase; R0-TV-10..12, 19, 22, 23; the withheld-set run; results doc | No live config |
| R0-PR4 | `agent/r0-tv-runbook` | Docs only: HA automation and `rest_command` YAML with placeholders; the owner setup runbook (secret generation on the Mac, host-only interface, kill drills, household notice text); the go-live checklist (section 11); R0-TV-24 | No secrets, ids or addresses |

## 10. Owner setup choices before go-live (each with a recommended default)

| # | Choice | Recommended default | Why |
|---|---|---|---|
| C1 | Where the receiver runs | The MacBook's host OS (not the HA VM), from a trial directory | No new hardware; traffic stays on-machine |
| C2 | Network path HA VM → receiver | VirtualBox **host-only** adapter only | No other device can reach or see it |
| C3 | TLS | None on host-only; required if bridged | HMAC covers integrity; host-only covers secrecy |
| C4 | Heartbeat interval | 5 min (TTL 12 min) | Gaps show within about 12 min; negligible load |
| C5 | Retention | Inbox 7 days; trial database 30 days max, then deleted whole; no backups or sync | Short, simple, and erasure is honest |
| C6 | Trial length | 14 days, then stop, run the drill, and decide | Time-boxed learning (package B8) |
| C7 | Who can read answers | The owner only | Sensitive data (package item 1, 2) |
| C8 | States accepted | `playing`, `paused`, `idle` (+ `buffering`; others recorded as "other", section 1.1) | Matches the yes; nothing more |
| C9 | Attributes | None | Titles and apps reveal viewing |
| C10 | Secret custody | Generated on the Mac; stored only in HA `secrets.yaml` and a mode-600 receiver file; never in the repo or chat; rotated at trial end | Receive-only, revocable |
| C11 | Household notice and consent | **Required, not optional**: the owner tells the household what is read, why, for how long, and who sees it, and records that they know | Package 3.3 / B7 |
| C12 | When the Mac leaves home or sleeps | Nothing is queued; GUPPI shows the gap | Simplest; no hidden buffer of presence data |
| C13 | Kill drills | K1 to K3 at the start and end of the first session | Proves revocation (package B8) |
| C14 | Entry gate | Option B with B1 to B9 as in the package, B5 narrowed to the media-state table in 1.1 | The package's recommendation, narrowed by M1 |

## 11. Before go-live (separate final sign-off; not part of any PR)

1. **Package conditions.** Every package L1 to L12 condition has evidence in the repo. For R0-TV, L5 is this spec plus the approved
   PRs, L7 is the state table (1.1), and L8 is choices C1, C2 and C10.
2. **Merged and reviewed.** R0-PR1..4 are merged by the owner, the withheld set has been run, and Bedrock's red-team findings are
   closed or recorded.
3. **Choices recorded.** The owner records C1 to C14 in the repo (a PR comment or a docs PR), not only in chat.
4. **Household consent** (C11) is recorded.
5. **Explicit approval.** The owner gives written approval for the first session, which the owner runs: secret generation, HA
   config, and the K1 to K3 drills at start and end.
6. **No recording yet.** Real recordings become fixtures only after the owner approves it, and only with the entity id and times
   anonymized.

## 12. Open questions for Bedrock

- Is the `tools/` registration path (section 4) consistent with gate `DI-ENROLL-GATE-1`, or does it need an owner decision in the
  gate file first?
- Is the 10-min `STALE_SEND` window right for VM pause and resume, or should a resume burst be accepted and flagged?
- Should `other:off` be recorded at all, or dropped like an attribute? It is closer to a power hint than the three agreed states.
- Is host-only plus HMAC without TLS acceptable for a same-machine trial?
