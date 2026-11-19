# R0: decision package for the first read-only Home Assistant integration

**Status: proposed, 2026-10-13, for the owner's review. This document decides nothing.** Every owner decision in it is marked **Open**,
and every default is a *recommendation* that binds nobody until the owner records it. Nothing here implements an integration, acquires a
credential, connects a device, or deploys anything. It is the first task (R0) of the milestone "first approved read-only Home Assistant
integration"; the dependent design work (R1 onward) waits for the owner's answers.

Base: `main` at `9b58b61` (Everyday 0.1 complete for simulation only; `docs/STATUS.md`, section 6 lists the live-use decisions that stay open).

## 0. What this package asks, in one page

1. **Confirm or change the proposed first scope** (section 1): observe the living-room TCL Google TV's *power state* through a local Home Assistant
   instance, read-only, nothing else.
2. **Answer the inventory** (section 2): whether Home Assistant exists, what runs it, and what equipment is on it. When this package was first written the repository
   contained no evidence either way, and this session cannot and must not look. The owner has since **reported** an instance and part of its
   inventory (section 11); the rest of section 2.2 is still open, and none of it has been independently verified.
3. **Decide the open questions** in section 3, in the order of section 8. The ones that change what gets built are: the ownership model, who may
   read the TV state, how TV state is classified, where GUPPI runs, who holds the credential, and the entry gate.
4. **Choose an entry gate** (section 4): finish all research preconditions first (Option A), or a narrower risk-based gate with documented deviations (Option B).
5. **Accept or amend the threat-boundary requirement** (section 5): read-only must not depend solely on GUPPI's own code while a credential could write.

Until those are answered, live access stays blocked (section 6).

## 1. Proposed initial scope (subject to the owner's confirmation)

| In | Out (not proposed, not authorized) |
|---|---|
| Observe the **power state** of the living-room TCL Google TV, as `living_room.tv` / `power`, read-only | TV input, volume, apps, playback; any command to the TV |
| Through a **local** Home Assistant instance only | Any cloud path, remote access, Nabu Casa, or vendor cloud call by GUPPI |
| One source, one resource, one property | The lamp, the front-door lock, cameras, or any other Home Assistant entity |
| Evidence only: GUPPI records what it observed and how sure it is | Any action, any recommendation that acts, any consumer of kernel actionability |

**Why this first source.** It is a single low-consequence signal, and Everyday 0.1 already modeled this resource in simulation (the TV power
property, its code table, the verdict rules, the probe/hub distinction). A replacement integration still starts with no approved meaning and no
authority, so the move from simulated to live is a *new source* that goes through the normal propose, conformance, approve path (VISION section 10).

**Two things to notice about it.**
* **It is not harmless data.** When a household's TV is on is a presence and routine signal. Everyday 0.1 treated TV and lamp *state* as sensitive
  until the owner classifies it (O-2). That classification is Open for the live source (section 3, item 3).
* **Power state is the hard part of a TV.** Whether a Google TV in standby shows as `off`, `unavailable` or something else depends on the
  integration, so the first live mapping may produce `INVALID` (not `off`) more often than the simulation did (section 2.3).

## 2. Does Home Assistant exist, and what is actually configured?

### 2.1 What was checked, and the result
| Check | Result |
|---|---|
| The repository (`docs`, `src`, `tools`, `README.md`) for any Home Assistant host, address, port, entity id, TV model or integration | **Nothing** at the time of the check. The only textual hits were numeric strings inside synthetic test fixtures; no real instance, host or device was recorded. The only record added since is the owner's report in section 11, which is owner-reported, not an observation by GUPPI or the agent. |
| The research (`docs/research`) | Recommends Home Assistant as the *physical-world integration plane* and says "Home Assistant only after synthetic contracts pass; begin read-only". It describes Home Assistant in general, not this household's. |
| Everyday 0.1 | Uses a **simulated** Home Assistant with invented entity ids (`media_player.living_room_tv` and so on). Those ids are placeholders, not an inventory. |
| A live probe of the household network | **Not done, and not permitted.** This session runs in a cloud container with no access to the home, and the task forbids connecting anything. |

**Conclusion of the original check: the repository held no record of a Home Assistant instance or its equipment. Only the owner can say.**

**Update (2026-10-13):** the owner has since **reported** that an instance exists and described part of its inventory (section 11). This package treats
that as owner-reported information: it is recorded, relied on for planning, and not independently verified. The agent has not observed the instance,
the network or any device, and nothing in this package claims it has.

### 2.2 The inventory the owner is asked to supply (no credential is needed, and none should be sent)
Please answer in plain words. Do **not** paste tokens, passwords, or full URLs that embed a secret.

1. **Is there a Home Assistant instance today?** *(Owner-reported: yes, section 11.)* If not, standing one up is a separate task with its own decisions (R9, section 6), and this
   milestone cannot proceed until it exists.
2. **What runs it:** Home Assistant OS, Container, Core or Supervised; the Home Assistant version; the machine it runs on; whether it is
   always on; whether it is backed up.
3. **How it is reached:** on the home network only, or also remotely (Nabu Casa, a reverse proxy, a VPN). This decides the exposure of any credential.
4. **Who has accounts:** how many users, which are administrators, whether two-factor sign-in is on, whether anyone else (family, guests, a
   contractor) can sign in.
5. **How the TCL Google TV is connected:** which integration provides it (for example Android TV Remote, Google Cast, an ADB-based integration,
   or something else), when it was added, and the entity id(s) it exposes.
6. **What state the TV entity shows** when the TV is on, when it is in standby, when it is fully off, and when it is unreachable
   (the exact words: `on`, `off`, `standby`, `idle`, `unavailable`, `unknown`). A screenshot or a copy of the entity's history with no
   secrets is enough.
7. **What else is on that instance**, even though it is out of scope. In particular: **locks, alarm panels, garage doors, cameras, anything that can
   unlock or open something.** This sets the damage a leaked credential could do, whatever GUPPI intends to read (section 5).
8. **Whether other household members know** their TV viewing times would be observed, and whether any of them objects (section 3, item 8).

### 2.3 What is known in general about a Google TV in Home Assistant (to be verified against the real set)
* The official **Android TV Remote** integration is local and is the usual route for Google TV; it exposes a media player and a remote entity, but
  its own documentation says that, because of API limits, **it does not show playback status** ([Home Assistant: Android TV Remote](https://home-assistant.io/integrations/androidtv_remote)).
* Home Assistant's design guidance is that a device which is in standby and which Home Assistant *can* wake should appear as `off`, and one it
  cannot wake as `unavailable` ([community discussion](https://community.home-assistant.io/t/lg-webos-tv-bringing-back-the-classic-availability-behaviour/1019363));
  **I found no source that says which of these a TCL Google TV reports in standby.** This is exactly the sort of thing the inventory in 2.2 (6) settles, and
  the first mapping must be built from what the real set does, not from this guess.
* TCL owners report that ADB debugging may not be available on the set, and some use a **smart plug with energy monitoring** as a power-state
  proxy ([community thread](https://community.home-assistant.io/t/android-tv/267530)). Such a plug would be an *independent probe* in the sense of Everyday 0.1 (a separate
  path that does not run through the TV's integration); it is also a second device with its own credential and privacy footprint, so it is an
  option to weigh, not a recommendation.
* In Everyday 0.1 an `unavailable` or unreadable state became an `INVALID` observation, and the verdict rules never turn it into "off". The live mapping
  inherits that, so a TV that reports `unavailable` in standby would read as *invalid evidence*, not as *off*.

## 3. Open decisions (from `docs/STATUS.md`, section 6), with conservative defaults

Each row: what is being decided, **what it controls for this first source**, a **recommended conservative default**, and the trade-off. None is decided.

### 3.1 The decisions that shape what is built

| # | Decision (STATUS section 6) | Recommended conservative default for the first source | Trade-off |
|---|---|---|---|
| **1** | **Principals and authentication.** Who is a principal, how authenticated, who may approve in the owner's place, whether an unauthenticated request may ever act. | **Reading** the TV state is allowed only to the **owner as a named principal** over a direct channel; no one else, no unauthenticated reads, **no approval authority is delegated**. Because the source is read-only, *no action authority is involved at all*. Real authentication of people is **not** built in this milestone: it stays simulated and out of the live path. | Conservative: only one person can ask what the TV is doing. Cost: household members cannot ask GUPPI "is the TV on?" until principals exist. |
| **2** | **Sensitive and consequential.** | Classify the TV power state as **sensitive** (it reveals presence and routine), as Everyday 0.1 did for TV state. Reading is a sensitive read: needs a strong principal and a grant (D2, D3). It is **not** consequential (no action). | Safe default. Cost: cannot show it to guests or on shared displays. The owner can later declassify. |
| **3** | **External-data policy.** What may leave the home; whether any cloud, remote access, telemetry or off-site backup is allowed. | **Nothing leaves the home.** The integration is LAN-only: Home Assistant to GUPPI, both local. No cloud model sees TV state, no telemetry, no off-site backup of the evidence ledger for this source, and **GUPPI itself makes no outbound call for this source**. | Strongest privacy. Cost: no remote check-in, no cloud-assisted features. Note that the *TV's own* cloud use is outside GUPPI and not governed by this decision. |
| **5a** | **Credential custody** (the "entry gate" decision about how a Home Assistant credential is held). | **Preferably GUPPI holds no write-capable Home Assistant credential at all** (section 5, Pattern P). If a credential must exist, it is a **dedicated, per-integration, revocable** one held by a **separate enforcement point**, not in the GUPPI repository, logs, or process arguments, never shared, rotated on a schedule the owner sets, with an owner-run revocation drill (R12). | Pattern P needs a one-time Home Assistant configuration by the owner. Holding a credential is simpler but widens the blast radius (section 5). |
| **5b** | **The entry gate** itself. | See section 4 (Option A or B). | See section 4. |
| **6** | **Retention, erasure and recording law.** | **Retention declared before the first live byte is stored**: keep TV-power observations for a short stated period (the owner chooses), with the append-only evidence ledger's nature disclosed (it cannot forget; erasure is a separate unresolved design question, VISION section 9). **Do not start a live source until the owner has decided how forgetting works for it**, and a recording-law review for the household's jurisdiction is **proposed as not required for a TV on/off state alone (this is not legal advice; the owner decides)** but **is** required before any camera or audio source. | Delaying live data until retention is settled is slower but honest: the evidence ledger is append-only by design, so a mistake here cannot be quietly undone. |
| **7** | **Hosting and hardware.** Where GUPPI's core runs. | **Run GUPPI on a machine the household controls on the home network, not in the cloud.** The development MacBook is acceptable for the first *time-boxed* trial only; a permanent always-on host is a separate decision and is **not** needed to run the first trial. | A laptop sleeps and moves; a trial on it proves little about reliability. A permanent host is a larger commitment and is decided later. |
| **9** | **Ownership model.** Whose GUPPI: the household's shared intelligence, the owner's personal one, or both. | **Treat it as the owner's personal instance for this milestone**, with household members informed (below). Do not build shared-household authority. | Simplest and most conservative. Cost: it does not yet serve the household as the vision intends; that choice remains Open and is not made by this milestone. |

### 3.2 The remaining decisions, and whether they block this source

| # | Decision | Blocks the first read-only source? | Recommended handling |
|---|---|---|---|
| 4 | First action consumer (may an action path consume kernel actionability or the eligibility gate?) | **No.** There is no action. | Keep **no consumer**, as in Everyday 0.1 (O-3). Revisit only for live actions. |
| 8 | Authority levels (what is low-risk, security-critical) | **No** (read-only). | Stays Open; not exercised. |
| 10 | Sequencing the rest of the vision | **No.** | Stays Open. |
| 11 | Records housekeeping (B-F2-3 close-out, stale lines) | **No**, but it is unfinished work on record. | Optional, separate. |
| 12 | Adoption of the vision | Already adopted (PR #8). | None. |

### 3.3 Household awareness and consent (an obligation, not an Open decision to skip)
FP-M5's acceptance criteria include **explicit consent** ([research, FP-M5](../research/GUPPI_First_Principles_Investigation_Complete.md)). Observing when a TV is on touches everyone who
uses it, including guests. **Recommended:** before any live access, the owner tells the other household members what will be observed, why, for how
long it is kept, and who can read it, and records that they know; and a guest-visible notice is considered. Who counts as "stakeholder" for
FP-M5's "stakeholder acceptance" is part of the entry-gate decision (section 4).

## 4. The entry gate: two options

The research sets preconditions for live data (VISION section 14, proposal; **"Whether step 3 waits for them is Open"**): the deep-research handoff's
"Home Assistant only after synthetic contracts pass; begin read-only", and FP-M5's dependency "M0-M4 and stakeholder acceptance" with acceptance
"explicit consent, satisfactory fault tests and working source revocation". Where the repository stands against them:

| Precondition | Where it stands today |
|---|---|
| DR: synthetic contracts pass | **Largely met.** Experiment 01 (evidence contract) closed as a synthetic prototype; Everyday 0.1 passes its registered simulated cases (with the recorded AC1 exception). |
| FP-M0 contracts | Substantially exist (kernel contract, Everyday capability, policy and lifecycle types); not separately signed off as M0. |
| FP-M1 deterministic kernel | **Met** (synthetic). |
| FP-M2 investigation and uncertainty (DR-C) | **Not started.** |
| FP-M3 safe orchestration **with a security review** | Simulated authority-and-action work exists (Everyday 0.1, an owner-established departure in order, D1); **no formal security review has been done.** |
| FP-M4 unknown-source integration | **Met** in synthetic form (Experiment 01, unfamiliar source). |
| Stakeholder acceptance | **None recorded.** |
| FP-M5 criteria: explicit consent; satisfactory fault tests; working source revocation | **None yet.** (Fault tests exist only for the simulator; revocation has not been tested for a live source.) |

### Option A. Complete all research preconditions first
Do FP-M2 (investigation), a formal security review for M3, record stakeholder acceptance, and meet the M5 criteria *before* any live access.
* **For:** follows the research exactly; no deviations to defend; the strongest assurance; investigation and review work may also find weaknesses early.
* **Against:** the longest path by far; FP-M2 and the security review are large pieces of work that mostly concern *actions and investigations*, which a
  single read-only on/off signal does not use; it delays all live learning (real traffic, real standby behavior) that would improve the design.
* **Shape:** R-tasks stay as in the milestone plan, with a new block before R12: FP-M2, the M3 security review, the stakeholder-acceptance record.

### Option B. A narrower, risk-based gate with documented deviations
Allow *one* read-only source after a smaller set of **conditions that address this source's actual risks**, and **record each departure from the
research as a deviation for the owner to accept or reject.**

**Proposed conditions (all must hold, each with evidence in the repository):**
* B1. Owner decisions in section 3.1 recorded in the repository (not only in a chat message).
* B2. A written threat model for a running read-only integration (R2) reviewed by the owner.
* B3. The **threat-boundary requirement** of section 5 satisfied by an enforcement layer that does not rely solely on GUPPI code, shown by a **negative test**.
* B4. Pre-registered fault and revocation cases (R8), authored by a separate author and hashed *before* the build, all run, results reported, misses recorded.
* B5. The mapping approved through the normal path with **independently known values for the real set's states** (R7), including standby and unreachable.
* B6. An independent source review of the integration code (R11), because the Everyday 0.1 review found an authorization bypass that only source reading caught.
* B7. Household members informed, owner consent recorded (section 3.3).
* B8. A time-boxed first session run by the owner, with a **revocation drill at the end** and the credential destroyed or rotated (R12).
* B9. Retention declared before the first live byte (section 3.1, item 6).

**Deviations from the research this option would record (for the owner to accept or reject):**
| Research precondition | Deviation | Why it is proposed | Risk accepted |
|---|---|---|---|
| FP-M2 investigation (DR-C) before live data | **Deferred.** | The first source only *observes* one boolean-like signal; there is no investigation or causal claim to be unsupported. | Real data may reveal investigation needs that the design did not anticipate; mitigated by recording, not acting. |
| FP-M3 *formal security review* | **Replaced** by B2 (threat model), B3 (boundary negative test) and B6 (independent source review) for this source only. | Those target the actual attack surface of a read path. A formal M3 review concerns restricted capabilities and approvals, which this source does not use. | The lighter review may miss classes a formal M3 review would catch. |
| "Stakeholder acceptance" | **Narrowed** to the owner plus household awareness (B7). | There is one owner and a small household; formal stakeholder process adds little for one read-only signal. | Disagreement among household members surfaces only through B7. |
| FP-M5 "satisfactory fault tests" | **Kept**, strengthened by pre-registration (B4). | Not a deviation. | None beyond B4's own limits. |
| FP-M5 "working source revocation" | **Kept**, exercised live at the end (B8). | Not a deviation. | None beyond B8's own limits. |
| FP-M5 "explicit consent" | **Kept** (B7). | Not a deviation. | None. |

* **For:** a realistic route to learning from real traffic soon, with the controls aimed at the risks of this one source; each departure is visible and reversible.
* **Against:** it is a deviation from the research the owner must be willing to own; the narrower review is a judgment; if the first source goes well it can create
  pressure to widen the gate for the next, so each *further* source or any action should re-open the gate.

**Recommendation (a lean, not a decision):** Option B, **because** the first source is read-only and singular, and the controls B3, B4 and B6 address the
specific failures Everyday 0.1 actually showed (a bypass found by review, a withheld set run late). **If the owner prefers the research's order, Option A is
the more conservative choice and costs time, not safety.** Either option keeps every restriction in section 6.

## 5. Threat boundary: read-only must not depend solely on application code

### 5.1 The requirement (proposed; the owner is asked to accept or amend it)
> **Whenever a credential that GUPPI, or any process it runs with, can obtain is capable of writes, read-only behavior shall be enforced by at least one
> mechanism that is independent of GUPPI's application code, and the enforcement shall be demonstrated by a negative test against that
> independent mechanism before live use.**

"Independent" means a different process or machine under a different configuration and trust boundary, so that a bug or compromise in GUPPI's code
cannot, by itself, turn a read into a write. An application-level guard (the structural read-only tests planned in R5) is **required in addition**, as
defense in depth, and **is not sufficient alone.**

### 5.2 Why the requirement is needed here (what was found)
From the simulator research (HA source pinned at core dev@d9ee978, 2026.11.0.dev0) and general documentation; items marked **(unverified)** were not confirmed:
* A Home Assistant **long-lived access token carries the permissions of the user it was created for** ([documentation](https://developers.home-assistant.io/docs/auth_api), [guide](https://hassette.readthedocs.io/en/stable/pages/getting-started/ha_token/)). A token is **not** a scoped, read-only credential.
* In the HA source reviewed, the built-in **non-admin "user" group's policy grants control of all entities**; a non-admin token can still call services, including unlock. A *read-only* group policy exists in the code, but **whether it can be assigned to a user in the interface or API is unverified**.
* **Administrator tokens can forge state** (`POST /api/states`) and, as subscribers, see the `call_service` event **including raw service data such as lock codes**. An admin token must never be used for GUPPI.
* Regular (non-admin) users cannot create long-lived tokens in the normal interface of the version discussed ([discussion, an old release](https://github.com/home-assistant/frontend/discussions/11171)); the practical consequence for token creation **is unverified for the owner's version**.
* A non-admin token can use the WebSocket API for a restricted event list; what `subscribe_entities` returns for entities the user cannot read is **unverified**.
Together: **a token that "only reads" in intent can write in fact**, and the only safe assumption is the worst case of whatever user it belongs to.

### 5.3 Patterns that can satisfy it (the owner chooses; the dependent design R3 follows the choice)

| Pattern | How it enforces read-only | What GUPPI holds | Trade-offs |
|---|---|---|---|
| **P. Push-out ("export")** | Home Assistant is configured to *send* the TV state out to GUPPI (for example an automation publishing to a local message broker, or posting to an endpoint on the GUPPI host). The enforcement is that **GUPPI has no Home Assistant credential at all**; the only inbound path GUPPI exposes accepts data and can do nothing to Home Assistant. | Nothing for Home Assistant. A *receiving* secret (to authenticate the sender) that cannot write to Home Assistant. | **Strongest.** Needs a one-time change inside Home Assistant by the owner, and a way to authenticate the sender (this is the unauthenticated-ingestion weakness, FW-6, so an HMAC or shared secret on the receiver is required). The sender is Home Assistant's own automation, so the owner's Home Assistant is trusted to send what it sees. |
| **X. Allow-list gateway** | A small separate service sits between GUPPI and Home Assistant. It holds the Home Assistant credential, exposes to GUPPI **only** the read of one entity's state (and nothing else), and refuses everything else, including all writes. GUPPI authenticates to the gateway with a credential that cannot reach Home Assistant. | A credential for the gateway only. | Strong if the gateway is simple, separately deployed and independently reviewed; it is more to build and run, and the WebSocket case is harder to filter than REST (it needs frame inspection, so prefer polling one REST path). Its own correctness becomes the boundary. |
| **T. Restricted account only** | A dedicated non-admin Home Assistant user and token, plus GUPPI's own application guard. | A write-capable (in fact) token. | **Does not satisfy the requirement alone**, because the restriction is only as good as Home Assistant's permission policy, which the research found grants control to the ordinary user group and whose read-only group is unverified. Acceptable only **together with** P or X, or if the read-only restriction is **verified and negative-tested against the owner's own instance**. |
| **S. Independent measurement** (a smart plug's energy reading) | Takes the TV's power from a second device whose credential domain is separate from the TV's integration and has no path to control the TV. | A credential for that plug, which can switch the plug. | Gives the *independent* evidence the design values, but the plug is itself a writable device (it can power the TV off); put it under P or X too. Adds a device and its privacy footprint. |

**Recommendation (a lean, not a decision):** Pattern **P** where the owner is willing to make the one-time Home Assistant change, otherwise **X**. Not **T**
alone. In every case an application guard, a separate negative test, and the revocation drill still apply.

### 5.4 What "demonstrated" means
* A **negative test** run against the enforcement mechanism, not against GUPPI code: attempt the forbidden operations (any service call, any state
  write, a read of a different entity) through the path GUPPI would use, and show they are refused. For Pattern P the equivalent is showing that GUPPI's
  receiving endpoint cannot be made to act on Home Assistant.
* It runs in simulation first (R8) and is repeated by the owner against the real instance during R12 under the owner's supervision.
* The credential inventory is written down: what each credential could do **if misused**, not what it is meant to do.

## 6. Dependencies and the explicit conditions that block live access

**Live access stays blocked until every item is true. Until then: no credential is requested or stored, no connection is made, nothing is deployed.**

| # | Blocking condition | Resolved by |
|---|---|---|
| L1 | A Home Assistant instance exists and its inventory (section 2.2) is known *(partly met by owner report, section 11; inventory incomplete)* | the owner |
| L2 | The owner has decided: scope, ownership model, principals, sensitivity, external data, hosting, credential custody, retention (section 3) **and recorded them in the repository** | the owner (R0, R1) |
| L3 | An entry gate is chosen (section 4) and, if Option B, its deviations are accepted in writing | the owner (R1) |
| L4 | The threat model (R2) is reviewed, and the threat-boundary requirement (section 5) is accepted with a chosen pattern | the owner |
| L5 | The integration design (R3) is approved | the owner |
| L6 | The read-only structural guard (R5) and pre-registered fault and revocation cases (R8) exist and pass in simulation | R4, R5, R8 |
| L7 | The mapping procedure (R7) is defined, with independently known values to be supplied for the real set | R7, then the owner's provenance |
| L8 | Credential custody and the host plan are approved (R9) | the owner |
| L9 | The integration is implemented against **recorded fixtures only**, with CI and no network (R10) | R10 |
| L10 | An independent source review and a mutation run are reported (R11), and the owner signs off the entry gate | R11, the owner |
| L11 | Household members are informed and consent is recorded | the owner |
| L12 | The owner gives explicit approval for the first live session, which the **owner runs** (R12) | the owner |

**What stays prohibited regardless of any option:** any write to Home Assistant or any device; any door-lock capability; any action; automatic retries
of anything that could act; credentials in the repository, logs, issue text or pull requests; cloud paths; and any claim that simulation has earned real
authority (VISION section 8). A live source that is replaced inherits no approval.

## 7. How the plan maps (milestone R-tasks)
R0 this package → R1 entry-gate decision → R2 threat model → R3 integration design → R4 simulator fidelity (polling, WebSocket, standby states, recordings) → R5 read-only structural guard → R6 evidence-integrity proposal (FW-6) → R7 onboarding procedure → R8 pre-registered fault and revocation cases → R9 credential custody and host plan → R10 implementation against fixtures → R11 independent review and sign-off → R12 the owner's first live session. R2, R3 (draft) and R4 are documentation or simulation only and can begin once the owner answers section 8.

## 8. The questions, in the order they unblock work
1. **Scope:** confirm the TV power state as the first source, or name another.
2. **Inventory:** answer section 2.2 (does Home Assistant exist? what runs it? how is the TV connected? what states does it show? what else is on it, especially anything that can unlock or open?).
3. **Ownership model** (item 9) and **principals** (item 1): the recommended defaults in 3.1 stand, or not.
4. **Sensitivity** (item 2) and **external data** (item 3).
5. **Boundary pattern:** P, X, or a combination (section 5.3); accept or amend the requirement (5.1).
6. **Entry gate:** Option A or Option B (section 4); under B, accept or reject each deviation.
7. **Hosting** (item 7), **credential custody** (item 5a), **retention and law** (item 6).
8. **Household awareness and consent** (3.3).
Answers can be given in a comment on the pull request that carries this document; the dependent design work (R1 onward) begins only after the owner records them.

## 9. What is verified and what is not
* **Verified from the repository:** the open decisions and their wording (`docs/STATUS.md`, section 6); the research preconditions (`docs/research`, VISION section 14); that, before the owner's report, the repository held no real-instance record; Everyday 0.1's simulated treatment of the TV.
* **From earlier research in this project (a pinned Home Assistant source review):** the permission-policy and forgery facts in 5.2.
* **From the web, partially:** token inheritance, the Android TV Remote limits, and the standby guidance, with the links above. **Not found, so unverified:** how a TCL Google TV reports standby in Home Assistant; whether the read-only group is assignable; what `subscribe_entities` returns to a restricted user; the owner's Home Assistant version and configuration.
* **Owner-reported, not verified by the agent:** the inventory in section 11 (an HA OS instance, the TV through Google Cast, the observed state and the owner's physical check).
* **Not checked at all by the agent:** anything about the owner's actual network, instance or devices.

Sources: [Home Assistant: Android TV Remote](https://home-assistant.io/integrations/androidtv_remote) · [Home Assistant authentication API](https://developers.home-assistant.io/docs/auth_api) · [token guide](https://hassette.readthedocs.io/en/stable/pages/getting-started/ha_token/) · [frontend discussion on long-lived tokens](https://github.com/home-assistant/frontend/discussions/11171) · [standby and availability discussion](https://community.home-assistant.io/t/lg-webos-tv-bringing-back-the-classic-availability-behaviour/1019363) · [Android TV thread](https://community.home-assistant.io/t/android-tv/267530).

## 10. Addendum: Device Intelligence (proposed)
A later owner requirement adds device discovery, a versioned Device Passport and bounded documentation research. It is proposed separately in
[`DEVICE-INTELLIGENCE-PROPOSAL.md`](DEVICE-INTELLIGENCE-PROPOSAL.md) with an adversarial test plan in
[`DEVICE-INTELLIGENCE-ADVERSARIAL-TEST-PLAN.md`](DEVICE-INTELLIGENCE-ADVERSARIAL-TEST-PLAN.md). It adds owner decisions DI-1 to DI-11 and an offline-only
Experiment DI-0; it changes none of the decisions, blocking conditions or boundaries above, and live access stays blocked as in section 6.

## 11. Owner-reported inventory (2026-10-13)
Supplied by the owner in the review of the Device Intelligence proposal. **Owner-reported; the agent did not observe, acquire or verify it.** Details and
analysis are in [`DEVICE-INTELLIGENCE-PROPOSAL.md`](DEVICE-INTELLIGENCE-PROPOSAL.md), section 9.
* Home Assistant OS runs locally under VirtualBox on an Apple Silicon MacBook Pro.
* The living-room TV is configured through **Google Cast** as a Cast media-player entity (not through Android TV Remote, as section 2.3 guessed). The real entity id is owner data and never enters this repo; fixtures and examples use the placeholder `media_player.example_tv`.
* It reported `playing` (a streaming app) at about 8:09 PM on 2026-10-12; the owner physically saw the same program still playing at about 8:32 PM.
* Android TV Remote was discovered by HA but **not paired**.
* Unresolved: power-state semantics, physical verification, and future freshness.

**What this changes in this package (no decision is made):**
* **L1 is partly met, on the owner's report:** an instance exists. Still unreported: HA version, accounts and administrators, remote access, and what else is on the instance,
  especially anything that can unlock or open (section 2.2, items 2 to 4 and 7).
* **The first source would be the Cast integration,** whose `playing` state is a media-session state, not a power state. The scope in section 1 (power state)
  needs a mapping for standby and off that has not been observed; until it is, the honest outputs are `UNKNOWN`/`INVALID`, never "off".
* **Freshness:** the reported time did not move during 23 minutes of continued play, so TTL and the choice of HA timestamp must be settled before mapping (R7).
* **Hosting (item 7):** a laptop-hosted VM produces gaps when the laptop sleeps or leaves home; if GUPPI shares that MacBook, the R0 boundary's
  independence from GUPPI is weaker (a host compromise reaches both), which is a factor in choosing Pattern P or X (section 5.3) and the host.
* No credential, address, serial number, MAC or other household identifier is recorded here.

## 12. What M1 changes for R0 (proposed, 2026-11-18)

**Still a proposal. This section authorizes nothing.** Every decision above stays **Open**, every blocking condition in section 6 (L1 to L12)
still holds, and no credential, connection or device is requested. DI-1 / M1 (offline awareness, PRs #20 to #23, fixes in PR #24 (open), results in
[`DI-1-M1-RESULTS.md`](DI-1-M1-RESULTS.md)) ran on synthetic snapshots and a simulated owner only. It observed nothing in the real home.

**What M1 showed offline that bears on this package:**
* **The Cast source answers "media state", not "power".** Fed a synthetic Cast entity in `playing` with nothing mapped to power,
  M1 reports media state `known` and power `unknown`. "Probably on, but nothing has confirmed it" appears only as a labeled inference that is never
  actionable, and since PR #24 (open) only for `playing` with nothing uncertain; `paused` or `buffering` reads "may be on". "Probably" is a
  fixed wording rule, not a measured probability. This confirms section 11. With Cast alone, the honest answer to the section 1 scope ("observe the TV's power state")
  is `unknown`, so a power reading needs a second path on a different device.
* **Two readings from one device are not two witnesses.** The frozen kernel has no device concept: two sources on one device that agree
  project `known`, 2 agreeing, `actionable=True` (the PR 2 spike, and the lamp_c measured-plus-assumed pair). M1 contains this above the kernel. One
  function is the only reader of projections, and it requires at least two distinct, recognition-verified devices before anything is actionable.
  A smart plug that reports both "load on" and "watts" for the TV is **one** device (ADV-52). That matters for Pattern S (section 5.3).
  Even two devices are not two origins when both arrive through one Home Assistant export; Bedrock's review of #23 made M1 say
  "N sources on M different devices" plus that caveat, never "independent" (PR #24).
* **Freshness and clocks.** M1 handles reports that are stale, re-sent with an unchanged time (as seen in section 11's 23-minute
  observation), missing a time, or timed ahead of receipt. None of them is ever treated as current or as "off".
* **Device text is untrusted.** Names and app labels are never identity. They are shown only quoted, secret-shaped text is redacted,
  and instruction-like text is flagged and ignored.

**What M1 does not change:**
* It is not a live integration. M1's snapshot reader **refuses any snapshot not marked synthetic**, by design. A live format, its validation and
  its transport are R3/R10 work and need the owner's decisions above.
* The threat boundary (section 5), credential custody, retention, consent, hosting and the entry gate are untouched.
* DI-0's deferred limitations R4 and R7 still block real data. DI-AC5 stays formally unmet as originally written.
* Nothing about the owner's actual instance, TV standby behavior or network has been verified.

**Proposed adjustments for the owner to accept or reject (none is decided):**
1. **Narrow the first live property to the TV's Cast media state** (`playing`, `paused`, `idle`, …), with power reported as `unknown` plus a
   labeled inference, until a power path on a separate device exists. This keeps section 1's "one source, one resource" and removes the need for
   a standby mapping that has never been observed.
2. **Buy nothing for the first step.** A smart plug with energy monitoring (Pattern S) would give a second power reading from a separate device (still through the same hub). It is a
   writable device that can cut the TV's power, so it would come only under Pattern P or X, after the threat model. Cameras and audio stay
   out of scope: section 3.1 item 6 already requires a recording-law review first.
3. **Record the kernel-roots decision before any acting consumer.** Read-only R0 has no consumer (section 3.2, item 4), so this does not block
   the first source. Before live actions (D1 step 4) or DI enrollment, either the kernel learns device roots or every acting consumer goes
   through M1's choke point.
4. **Re-use M1's offline cases in R4 and R8.** These are stale, repeated, flapping, clock-skewed and injected-name snapshots, plus the withheld-set
   discipline. Bring in recordings from the real set only after the owner approves a session.
