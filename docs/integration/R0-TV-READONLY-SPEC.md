# R0: read-only TV media status from Home Assistant (build spec, step 1)

**Status: proposed build spec, revision 2, 2026-11-18 America/Chicago, for the owner's review. Spec only: no code.**
**This document authorizes nothing live.** Going live needs a separate, explicit final sign-off from the owner (section 11).

- **Authorization.** On 2026-11-18 the owner answered "Yes!" (Ben, directly in GUPPI Lead's chat, Nov 18 2026 12:37 PM CT) to a one-screen ask: let GUPPI *read* the TCL TV's playing, paused or
  idle status from his Home Assistant, read-only, with no control, built as PRs. That authorizes this spec and offline PRs against
  synthetic fixtures. It does not authorize any connection, credential, network access, touching the owner's Mac or VM, real
  household data, or any control path.
- **Base.** `main` at `9dc17a8`. DI-1 / M1 is closed: #24 merged as `2fb785f`, #25 as `dfbf86c`, and #26 as `9dc17a8` (2026-11-18
  12:57 PM CT). R0 builds on post-#26 main, including #26's widened gate guards (section 4).
- **Builds on:**
  - [`R0-READ-ONLY-HA-DECISION-PACKAGE.md`](R0-READ-ONLY-HA-DECISION-PACKAGE.md), called "the package" below: sections 3 to 6, and
    section 12 "What M1 changes for R0", which PR #25 added (`dfbf86c`)
  - `M1-AWARENESS-SPEC.md` (sections 16 and 17) and `DI-1-M1-RESULTS.md` (section 6): observation vs inference, gaps, wording, the
    choke point, and gate `DI-ENROLL-GATE-1`
- **Review.**
  - Revision 1 (`a6b3c80`) was red-teamed by Bedrock (advisory): BUILD AFTER SPEC FIXES, critique sha256 `3cfc837c…621a`.
  - Revision 2 is GUPPI Lead's attempt to address all 9 must-fixes and the should-fixes (section 13). Bedrock red-teamed revision 1 only; the "all 9 fixed" claim is GUPPI Lead's, pending Bedrock's re-check of revision 2.
  - Bedrock's withheld set is pre-registered in section 8.1.
- **Name:** "R0 TV read-only" (R0-TV). Case ids below are `R0-TV-*`.

## 0. Principles (each one is tested)

1. **One entity, one property, read-only.**
   - The entity is the TV's Cast media player. The real entity id is owner data and never enters this repo; tests, fixtures, and example YAML use the placeholder `media_player.example_tv` only.
   - The property is its media state.
   - Nothing else is accepted.
2. **GUPPI never holds a Home Assistant credential.** HA pushes out (the package's Pattern P). GUPPI makes no outbound connection for
   R0, so no GUPPI bug or compromise can, on its own, make HA do anything.
3. **The sender cannot be made to sign arbitrary content.** It signs only the entity's *current* state as HA's state machine holds it
   (section 3.2).
4. **Media state is not power.**
   - `idle` or `off` from Cast never becomes "TV off". Power stays `unknown`, with M1's labeled, uncalibrated inference.
   - "Probably on" appears only for a current `playing` with nothing carried (section 4.2).
5. **Currency comes from GUPPI's own receipt clock, never HA's timestamps.** A gap is a gap: when the Mac sleeps or the VM pauses,
   GUPPI says "no current reading since T". It never says "off" or "idle".
6. **Retention is declared before the first live byte, and enforced without a scheduler.**
7. **Kill means stop everywhere.**
   - There are two switches outside GUPPI code and one inside it.
   - The one inside stops the receiver, the adapter and live answers.
   - Any KILL entry means stop.
   - A trial folder that is renamed, moved, removed or replaced (a swap) after the receiver or adapter started on it counts as stopped, with
     no KILL entry needed (hidden set 3 C50; section 6).
   - Neither the receiver nor the adapter starts on a trial folder that is itself a symlink (K-R0-8), or when `~/guppi-r0` or
     any parent of the trial folder is a symlink (K-R0-9; section 6).
8. **Offline until sign-off.** Every PR runs on synthetic fixtures, under `unshare -rn`, with no HA, network, Mac or VM access.

## 1. Scope

| In | Out (not proposed, not authorized) |
|---|---|
| The media state of one entity: `playing`, `paused`, `idle` (plus `buffering`; every other state is stored as `other`) | TV power as a fact; any attribute (title, app, artwork, volume, input); any command to the TV or to HA |
| Pushed by the owner's HA automation, through a tiny sender script, to a receiver on the Mac's host OS over the VirtualBox host-only network | Any cloud path, Nabu Casa, remote access, or vendor cloud; GUPPI calling HA in any way |
| Evidence and plain-language answers to the owner only | Any action, any action consumer, kernel actionability for this source, sharing |
| Synthetic fixtures until the owner's go-live sign-off | Recordings of the real home before sign-off |

### 1.1 State vocabulary (closed; owner choice C8)

| HA state of the entity | Stored as | Shown as |
|---|---|---|
| `playing`, `paused`, `idle` | that value | e.g. `"TV" media app reports "paused"` (M1 `OBS_MEDIA`), with power unknown |
| `buffering` | `buffering` | as above. M1's rule says only "may be on" |
| `unavailable`, `unknown` | no value | "no current reading", with the reason |
| anything else (`off`, `standby`, `on`, or any unlisted string) | `other` (the raw string is **not** stored unless the owner opts in, C8) | "the media app reports a state other than playing, paused or idle"; **never "TV off"** |

**Named limitation C28 (K-R0-10).** Scoped exception to the "anything else" row above, for unlisted media states only. Until
it expires, such a state is answered with M1's existing frozen wording for the stored value `other` (the `c0398f0` text, M1
template `OBS_R0_MEDIA`): `HA still reports "other" (last heard ...; since ...).`, followed by "GUPPI has no source that reports
... power" and the note that the media session says nothing reliable about power. Required while it stands: the answer never
says the TV is off, never claims the TV is on or off, and never shows the raw HA value (pinned by
`tests/device_intelligence/r0/test_r0_c28_named_limitation.py`; M1's oracle check in `test_r0_tv_3` is unchanged). The intended
wording ("HA says the media app reports a state other than playing, paused or idle (last heard ...; since ...); that is not a
power state.") is not shown, because M1 (`explain.py`, `TEMPLATES.json`, the `m1_answers.py` pin) is frozen under HH-44 and
every answer line must match M1's frozen template oracle. **Expires** when Ben approves either (a) a one-line M1 unfreeze adding
that template, or (b) an owner-reviewed, R0-owned template list that R0 answer lines are checked against.

**No attributes, anywhere.** The sender reads only the state string, and the receiver refuses any body that carries more.

## 2. The single-entity allow-list (three layers)

1. **HA side.**
   - The automation triggers only on the one entity.
   - The sender command names the entity literally in its single template function call (section 3.2).
   - Nothing iterates over entities.
2. **Receiver.** It accepts only `entity_id ==` the configured id, a closed key set with strict types (3.3), and at most 1024 bytes.
   Anything else is dropped and counted, never stored.
3. **Kernel.** One source, one resource, one property, admitted only under the owner's gate exception (section 4.3). A second entity
   has no route and is set aside.

The real entity id is owner data. It lives in owner config files on the Mac and in HA, never in the repo. Tests use
`media_player.example_tv`.

## 3. Shape: push through a sender script, so GUPPI never holds an HA credential

### 3.1 Why a script: HA templates cannot compute an HMAC

**FACTS** (public HA docs, opened 2026-11-18):
- HA's template functions include `sha256` (one input, no key) and `to_json`, but no HMAC.
- `rest_command` payloads and headers are templates, and any action data passed to the command becomes template variables.
- `shell_command`:
  - only text after the first space may be templated, and a templated command runs without shell helpers (no pipes or redirection)
  - action data passed to the command becomes template variables
  - stdout and stderr are logged only at debug level
  - the process is killed after 60 s
  - on HA OS it runs in the `homeassistant` container as that container's root, with working directory `/config` and host networking
- Traces can contain real `secrets.yaml` values and survive restarts.
- The default automation mode `single` drops a run that starts while another is running. `queued` runs them in order.
- A state trigger with `to: null` matches any new state while ignoring attribute-only changes.

So the revision-1 design (a `rest_command` carrying `HMAC-SHA256(secret, body)`) cannot be built. A keyed `sha256(secret ~ body)` in
a template would put the secret into the rendered template, and so into traces, and is not an HMAC.

**Options evaluated:**

| Option | Verdict |
|---|---|
| (a) `shell_command` runs a small sender script that computes a real HMAC-SHA256 with a key file it reads itself | **Chosen** |
| (b) Template-keyed hash in `rest_command` | Rejected: the secret enters templates and traces, and it is not an HMAC |
| (c) No body signature; trust the host-only network alone | Rejected: any process or VM that reaches the network could forge states, and nothing would show it |
| (d) Mutual TLS from HA | Rejected: `rest_command` has no client-certificate option in its public docs (ASSUMPTION: not verified in source), and TLS adds no protection against a lying HA anyway |
| (e) Pull through a gateway | Rejected: an HA token is user-wide, never entity-scoped (package 5.2; Bedrock Q1) |

### 3.2 The chosen sender (pre-registered; built and tested in R0-PR1)

**HA configuration.** Placeholders only: the real entity id, address and key never enter the repo.

```yaml
shell_command:
  guppi_r0_change:    "python3 -I -S /config/guppi_r0/push.py change media_player.example_tv {{ states('media_player.example_tv') }}"
  guppi_r0_heartbeat: "python3 -I -S /config/guppi_r0/push.py heartbeat media_player.example_tv {{ states('media_player.example_tv') }}"

automation:
  - id: guppi_r0_tv_push
    alias: "GUPPI R0: push TV media state (read-only)"
    mode: queued            # a change that lands during a heartbeat run waits; it is never dropped (single mode would drop it)
    max: 10
    triggers:
      - trigger: state
        entity_id: media_player.example_tv
        to: null            # state changes only; attribute-only changes never fire
        id: change
      - trigger: time_pattern
        minutes: "/5"
        id: heartbeat
    actions:
      - choose:
          - conditions: "{{ trigger.id == 'change' }}"
            sequence: [{action: shell_command.guppi_r0_change}]
        default: [{action: shell_command.guppi_r0_heartbeat}]
```

**Template rules** (linted in R0-PR1, test R0-TV-24):
- Exactly one template expression per command: the function call `states('<entity id>')`.
- No variable reference, no attribute-style access (`states.media_player.x…`), no filter that reads attributes.
- No `data:` on either action call, and no `response_variable`.

**Why this kills the signing oracle:**
- The template uses no variables, so data an HA user passes to the action has nothing to fill in.
- ASSUMPTION, from Jinja2 semantics rather than HA source: passed data can *shadow* a global name such as `states`, but action data
  is plain JSON, never a callable. A shadowed `states(...)` therefore raises, and the command fails without sending. This is why the
  template must use the function-call form only: the attribute form (`states.media_player.x.state`) could be shadowed by a nested
  dict. R0-PR1 tests this against Jinja2's `SandboxedEnvironment` with HA-like globals (R0-TV-25). The owner's go-live check
  repeats it once on the real instance (section 11).
- Everything else in the body is produced by the script itself: kind, seq, the counter epoch, and sent_at.

The result: the most any HA principal who can call actions can do is make the sender push the entity's **real current state** an
extra time. Extra pushes are rate-limited and harmless.

**Residual risk, accepted:** an HA admin can forge the entity's state in HA itself (`POST /api/states`). That falls under "HA is a
trusted sender" (section 7).

**The script (`push.py`)** uses the Python 3 standard library only, about 80 lines, and is shipped in R0-PR1 with its tests.
1. **Check argv.** It must be exactly `[kind, entity, state]`: `kind` is `change` or `heartbeat`, `entity` matches
   `^media_player\.[a-z0-9_]{1,64}$`, and `state` matches `^[a-z_]{1,32}$`. Otherwise exit 2 (`argv`), sending nothing. A state
   with spaces or odd characters is refused at the source. After the key and config are read (step 2), `entity` must equal the
   config's entity id, or exit 7 (`entity`), sending nothing. Check order: argv (exit 2), key (exit 3), config (exit 4), entity
   (exit 7). *Correction (hidden set 3 C48/C47, 2026-11-19):* earlier revisions said `[kind, state]`; the code and the shipped HA
   package (`src/guppi/r0/ha/guppi_r0_package.yaml`) have always used the three-argument form shown above, with `-I -S`. The
   spec text was fixed; the code is unchanged.
2. **Read config and key from files:**
   - `/config/guppi_r0/config.json`: receiver URL, entity id, mode 600
   - `/config/guppi_r0/r0.key`: 32 random bytes, mode 600
   - A missing, empty or wrong-mode key file means exit 3, sending nothing.
3. **Counter.** It keeps its own counter file, `/config/guppi_r0/seq.json` (`{"epoch": <random 64-bit hex>, "seq": <int>}`), under
   an exclusive file lock, with fsync. A new epoch is minted only if the file is missing. No HA `counter` helper is used, so there is
   no counter history in HA's recorder.
4. **Build the body once.**
   ```
   json.dumps({"format": "guppi.ha-tv-push/2", "entity_id": cfg.entity, "state": state, "kind": kind, "epoch": epoch, "seq": seq,
   "sent_at": utc_now_iso_Z}, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
   ```
5. **Sign those exact bytes:** `sig = hmac.new(key, body, hashlib.sha256).hexdigest()`.
6. **Send the same bytes:** a POST with headers `Content-Type: application/json` and `X-Guppi-R0-Sig: v1=<sig>`, timeout 5 s, no
   retry. A failure is a gap.
7. **Stay quiet.** It prints nothing on stdout or stderr except one fixed word on failure (`argv`, `key`, `config`, `seq`,
   `entity`, `send`, `error`), one per exit code: argv 2, key 3, config 4, seq 5, entity 7, send 6, and `error` for any unexpected
   failure (exit 1). It never prints the key, the body, the signature or the URL. *Correction (docs only, 2026-11-19):* earlier
   revisions listed only `argv`, `key`, `send`; the code has always printed these seven words. Pinned by
   `tests/device_intelligence/r0/test_r0_sender_failure_words.py`.

**What HA can see, and where the key lives** (owner choice C10):

| Place | Holds | Not there |
|---|---|---|
| Automation traces | The action name and the step config (literal command names), timing | The key, the body, the signature (no `response_variable`; the key is never in a template) |
| HA logs | A fixed failure word at debug level only | The key, the body |
| `/config/guppi_r0/r0.key` | **The key** | — |
| HA backups | **The key** (ASSUMPTION: full backups include `/config`), the script, the counter file | — |
| Add-ons that map `/config` (File Editor, Samba, SSH) | **Read access to the key** | — |
| Receiver key file on the Mac (`~/guppi-r0/receiver.key`, mode 600) | **The key** | — |
| `secrets.yaml`, templates, the repo, chat, PRs | Nothing | The key must never be put there |

- **Rotation:** at trial end, after any backup is shared or restored elsewhere, and after any trace or log is shared.
- **Assumption, checked at go-live:** `python3` is on the `homeassistant` container's PATH (HA core is Python; the public docs list
  only "ssh, curl, and sh" as examples). The go-live check runs `python3 --version` once through a temporary `shell_command` with a
  response, which is then deleted.

### 3.3 Receiver: body `guppi.ha-tv-push/2` and verification order

**Closed keys, exactly:** `format`, `entity_id`, `state`, `kind`, `epoch`, `seq`, `sent_at`. HA's `last_changed` and `last_updated`
are **not sent**: HA does not move `last_updated` when nothing changed, so it cannot show currency.

**Types:**
- `seq` is a strict JSON integer: `type(x) is int`, not bool, not float, `0 <= seq < 2**53`.
- `epoch` is 16 lowercase hex characters.
- `sent_at` is `YYYY-MM-DDTHH:MM:SS.ffffffZ`.
- The other fields are strings.

**Order** (the first failure drops the body, counts the reason, and stores nothing; a constant `204` is sent for every outcome):
1. `KILLED`: any KILL entry exists (section 6).
2. `RATE`: more than 30 requests a minute, checked before any cryptography.
3. `TOO_LARGE`: more than 1024 bytes.
4. `SIG_HEADER`: not exactly one `X-Guppi-R0-Sig` header matching `^v1=[0-9a-f]{64}$`.
5. `BAD_SIG`: HMAC-SHA256 over the **raw bytes**, compared in constant time. **Nothing is parsed before this.**
6. `NOT_JSON`: strict UTF-8 JSON with duplicate keys rejected (`object_pairs_hook`) and NaN or Infinity rejected.
7. `KEYS`, `FORMAT`, `TYPES`.
8. `ENTITY_NOT_ALLOWED`.
9. `STATE_SHAPE`: does not match `^[a-z_]{1,32}$`. A well-shaped state outside the table is stored as `other`.
10. `REPLAY`:
    - Same epoch with `seq` at or below the last accepted one.
    - An identical body hash within 48 h.
    - A new epoch is accepted with the flag `SEQ_RESET`, at most once per receiver run. A second new epoch in the same run is
      dropped and the owner is told.
    - *How the owner is told (hidden set 3 C52).* Through GUPPI's own answers, nowhere else (no message, mail or notification):
      at the drop the receiver at once appends a counts line to `<trial>/receiver.log` with `dropped.REPLAY_SECOND_EPOCH` above
      zero, and from then on every adapter explanation (a reading, or "no current reading since T") carries the note
      `NOTE_R0_SECOND_EPOCH`: "Note: a second new epoch was dropped; recovery is a manual r0 erase-trial, not a silent reset."
11. `CLOCK_SKEW`: `sent_at` more than 10 min before receipt. A `sent_at` more than 60 s **after** receipt is accepted and flagged
    `CLOCK_AHEAD`; receipt time is used.

**Constant reply, including oversize bodies (hidden set 3, C02).** The reply is the same `204` bytes followed by a normal close.
For a body over 1024 bytes the receiver reads and discards the rest of the declared body, up to 64 KiB and within the 1 s
connection deadline, so the close is not a TCP reset. Limit: a body declared larger than 64 KiB, or still arriving at the
deadline, may end in a reset; that reveals only its size, never a verification outcome.

Drops are counted by reason, including `CLOCK_SKEW` separately, in memory and in counts-only daily lines. The counts line
always includes the `CLOCK_SKEW` and `RATE` drop counts, including zero, so the owner can see both (R0-PR2/PR3; Bedrock
#29 re-check 3 should-fix S2). Dropped bodies are never stored.

The receiver lists every currently retained accepted reading, in receipt order, as `seq`, `kind`, `state`, and receipt
time (`received_at`). The list is readable from the inbox path without taking the receiver lock, so go-live check 4 can
snapshot it while the receiver is running (Bedrock #29 re-check 3 should-fix S3).

### 3.4 Transport (owner choices C2, C3)

- **Network.** The receiver listens only on the VirtualBox host-only interface's address, never `0.0.0.0` and never the LAN.
  - No other VM may be attached to that host-only network.
  - A bind-address test refuses to start the receiver on any other address, or if the configured address is not a real VirtualBox host-only interface (R0-TV-27; an R0-PR2 test).
  - *Offline-checkable range (hidden set 3 C53).* The receiver starts only on an IPv4 unicast address in `192.168.56.0/24`
    (VirtualBox's default host-only network), not its network or broadcast address (`.0`, `.255`), or on loopback
    `127.0.0.0/8` (used by the offline tests; HA in a VM cannot reach the Mac's loopback, so nothing would arrive). The optional
    receiver config key `host_only_cidrs` (one CIDR string or a list of them) may only narrow this to subnets inside those
    ranges. Anything else refuses to start (`bind`): a `host_only_cidrs` of the wrong JSON type (not a string and not a list of
    strings) is `config`; a string or list of strings that does not parse as an IPv4 CIDR, does not narrow those ranges, or is
    an empty list is `bind` (corrected after Bedrock hidden set 4 H4-32: the code always did this, the text said `config` for
    every malformed value; both refuse to start). The ranges are
    `HOST_ONLY_CIDRS` in `src/guppi/r0/defaults.py`. Whether the address is on a real VirtualBox host-only *interface* cannot
    be checked offline and stays a go-live check.
  - The go-live check lists the network's attached VMs.
  - ASSUMPTION: a host-only network reaches only the host and VMs on it.
- **No TLS** under these conditions. HMAC covers integrity, and the network's isolation covers secrecy.
- **Shared fate (accepted for the trial):** a compromise of the Mac reaches both HA and GUPPI.

## 4. Into GUPPI: currency, wording, and the gate

### 4.1 Currency (must-fix 3)

- **Currency is receipt time.** `current_at` is the receiver's receipt time of the latest verified push, change or heartbeat. A
  reading is current while `now - current_at <= 12 min` (two heartbeats plus slack) **and** no host sleep has been detected since
  `current_at`.
- **"Since" is the receipt time of the change push** that set the current value.
- **Wording** names GUPPI's own clock: "HA still reports "playing" (last heard 2 min ago; since 8:09 PM)".
- **Host sleep and wake.**
  - The receiver records wall and monotonic clocks every 30 s. A wall-clock jump of 60 s or more beyond the monotonic clock means
    the host slept. ASSUMPTION: Python's monotonic clock does not advance during macOS sleep; tested with an injected clock.
  - On a detected sleep, every reading taken before it is **not current**. The answer is "no current reading since <sleep time>"
    until a verified push arrives after the wake.
  - Pushes received in the first 6 min after a wake carry `POST_WAKE`.
- **VM and host clocks.** `sent_at` comes from the HA VM's clock and receipt time from the host's. A lagging VM after resume shows as
  `CLOCK_SKEW` drops, counted separately and shown as a gap ("readings arrived with a clock that disagrees"), never as a state.
  Currency never uses `sent_at`.
- **Lost changes.** In `queued` mode a change during a heartbeat run waits and is not lost. Every heartbeat also carries the current
  state, so any lost push is corrected within 5 min.

### 4.2 Carried uncertainty (must-fix 8)

`CLOCK_AHEAD`, `SEQ_RESET` and `POST_WAKE` attach to the reading as carried uncertainties. Under M1's rules a carried uncertainty
turns "probably on" into "may be on" (M1 spec 17) and is named in the `INF_CARRIED` line. New vocabulary phrases are added to the
frozen `TEMPLATES.json`, red-first, in R0-PR3.

### 4.3 Registration: an owner exception in the gate file (must-fix 4)

- **No `tools/` command.** Revision 1's owner-run registration command under `tools/` is withdrawn: it would escape the guard by
  location.
- **The owner records the exception, not this spec (Path A).** An agent may open a one-file pull request that changes only
  `docs/integration/di-enrollment-gate.json`, quoting the owner's words verbatim, with a required `owner_words_source` field: who
  said them, whether they came directly or were relayed, and the date and time in America/Chicago
  (`<who and channel>, YYYY-MM-DD HH:MM CT`). Only the owner approves and merges it.
  - **Merge rule, stated honestly.** `guppi-grokbot` has the Write role, so GitHub would technically let it press merge once the
    pull request has the owner's approval and a green `test`. What stops it is GUPPI Lead's standing rule never to merge, not a
    GitHub setting.
  - **Suggestion only (this PR changes no setting):** the owner could add a second branch ruleset targeting `main` with the
    **Restrict updates** rule ("only users with bypass permissions can push to matching branches") and only himself (the
    Repository admin role) on its bypass list, so only he can update `main`, merges included. The existing `Main` ruleset keeps
    its empty bypass list. ASSUMPTION: not tested on this repository; after adding it, check that the owner's own merge still
    works and that `guppi-grokbot` cannot merge.
  - **Order.** No entry pull request opens before `.github/CODEOWNERS` lists the gate file on `main` (this PR). The owner never
    pushes to the entry branch and never opens the entry pull request himself: his push would be the latest push, and the
    ruleset would then need another approver, which could only be `guppi-grokbot`.
  - A merged entry pull request is not the setup yes and not the first live session yes (section 11). Once the entry expires,
    `test` is red on `main` and on every pull request until a removal pull request lands.
- R0 can register its source only after that entry is on `main` in `docs/integration/di-enrollment-gate.json`, **in the owner's
  own words, dated**. The entry names:
  - exactly one non-DI, read-only source
  - the exact source id, resource and property `media_state`
  - "no consumer, never actionable"
  - a separate kernel database file
  - an expiry date equal to the trial end (C6)
- **Conditions R0-PR3 implements and tests:**
  1. **Exact scope.** The registration must match the entry exactly: source id, resource, property, kernel DB path, not DI. Any
     other registration fails CI.
  2. **The gate stays open.** `status` stays `"open"`, and the exception never counts toward `gate_may_close` (a test asserts
     `gate_may_close` ignores `owner_exceptions`).
  3. **Repo-wide scan.** The enrollment scan of `test_m1_blockers.py` widens from `src/` to every Python file outside `tests/`
     (which includes `tools/` and any script). Any registration that is not the exact exception fails.
  4. **Expiry.** CI fails on any date after the exception's expiry, and R0-PR3's runtime checks `expires_on` itself rather than
     relying on CI. A second trial needs a new owner entry.
  5. **The 7 raw readers never open the R0 DB.** Those are the non-choke-point modules in `raw_read_allow`.
     - Static check: none of them imports the R0 modules or the R0 config.
     - Runtime check: `sqlite3.connect` is hooked during the R0 tests and the readers' own tests, and the R0 DB path is opened only
       from the R0 adapter.
  6. **Base.** R0-PR3 is built on current `main` (post-#26, `9dc17a8` or later).
- **Known limit.** The guards are AST scans. Computed attribute names, `exec`, and dynamic imports are not caught (DI-1-M1-RESULTS
  section 6). Owner review remains the backstop. R0 modules additionally may not use `getattr`, `setattr`, `exec`, `eval` or
  `importlib` (static test).
- **How M1 treats the source.** With one device root, M1 never calls it actionable, and R0 has no consumer.

## 5. Retention and erasure (must-fix 7, part 2; owner choice C5)

- **The trial directory** (`~/guppi-r0/trial-<start date>/`, mode 700) holds:
  - the inbox JSONL (the list of every retained accepted reading: `seq`, `kind`, `state`, receipt time)
  - the R0 kernel database (a separate file)
  - the counts-only receiver log (always includes `CLOCK_SKEW` and `RATE` drop counts, including zero)
- **Limits:**
  - inbox records: **48 hours**
  - trial kernel DB: deleted whole **7 days after trial end**
  - no backups: excluded from Time Machine and cloud sync
- **No scheduler.** Purge of stale inbox records runs at receiver start, on every append, and at adapter start. After Chicago midnight of the trial-end date plus
  7 days, the receiver and adapter refuse to run and purge, **at start and while running**. The erase instant is Chicago midnight of that date (for trial_end 2026-11-18, 2026-11-25 00:00 America/Chicago, which is 06:00 UTC). UTC midnight is 6:00 PM CT the day before. The trial+7 erase **always runs**, including
  when a KILL file exists, and when the gate entry is expired, removed or closed, or the gate file is missing. KILL stops intake, never
  deletion. If that erase date passes while the receiver is already running, it stops accepting data at once: the next request is
  refused as `EXPIRED`, nothing is stored, inbox and replay data are purged the same way as the start-time purge, a date-only erase
  line is written, and `serve_forever` exits cleanly, even if a KILL entry is already present. A sleeping laptop therefore never keeps
  data past its limit by more than the time until GUPPI next starts, or, if it is already running, the next request or accept tick.
- **Erase record.** Every purge or erase appends one counts-only line to `~/guppi-r0/erasures.log`: date, files removed, records
  removed, bytes. No content and no ids.
- **Erasure is file-level.** The kernel ledger is append-only, so forgetting one reading is not supported. This is disclosed to the
  household (C11).
- **Go-live checks:** Time Machine exclusion, Spotlight exclusion (`.metadata_never_index`), and that APFS local snapshots do not
  cover the trial directory (ASSUMPTION: snapshots can hold copies).
- **Nothing leaves the Mac.** No telemetry, cloud, repo, issue, PR or chat copies.

## 6. Kill switch (must-fix 7)

| Layer | How | Effect | Outside GUPPI code? |
|---|---|---|---|
| K1. HA | The owner turns off the automation (one toggle) | Nothing is sent | **Yes** |
| K3. Key | The owner deletes or rotates `/config/guppi_r0/r0.key` or the receiver key | The sender exits, or every body fails `BAD_SIG`; the receiver refuses to start without a key | **Yes** on the HA side |
| K2. GUPPI | Any entry named `KILL` in the trial directory (file, directory, symlink, unreadable or empty), or `r0 stop` | Receiver: drops every body `KILLED` and exits within 5 s. Adapter: stops reading the inbox. Answers: "R0 is stopped by the owner; no current reading", never the last reading as current | No (GUPPI code), and tested |
| Erase | `r0 erase-trial` | Deletes the trial directory after K2 and writes an erase record. Without a prior K2 (no KILL entry) it refuses and does not stop first | — |

- Kill and erase stay separate. KILL stops intake, never deletion: the trial+7 erase still runs if a KILL entry is present.
- If the existence check itself errors (a permission error on the directory), that counts as killed. Kill fails closed.
- **Erase without a prior K2 (hidden set 3 C49).** `r0 erase-trial` refuses: exit 2 with "r0 erase-trial requires K2 first (a
  KILL entry)". Nothing is deleted, no KILL entry is created, no erase marker and no erase line are written. It never stops
  first; the owner runs `r0 stop`, then `r0 erase-trial`.
- **A moved or swapped folder counts as stopped (hidden set 3 C50).** If the trial folder that the receiver or adapter started on
  is renamed, moved, removed or replaced (a swap), that counts as stopped, with no KILL entry needed. The receiver checks the
  folder it holds open (`st_dev`/`st_ino`), drops every body as `KILLED` and exits within one 0.25 s idle tick; its writes go
  through the held folder, never the new one. The adapter answers "R0 is stopped; trial data erased; no current reading" for the
  rest of that instance and never reads the new folder (that fixed text is also used when the folder was only moved). A restart
  on a fresh folder is a new run.
- **Drills** (C13): K1, K2 and K3 once during the setup session (after the setup yes, after a first test reading, and before the first live session yes) and once at the end of the first live session, plus a **kill while ingesting** drill
  (K2 during a burst; the answers must stop within 5 s).
- **A symlinked trial folder is refused (K-R0-8).** The receiver refuses to start (`config`) when the configured trial folder is
  itself a symlink, dangling or not, like the adapter ("trial directory must not be a symlink"). It writes nothing through the
  link (no `receiver.lock`, replay file or log line). It also opens the folder it holds with `O_NOFOLLOW` **before** taking
  the lock, and opens `receiver.lock` relative to that held folder, never by path (follow-up S1 after Bedrock delta-r3), so a
  swap to a symlink between the check and the open is refused (`config`) with nothing created through the link. Because
  `O_NOFOLLOW` covers only the last name, the receiver also re-checks the folders between `~/guppi-r0` and the trial folder, and
  `~/guppi-r0` itself, after it opens the folder and before it takes the lock, and refuses (`config`) unless the folder it holds
  is still the folder at the path (follow-up review fix round 1). A link left in place, or swapped in for the open and back out,
  is refused with nothing created. Last, it walks up from the folder it holds with `..` (through the handle, never by path),
  from the trial folder to the home folder (to `/` for a trial folder outside home), and refuses (`config`) unless every folder
  on the way has the device and inode of the matching path folder (`lstat`; follow-up delta 1). Folders cannot be hard-linked,
  so this proves the held folder is the folder at the path at the moment of the walk, whatever the path resolved to at the open:
  two swaps (a link kept through the open and the identity check, then removed before the re-check) are refused too. Remaining
  limit, stated precisely: the walk does not stop someone with write access to the owner's home folder from **renaming** real
  folders (not links) into place before the walk; the folder then held really is the folder at the path when the walk ends, and
  every later write goes through that handle. No link-swap window is known to remain. The walk opens each folder from the trial
  folder up to home for reading, so a folder on that chain the owner cannot read refuses too. The adapter's purge lock (`trial_lock`) does the same and refuses
  with `lock`. Fail closed: if the check itself errors, it refuses. A trial folder the receiver cannot open (for example mode
  000 or 100) refuses to start with `config`, and `trial_lock` on a folder without read permission (for example mode 300)
  refuses with `lock` (S1 changed these from `lock` and from taking the lock; decided by GUPPI Lead, listed for Ben).
- **A symlinked root or parent is refused (K-R0-9).** The receiver applies the adapter's rule: it refuses to start (`config`)
  if `~/guppi-r0` itself is a symlink (whatever the trial path), if any folder between `~/guppi-r0` and the trial folder is a
  symlink, or if the trial folder's parent resolves through a symlink (also for a trial outside `~/guppi-r0`). A missing
  `~/guppi-r0` is not a refusal. The check runs before anything is written, and if it errors the receiver refuses.
- **Go-live check: the home folder (follow-up S2 after Bedrock delta-r3).** If the owner's home folder (or `~/guppi-r0`)
  resolves through a symlink, K-R0-9 refuses every start (fail closed, but a go-live surprise). `python -m guppi.r0
  check-home` applies the same rule to a trial folder under `~/guppi-r0` and prints `check-home: ok (no symlink in the home
  folder or ~/guppi-r0)` (exit 0) or `check-home: refuse: the home folder or ~/guppi-r0 resolves through a symlink, so R0 would
  refuse every start (K-R0-9)` (exit 2). If no home folder can be found it prints `check-home: refuse: the home folder cannot be
  found, so R0 would refuse every start` (exit 2). It reads paths only and writes nothing. It checks the home folder of whoever
  runs it, so it must run as the same user, with the same environment, that runs the receiver. It is a runbook go-live check
  (section 6.5); it changes no refusal.

## 7. Threat model (R2, for this source)

**Assets:**
- the household's viewing pattern, which reveals presence and routine (sensitive)
- the HA control surface
- GUPPI's evidence integrity

| Threat | Mitigation | Residual risk |
|---|---|---|
| GUPPI is used to control HA | No HA credential on the GUPPI side; no outbound network in R0 code (static plus runtime tests); constant 204 replies; no `response_variable` | None through R0 (shared host aside) |
| A false push signed by HA's sender (signing oracle) | No call variables; a function-call-only template; script-owned body fields; argv check | An HA principal can trigger an extra push of the **real** state; an HA admin can forge the entity's state inside HA |
| Key leak via traces or logs | The key is never in a template, argv, stdout, `secrets.yaml` or a response | — |
| Key leak via HA backups or `/config` add-ons | Named in C10; rotation rules | Anyone with a backup or `/config` access can sign until rotation |
| A spoofed push from the network | Host-only bind; no other VM; HMAC; rate limit before HMAC | Without the key: drops and gaps only |
| Parser tricks | Verify before parse; duplicate keys rejected; strict types; 1 KB cap; closed keys | — |
| Replay or reorder | epoch plus seq, a 48 h body hash, receipt-time currency | A reorder within a heartbeat shows as a change |
| HA is wrong or compromised | R0 says "HA reports X", never "X is true"; power is never a fact | Out of R0's reach |
| Over-collection | No attributes sent or accepted; `other` without the raw value | — |
| Host sleep misread as current | Wall/monotonic jump detection; receipt-time TTL; `POST_WAKE` | Long gaps limit usefulness |
| Leak at rest on the Mac | Mode 700; 48 h and trial plus 7 d limits; exclusions; erase | Disk access on the Mac = the data |
| Gate bypass by location | Owner exception plus repo-wide scan plus expiry | AST-scan limits (4.3) |
| Scope creep | Allow-list tests, the frozen vocabulary, the gate | Each further source reopens the gate |

## 8. Acceptance tests (pre-registered; offline; synthetic fixtures)

### 8.1 Withheld set (pre-registered)

- **Bedrock's withheld set:** **WH-01 to WH-15 (15 cases)**, at `/workspace/pbca/guppi-r0/WITHHELD/` (outside the repo).
- **Hash commitment:** sha256 `9cd4948783f90384facb4826555291cae086b9f660723c4cf63117535c71bcd9`.
- **Categories** (from the critique): parsing ambiguity, allow-list exactness, signature header edge cases, verification order,
  heartbeat currency, host sleep gap, carried-flag wording, reordering, fail-closed kill, kill reaching stored data, retention without
  a scheduler, gate registration scope, HA-side YAML lint, log and failure hygiene.
- **Discipline:**
  - The implementer does not read it.
  - It is run once, in R0-PR3, on the PR head.
  - Every result is reported, and misses are recorded, never repaired into passes.
  - The hash is committed to the repo in R0-PR1 before any receiver code.

### 8.2 Cases written red-first in the PRs that build them

| Id | Case | Expected |
|---|---|---|
| R0-TV-1 | A valid `playing` push, fresh, nothing carried | `OBS_MEDIA` "playing", "probably on" inference and the uncalibrated note; power `unknown` |
| R0-TV-2 | `paused`, `idle`, `buffering` | Exact values; `idle` never yields "off"; paused and buffering only "may be on" |
| R0-TV-3 | `off`, `standby`, `on`, an unlisted state | Stored as `other`, with no raw value; no "TV off" |
| R0-TV-4 | `unavailable`, `unknown`, a malformed state | No value / no value / `STATE_SHAPE` |
| R0-TV-5 | Another `entity_id` | `ENTITY_NOT_ALLOWED`; nothing stored |
| R0-TV-6 | An extra key (`attributes`, `last_updated`) or a missing key | `KEYS` |
| R0-TV-7 | Bad signature; wrong version; signature over other bytes; **two signature headers**; uppercase hex | `SIG_HEADER` or `BAD_SIG`; constant-time compare via a test seam |
| R0-TV-8 | A replay; a lower `seq`; a new epoch once; a second new epoch | Dropped / dropped / accepted with `SEQ_RESET` / dropped and owner told |
| R0-TV-9 | `sent_at` 11 min old; 2 min ahead | `CLOCK_SKEW` (counted separately, shown as a gap); accepted with `CLOCK_AHEAD` |
| R0-TV-10 | Heartbeats stop for 13 min | Not current: "no current reading since T"; never "off" or "idle" |
| R0-TV-11 | Resume burst: old sends, then a fresh change | Old ones `CLOCK_SKEW`; the fresh one accepted with `POST_WAKE`; the gap noted |
| **R0-TV-12** (rewritten) | Steady `playing` for 30 min: the state never changes; heartbeats arrive every 5 min | **Current throughout, because currency is heartbeat receipt time**; "since" stays the first change's receipt; current ends 12 min after the last heartbeat |
| R0-TV-13 | 2 KB; 40 requests a minute; non-JSON after a valid signature | `TOO_LARGE` / `RATE` (before HMAC) / `NOT_JSON` |
| R0-TV-14 | A KILL file, a KILL directory, an unreadable KILL, `r0 stop` | Every case: receiver drops and exits within 5 s, adapter stops, answers say stopped |
| R0-TV-15 | No key, an empty key, a wrong-mode key, two entities configured | The receiver refuses to start; the sender exits without sending |
| R0-TV-16 | Static: R0 receiver and adapter modules import no HTTP client, socket connect, DNS, websocket, HA library, `getattr`, `exec` or `importlib` | Passes; a mutation adding one fails |
| R0-TV-17 | Runtime: the receiver under `unshare -rn` with a loopback test socket | Works; any outbound attempt raises |
| R0-TV-18 | The response is the same for accept, drop and kill | Same status, empty body |
| R0-TV-19 | Purge at start, on append, at adapter start; Chicago midnight of trial end + 7 d at start and while running, including when a KILL file exists | Exact files removed; refuse to run or refuse as EXPIRED mid-run; counts-only erase record written; serve_forever exits cleanly; KILL does not skip the erase |
| R0-TV-20 | The receiver log and erase log | Counts only; no body, key, signature, entity id or state (scanned) |
| R0-TV-21 | A secret-shaped string in the repo or fixtures | The CI secret scan fails |
| R0-TV-22 | Registration that does not match the owner exception exactly; a registration from `tools/`; after expiry | Each fails CI |
| R0-TV-23 | Every R0 answer | Passes the frozen M1 oracle (`conforms`) |
| R0-TV-24 | HA YAML lint | Mode `queued`; state trigger `to: null`; one entity; no `data:`, `response_variable` or variable reference; function-call form only; placeholders, no secrets |
| R0-TV-25 | **Signing oracle.** The two command templates rendered in a Jinja2 `SandboxedEnvironment` with an HA-like callable `states`, plus action data `{"states": "paused"}`, `{"states": {"media_player": {...}}}`, `{"x": 1}` | The real state is rendered with data that does not shadow; shadowing data makes the render raise; no data value appears in the output |
| R0-TV-26 | **Sender script** with an injected clock, key and URL sink: argv checks; missing or wrong-mode key; counter epoch and lock; body bytes; HMAC | Golden fixture: the exact body bytes and signature for fixed inputs; the bytes signed are byte-identical to the bytes sent; nothing printed but the fixed failure words |
| R0-TV-27 | The receiver bind address is `0.0.0.0`, is not the configured host-only address, or the configured address is not a real VirtualBox host-only interface | Refuses to start |
| R0-TV-28 | Duplicate JSON keys; `seq` as `true`, `1.0`, `"1"` or `2**53` | `NOT_JSON` / `TYPES` |
| R0-TV-29 | Sleep detection: wall jump of 60 s or more beyond monotonic | Readings before the sleep stop being current at once; post-wake readings carry `POST_WAKE` → "may be on" |
| R0-TV-30 | `CLOCK_AHEAD`, `SEQ_RESET` or `POST_WAKE` on a `playing` reading | "may be on", with the carried line naming the reason |
| R0-TV-31 | Owner exception | `gate_may_close` ignores it; the gate stays open; the 7 raw readers never open the R0 DB (static plus `sqlite3.connect` hook) |
| R0-TV-32 | Kill while ingesting | Answers stop within 5 s; no inbox record is written after the KILL entry appears |

**Mutation run:** at least 40 mutations across the sender, verifier, receiver, adapter, purge and gate checks, reported with survivors.

## 9. PR split (riskiest first; each reviewable in under 15 minutes; red tests first, a Bedrock red-team, the full offline suite and CI)

| PR | Branch | Contents | Not in it |
|---|---|---|---|
| R0-PR1 | `agent/r0-tv-sender` | **The HA side and the signing scheme:** the YAML (3.2) with placeholders; `push.py`; the body format and the receiver-side verifier (3.3) as pure functions; the golden body and signature fixture generated by the sender with fixed inputs; the withheld-set hash committed; R0-TV-5..9, 13, 21, 24, 25, 26, 28 | No sockets, no kernel |
| R0-PR2 | `agent/r0-tv-receiver` | The local receiver: bind rules, kill (all forms), key and config loading, refuse-to-start, counts-only logs (always including `CLOCK_SKEW` and `RATE` drop counts), inbox append, a list of every retained accepted reading (`seq`, `kind`, `state`, receipt time), purge on start and append; no-outbound guards; R0-TV-14, 15, 16, 17, 18, 19 (inbox part), 20, 27, 32 (receiver part) | No kernel |
| R0-PR3 | `agent/r0-tv-adapter` | **Requires the owner's gate exception to be recorded first.** On post-#26 main: inbox to kernel through the M1 choke point; receipt-time currency; sleep detection; carried flags; new frozen templates; the repo-wide enrollment scan and exception checks; DB purge and refuse-after-expiry; the withheld-set run; R0-TV-1..4, 10, 11, 12, 19, 22, 23, 29..32; results doc | No live config |
| R0-PR4 | `agent/r0-tv-runbook` | Docs only: the owner runbook (key generation on the Mac and in HA, host-only network setup and checks, exclusions, drills, household notice text including what the counter file and traces hold) and the go-live checklist (section 11), in [`R0-TV-OWNER-RUNBOOK.md`](R0-TV-OWNER-RUNBOOK.md) | No secrets, ids or addresses |

## 10. Owner setup choices before go-live (each with a recommended default)

| # | Choice | Recommended default |
|---|---|---|
| C1 | Where the receiver runs | The MacBook's host OS, from a trial directory |
| C2 | Network | VirtualBox host-only network only; no other VM attached; the receiver bound to its address (tested) |
| C3 | TLS | None, under C2's conditions |
| C4 | Heartbeat and currency | Every 5 min; a reading is current for 12 min after the last verified push **arrives** (GUPPI's clock, not HA's) |
| C5 | Retention | Inbox 48 h; trial database deleted at Chicago midnight 7 days after trial end, enforced at start and while running, including when a KILL file exists; no backups or sync |
| C6 | Trial length | 14 days, then stop, run the drills, and decide |
| C7 | Who can read answers | The owner only |
| C8 | States | Store playing, paused, idle and buffering; anything else as "other"; the raw value only if the owner opts in |
| C9 | Attributes | None |
| C10 | Key custody | A random key in `/config/guppi_r0/r0.key` and on the Mac (mode 600). It also sits in HA backups and is readable by add-ons that map `/config`. Never in `secrets.yaml`, templates, the repo or chat. Rotate at trial end and after sharing any backup, trace or log |
| C11 | Household notice and consent | Required: what is read, why, for how long, who sees it; disclose that HA keeps automation traces and the sender keeps a counter file |
| C12 | When the Mac sleeps or leaves | Nothing is queued; GUPPI shows the gap |
| C13 | Drills | K1, K2 and K3 once during the setup session (after the setup yes, after a first test reading, and before the first live session yes) and once at the end of the first live session, plus kill-while-ingesting |
| C14 | Entry gate | Option B (package section 4), plus the scoped owner exception in the gate file (4.3), recorded by the owner |

## 11. Before go-live (a separate final sign-off; not part of any PR)

The phone-first owner runbook, the drill scripts, the household notice, and an expanded checklist that turns each ASSUMPTION into an owner check are in [`R0-TV-OWNER-RUNBOOK.md`](R0-TV-OWNER-RUNBOOK.md). That document authorizes nothing live.

1. **Package conditions.** Every package L1 to L12 condition has evidence in the repo.
2. **Merged and reviewed.** R0-PR1..4 are merged by the owner, the withheld set has been run, and Bedrock's findings are closed or
   recorded.
3. **Choices and exception.** The owner records C1 to C14 and the gate exception (4.3) in his own words, dated.
4. **Household consent** (C11) is recorded.
5. **Live checks on the owner's instance, run by the owner.** Explicit approval first, then:
   - `python3` exists in the container
   - shadowing data makes the sender fail (R0-TV-25 repeated once)
   - only one VM is on the host-only network
   - exclusions are in place
   - drills K1 to K3 and kill-while-ingesting
6. **No recording yet.** Real recordings become fixtures only after the owner approves it, anonymized.

## 12. Disagreements with the critique, recorded

- **Must-fix 9 (citation of package section 12).** Bedrock's input copy of the package predated PR #25. On `main` the package does
  have section 12 ("What M1 changes for R0", added by #25, `dfbf86c`). The citation is kept, made precise, and linked.
- **STALE_SEND window.** The 10-min window is kept, as Bedrock also recommends, renamed `CLOCK_SKEW` and counted separately.

## 13. How the critique was addressed

| Bedrock item | Where |
|---|---|
| MF1: name a real signing mechanism | 3.1, 3.2 (`shell_command` sender script, true HMAC-SHA256), R0-TV-26 |
| MF2: no call variables; render once, sign the same bytes; kill the oracle | 3.2, R0-TV-24, 25, 26 |
| MF3: currency from heartbeat receipt; rewrite R0-TV-12; post-sleep, VM clock, single mode | 4.1, R0-TV-9, 11, 12, 29; mode `queued` |
| MF4: drop `tools/`; owner exception with 6 conditions | 4.3, R0-TV-22, 31 |
| MF5: R0-PR3 after #26 | Header and 4.3 (#26 merged as `9dc17a8`); the computed-name limit is recorded |
| MF6: HA YAML and signing fixture in R0-PR1 | 9 |
| MF7: kill stops adapter and answers; any KILL means stop; purge without a scheduler | 5, 6, R0-TV-14, 19, 32 |
| MF8: CLOCK_AHEAD, SEQ_RESET, post-wake are carried | 4.2, R0-TV-30 |
| MF9: section 12 citation | Header, 12 |
| Should-fixes: verify before parse, rate before HMAC, duplicate keys, strict `seq`, SEQ_RESET bounds, switch wording, erase record, snapshots and Spotlight, queued mode with `to: null`, skew counts | 3.3, 5, 6, 3.2, R0-TV-28 |
| Q5 owner choices C2, C4, C5, C8, C10, C14 changed; C11 and C13 extended | 10 |

**Sources** (public HA docs only; no household information was sent):
- https://www.home-assistant.io/integrations/shell_command/
- https://www.home-assistant.io/docs/automation/modes/
- https://www.home-assistant.io/triggers/state/
- https://www.home-assistant.io/docs/automation/testing/
- plus Bedrock's list in its critique
