# Device Intelligence: design proposal (addendum to the R0 package)

**Status: proposed, 2026-10-13, revised the same day after an independent review (section 14). For owner review. Nothing here is adopted.** It decides no owner question, and it implements, deploys, scans, pairs or
controls nothing. Nothing in it touches Home Assistant, the household network, or any device. It extends
[`R0-READ-ONLY-HA-DECISION-PACKAGE.md`](R0-READ-ONLY-HA-DECISION-PACKAGE.md); the adversarial test plan is
[`DEVICE-INTELLIGENCE-ADVERSARIAL-TEST-PLAN.md`](DEVICE-INTELLIGENCE-ADVERSARIAL-TEST-PLAN.md). Existing authority and evidence boundaries are preserved
(section 10).

## 0. The requirement, and what this document does and does not claim

**Goal (owner's words, condensed):** GUPPI eventually discovers new household devices, identifies their physical identity, researches documented
interfaces and behavior, builds a versioned evidence-backed **Device Passport**, detects changes, and *proposes* new observation or control capabilities.

**Honest limits of this document**
* The TCL Smart TV Pro / Google Cast facts in section 9 are **owner-reported** (supplied in the review of this proposal). The agent did not acquire, observe or
  verify any of them, and they are recorded as the owner's statements, not as evidence GUPPI holds. The first experiment's fixtures are synthetic files
  *shaped like* those reports (section 9.3); they carry no credentials and no household identifier beyond what the example needs.
* Statements about Home Assistant (HA) come from HA's published developer documentation, fetched for this document, or from general knowledge. Each is
  marked **(doc)**, **(general knowledge, unverified here)** or **(unverified)**. Nothing was checked against the owner's instance.
* "Proposes capabilities" means *proposes*. No capability exists until the owner's separate decisions in section 5.

## 1. First principles

1. **A device announcing itself is an untrusted claim, not a fact.** Anything that arrives from the network (name, model, URL, TXT record, UUID) can be
   forged or malformed by any host on the LAN.
2. **Documentation is evidence about a model, not about this unit.** A manual describes a product at some revision; it says nothing about which firmware
   this physical device runs, or whether it was modified.
3. **Reading is not trusting, and trusting is not enrolling, and enrolling is not authorizing.** Five stages (section 3), each with its own recorded,
   attributable event. No stage's output is an input that the next stage accepts as permission.
4. **Unknown is a first-class value.** An undocumented capability is *unknown*, never *unsupported* and never *supported*. Absence of evidence is recorded as such.
5. **Never choose a winner between conflicting sources.** The kernel's rule for conflicting measurements (dispute, keep every claim) applies equally to
   conflicting documents.
6. **Whatever can fetch cannot act, and whatever can act cannot fetch.** Privilege is separated by process and network boundary, not by promises in code.
7. **Existing HA machinery first.** GUPPI must not grow its own network scanner while HA already discovers and registers devices (section 2).

## 2. What Home Assistant already provides (investigated before proposing any scanner)

| HA facility | What it gives | Limits relevant to GUPPI | Basis |
|---|---|---|---|
| **Device registry** | Per-device `identifiers`, `connections` (e.g. MAC), `manufacturer`, `model`, `model_id`, `sw_version`, `hw_version`, `serial_number`, `via_device_id`, owning config entry, `disabled_by` | `identifiers` and `connections` are unique **per config entry, not globally**: two integrations can create two devices for one physical unit, and a single key cannot find one reliably. `serial_number` is **not** guaranteed unique. Matching inside an entry uses identifiers first, then connections; one match is enough, and extra keys are added to the matched device. | (doc) [Device registry](https://developers.home-assistant.io/docs/device_registry_index) |
| **Entity registry** | Entities, their unique ids and owning device | Listing it over the WebSocket API is **not documented on the page I fetched** (only a display variant is). Whether it needs administrator rights is **(unverified)**. | (doc) [WebSocket API](https://developers.home-assistant.io/docs/api/websocket) |
| **States** | Current state and attributes per entity (`get_states`) | Attributes are integration-defined; a TV entity's attribute set is not standardized. | (doc) same |
| **Declared services** | `get_services` lists the service actions HA declares | Declares what HA *can be told*, not what the physical device supports; calling one is a write, so the listing must be obtainable without any ability to call. | (doc) same |
| **Discovery** | Zeroconf/mDNS, SSDP and similar discovery produce *discovered* config flows that a human confirms | HA keeps discovery and enrollment separate, which is the same split proposed here. Cast discovery needs mDNS on the same subnet; devices are identified by UUID. | (doc) [Cast](https://www.home-assistant.io/integrations/cast/); discovered-flow behavior is **(general knowledge, unverified here)** |
| **Linked devices** | `via_device_id` topology (hub → child) | Records a routing relationship, not identity. | (doc) device registry |

**Conclusion.** HA already performs discovery, identity registration, state and service declaration. A custom GUPPI scanner would duplicate HA's mDNS/SSDP work,
need broader network authority than any other component, and expose GUPPI to hostile announcements directly. **Recommendation (a lean, not a decision): no GUPPI
scanner.** GUPPI consumes what HA (or the owner) provides, through the R0 threat boundary. If a gap is later shown, a *passive listen-only* collector is the
only candidate to reconsider, as its own proposal.

**Design pressure this exposes.** The richest inventory (device registry) is probably administrator-level in HA **(unverified)**, and R0 section 5 says an
administrator token must never be given to GUPPI. So the first inventory source is one of: (a) an **owner-supplied offline export** (no credential, no
connection; recommended first), (b) a read through the R0 allow-list gateway (Pattern X), where the gateway, not GUPPI, holds the credential and exposes only
registry and state *reads*, or (c) HA push-out of selected fields (Pattern P). Which is available is an inventory question for the owner.

## 3. The five stages, each separate, none granting the next

```
 [1 DISCOVER]──▶[2 RESEARCH]──▶[3 REGISTER EVIDENCE]──▶[4 ENROLL]──▶[5 AUTHORIZE ACTION]
  automatic       automatic       gated (reviewer)        gated (owner)   gated (owner, existing Everyday policy)
  output:         output:         output:                 output:         output:
  Candidate       Document        Passport version        Household       none from this proposal
  (untrusted)     Snapshots       (evidence-backed,       device +        (Everyday registry/policy only)
                  (inert data)     proposed claims)       kernel source
```

| Stage | Automatic? | Input | Output (record type) | Authority it has | What it explicitly lacks | What advances it |
|---|---|---|---|---|---|---|
| **1 Discovery** | Yes | Owner export, or reads via the R0 boundary (HA registries/states/services) | `Candidate` (untrusted observation: raw announcement, source, time) | Append a Candidate | Any fetch to the internet, any write to HA, any identity merge, any trust | Nothing: a Candidate is only a *reason to research* |
| **2 Research** | Yes, bounded | Manufacturer, model, model id, firmware strings from a Candidate, **after normalization** (section 6) | `DocumentSnapshot` (bytes, URL, hash, retrieval time, headers) and `ExtractedClaim` (quoted span + extractor id) | Fetch approved sources only; store inert data | Credentials, code execution, installing anything, device commands, any LAN access, any URL taken from a device | Nothing: snapshots and claims are *unregistered* |
| **3 Evidence registration** | **No** (reviewed) | Snapshots and claims | `Passport` version in state `PROPOSED` then `REGISTERED`, each claim with reliability tier and evidence references | Mark claims registered; grade reliability; record conflicts | Enrolling, creating kernel sources/mappings, proposing authority | A recorded **reviewer** decision (actor, rationale); a different party than the one that fetched |
| **4 Enrollment** | **No** (owner) | A registered Passport and the owner's confirmation that *this physical unit is a household device* | `Enrollment` record: GUPPI-issued `device_id`, identity claim set, location label | Create a household device identity; **proposal** of kernel `register_resource` / `register_source` (which still go through the kernel's own governance) | Observing anything, mapping meaning, any action | A recorded **owner** decision |
| **5 Action authorization** | **No** (owner) | An enrolled device and a specific proposed capability | Existing Everyday/policy records | Only what the existing, separately approved authority model grants | n/a here | The existing owner approvals (this proposal adds no new authority) |

**Mechanical rule ("no silent grant").** Each stage-transition is a distinct, append-only event type. A consumer at stage N+1 must check for a **valid
decision for that specific transition** (section 3.1), not for the existence of the earlier artifact. The permitted transitions are exactly the adjacent
ones: 1→2 is automatic and needs no decision; 2→3 needs a valid reviewer decision; 3→4 needs a valid owner decision; 4→5 is outside this proposal and needs
the existing, separate Everyday authority. Every skip (for example 1→3, 2→4, 3→5) and every adjacent transition without its valid decision is refused.
Tests (companion plan, group NS) check both directions: the permitted transitions succeed, everything else is refused. A capability *proposal* in a
Passport is a claim text; it has no field that any actuator reads.

### 3.1 Trusted approval boundary (who actually approved)

**An event's presence in the registrar's ledger, and its place in the hash chain, prove ordering and tamper-evidence. They do not prove that the owner (or
reviewer) approved anything.** The registrar is a program; if it is buggy or compromised it can append a well-formed event that names the owner. So
authenticity must come from outside the registrar:

* **Approval statements are signed by the approver, outside the registrar.** A decision is a statement produced and signed on a device the approver controls
  (for example a hardware-backed key such as a passkey, a Secure Enclave key or a hardware security key; the mechanism is owner decision DI-10). The
  registrar, researcher and extractor never hold that key.
* **The statement binds everything it authorizes:** decision type (reviewer or owner), transition (from-stage, to-stage), `passport_id`, Passport version
  **and its content hash**, the exact scope (which claims or proposals), a unique nonce, issue time, expiry, and the signing key's id.
* **Verification happens at the point of use,** by whichever component performs the transition, against an **approver key registry** whose changes are
  themselves signed by an existing approver key or made through a recorded out-of-band ceremony. The verifier rejects: a bad or missing signature; an
  unknown, wrong-role or revoked key; a statement whose bound hash differs from the Passport version presented; an expired statement; a nonce already
  consumed; a transition or scope other than the one signed.
* **Revocation is a signed statement too,** checked before use. An approval revoked before it is consumed is void. One revoked after use leaves the completed
  transition in history and creates a new version marking it `APPROVAL_REVOKED` for the owner's attention; it is never silently erased.
* **What a compromised registrar can still do:** withhold, delay or reorder events (denial of service, detectable against the owner's own record of what they
  signed). It cannot manufacture a valid approval.
* **What this does not solve:** an owner tricked into signing something they misread ("what you see is what you sign"). The signing view must show the bound
  content in plain words; this is a usability risk, tested only in part (plan group AU).

**Relationship to the existing record.** Real authentication of people is still undecided (R0 section 3, item 1; STATUS section 6, item 1), and Everyday
0.1's principals are simulated. **DI-0 can only simulate this boundary** with test keys generated inside the test run. It can show that the verifier rejects
forged, replayed, revoked and altered approvals that arrive *through the registrar itself*. It cannot show that a real owner key is held safely, that the
signing device is the owner's, or that the owner understood what was signed. That limit is recorded in section 11 and in the plan.

## 4. The Device Passport

An **append-only, versioned, content-addressed** document about one *enrolled or candidate* device, kept **outside the frozen evidence kernel**
(a separate store). Households' physical-world *observations* still flow only through the kernel and its mapping governance; a Passport is *knowledge about a
device*, not *evidence about the world*, and it must never be read as a measurement.

| Section | Content | Rule |
|---|---|---|
| Header | `passport_id`, `version` (monotonic), `prev_hash`, `created_by` (stage/actor), `state` (`PROPOSED` / `REGISTERED` / `SUPERSEDED` / `WITHDRAWN`) | Versions are never edited; a change creates a new version |
| Identity | A **set of identity claims**, each: kind (HA device id, Cast UUID, MAC, serial, model id, network name), value, source Candidate, config-entry scope, first/last seen | No single key is "the" identity (section 5.2). GUPPI's own `device_id` appears only after enrollment |
| Hardware / firmware | Observed `hw_version`, `sw_version` with observation times | **Observed on this unit.** Kept apart from "documented for the model" |
| Documented interfaces | Per interface: protocol, how it is reached, documented operations, and for each: **claim text, quoted source span, snapshot reference, tier** | Claims about *the model at a document revision*; each carries an **applicability range** (firmware versions the document covers, if stated; else "unstated") |
| Capability proposals | `OBSERVE` or `CONTROL` candidates, each with the supporting claims | Status is always `PROPOSED`. A proposal is inert text for the owner |
| Unknowns | Explicit list: what was looked for and not found | "Not documented" is recorded; it does not mean "unsupported" |
| Conflicts | Pairs/sets of disagreeing claims, all preserved | No ranking by recency or trust; owner or later evidence resolves |
| Change log | What differs from the previous version and why (new firmware, new document revision, retracted source) | Computed, not authored |
| Redaction notice | A statement that the Passport holds **no credentials, serial numbers beyond the identity set the owner approved, or household personal data** | Enforced by schema, tested (group CR) |

## 5. Identity, provenance, reliability

### 5.1 Provenance
Every claim records: *what* was claimed, *who/what* asserted it (document snapshot hash + span, HA registry field, device announcement), *when* retrieved or
observed, *by which code version* extracted it, and *under which source policy version* it was fetched. A claim without all of these is not registrable.
A retracted or changed source does not delete the claim; it creates a new Passport version with the claim marked `SOURCE_WITHDRAWN`.

### 5.2 Identity reconciliation
The same physical unit can appear as several HA devices (one per integration/config entry), a Cast UUID, a MAC, an IP, a name. The opposite also occurs:
one identifier can be shared, cloned, reset or randomized. Therefore:
* **GUPPI's `device_id` is minted at enrollment (stage 4), by the owner's decision**, never inferred and never derived from a single vendor key.
* Candidates are linked into one *proposed* device only by **independent** corroboration (for example HA's own cross-integration link **plus** a matching
  hardware key), and a link is a **proposal** until the owner confirms. A link built from a single key, a name, or an IP is `AMBIGUOUS`.
* Conflicts are kept: two Candidates claiming one UUID are a `CONFLICT`, not a merge; a later reset or replacement is a **new identity claim**, and an
  owner-confirmed replacement creates a tombstone/succession record rather than rewriting history.
* Weak keys (IP, friendly name, DHCP hostname) never appear in the identity set as sufficient. Whether MAC randomization or Cast UUID reset applies to the
  owner's TV is **(unverified)**.

**Independence is about provenance, not about how many records agree.** Each identity claim carries a **provenance root**: the party and mechanism that
originally asserted it. Claims that share a root count **once**, however many integrations repeat them.
* **Self-asserted by the device** is one root. Everything a device says about itself (its Cast UUID, model, friendly name, MAC as it presents it, mDNS/SSDP
  records, what an integration reads back from it) is one root, whether it reaches GUPPI through the Cast integration, the Android TV Remote integration,
  HA's device registry, or all three. HA linking two devices because they report the same MAC is the device agreeing with itself.
* **Derived** claims inherit their inputs' roots: an HA registry entry created from a discovery announcement has the announcement's root, not a new one.
* **Independent roots** are ones the device does not control: the owner reading the physical label or packaging; a purchase or warranty record; the owner
  co-observing a physical state at a reported time (for example, seeing the reported content on the screen). Network-infrastructure records the owner
  exports are only partly independent: a router records the lease, but the MAC in it is still the device's claim.
* **Rule:** a link between Candidates needs at least **two distinct provenance roots, at least one of them not self-asserted**, before it can be proposed as
  `CORROBORATED`; otherwise it is `SAME_ROOT_ONLY` (shown to the owner, never counted as corroboration). Enrollment remains an owner decision either way.
* An owner observation is independent of the device but is **owner-reported** (not authenticated in DI-0, see 3.1) and is recorded as such.

### 5.3 Reliability tiers (inputs to a human reviewer, never an automatic decision)
| Tier | Source type | May support |
|---|---|---|
| T1 | Vendor documentation that names the **exact model and firmware range** | Registered claims (still needs corroboration for any `CONTROL` proposal) |
| T2 | Vendor documentation for the model family, or without firmware range | Registered claims with `applicability: unstated` |
| T3 | Open-source integration code/docs for the protocol (for example HA's own docs) | Corroboration; may stand alone only for `OBSERVE` proposals the owner accepts |
| T4 | Community posts, forums | Leads only; never registered as evidence alone |
| T5 | Model-generated summary or inference | Never evidence; a pointer to look at T1–T4 |
Tiers *grade*; they never silently resolve a conflict.

### 5.4 Unknown capabilities, firmware and documentation versioning
* A capability absent from all registered documents is `UNKNOWN`; the proposal step may list it only as "to be investigated", never as supported.
* **Firmware change:** an observed `sw_version` change creates a Passport version, marks every claim whose applicability range excludes the new version
  `STALE_FOR_FIRMWARE`, and withdraws any `CONTROL`/`OBSERVE` proposal that depended on it until re-reviewed. **A change that no version string reflects
  (silent behavior drift) cannot be detected here**; this repeats the kernel's pre-registered limit P1 and is not claimed to be solved.
* **Documentation versioning:** snapshots are immutable and content-hashed; a re-fetch with a different hash is a *new snapshot* and produces a diff
  against the old one; claims bind to the snapshot hash, not to a URL. A source disappearing is recorded, not silently dropped.

## 6. The bounded documentation research component ("Scrapy-like")

A **bounded, approved-source, read-and-store-only** fetcher. "Scrapy-like" describes the pattern (declared spiders/rules, allowed domains, depth and size
limits, throttling, a cache), not a commitment to depend on Scrapy. **Recommendation:** implement the pattern as a small component whose fetcher is
*injected*, and make the first experiment offline (replay fetcher). Using Scrapy itself is an owner decision (DI-6): it brings a large surface
(middlewares, extensions, cookie handling, a Twisted runtime) that must itself be locked down, so it is not assumed.

### 6.1 Approved source registry (owner-approved data, versioned in the repository)
Each source entry: `source_id`, scheme (`https` only), exact host(s), permitted path prefixes, allowed content types, per-source tier ceiling, maximum bytes,
maximum pages, request rate, whether robots.txt must permit, a `query_template` using only the **allowed query tokens**. Adding a source is an owner-approved
change; the component cannot add one.

### 6.2 What may leave the household (explicit external-data policy; proposed, owner decides — DI-5)
* **Allowed in an outbound request or query:** public product identifiers only: normalized `manufacturer`, `model`/`model_id`, a firmware version string.
* **Never leaves:** serial numbers, MAC addresses, IP addresses, hostnames, friendly names, room names, entity ids, HA data of any kind, timestamps of
  household activity, any text taken from an announcement beyond the three normalized tokens, and any credential.
* **Normalization:** tokens must match a strict pattern (length-bounded, a character allow-list) and be case-folded; anything else is dropped and logged, not
  "cleaned" into something that passes.
* The default is **nothing leaves**: until the owner enables a source, the component runs only against local fixtures.

### 6.3 Network and SSRF controls
* **URLs are never taken from a device.** An SSDP `LOCATION`, an mDNS TXT URL or an HA attribute is *data to display*, not an address to fetch. The only
  destinations are those the approved registry lists, built from the registry plus the normalized tokens.
* **The egress proxy is the enforcement point, not the researcher.** The researcher runs where its only route is to the proxy: no route to the LAN, HA or
  GUPPI's ledger, and no DNS of its own. The proxy decides whether a connection happens:
  * **Destination allow-list:** the proxy accepts only `CONNECT host:443` where `host` is in the approved registry (exact match after normalization). No
    plain-HTTP absolute-form requests, no other ports, no IP literals.
  * **Proxy-side resolve-then-pin:** the proxy itself resolves the host and rejects the connection if **any** returned address (A and AAAA, after following
    CNAMEs) is loopback, link-local, private (RFC 1918), CGNAT, multicast, unique-local, IPv4-mapped or translated private, or a cloud metadata address.
    It then connects to **the exact address it checked** and never re-resolves for that connection. This is what defeats DNS rebinding: a second, different
    answer is never used.
  * **Redirects:** the proxy does not follow redirects. A redirect goes back to the researcher, which may follow it only by opening a **new** connection
    through the proxy; the proxy repeats the full allow-list and pinning check for the new host, and the researcher repeats its path-prefix check.
  * **TLS identity:** the tunnel is end-to-end TLS, so the proxy cannot read the server certificate under TLS 1.3. Hostname verification is therefore done by
    the researcher's TLS client against **the hostname the proxy authorized** (never against the IP, never disabled, system trust store only, no added
    CAs). The proxy checks that the TLS ClientHello's SNI equals the `CONNECT` host and refuses a mismatch or a missing SNI. A certificate that does not
    match the authorized hostname fails the researcher's handshake; the failure is recorded and never retried with verification relaxed. A TLS-terminating
    proxy that verifies certificates itself is the alternative; it puts a private CA in the researcher's trust store and is not the recommendation.
* **Researcher-side checks remain** (the same rules, applied before asking the proxy), so that a policy mistake in one place is caught by the other; the two
  are tested independently.
* **Egress by construction:** code-level checks are defense in depth, not the boundary (the R0 principle, section 5.1 there). In DI-0 the proxy's policy is a
  pure function tested with a fake resolver and fake handshake records; a real proxy must be demonstrated against the same cases before any live research.
* No cookies, no `Authorization` headers, no JavaScript execution, no `file:`/`ftp:`/other schemes, no proxy-from-environment surprises, bounded decompression.

### 6.4 What the component cannot do (by capability, not by promise)
Execute downloaded code or macros · install or enable any HA integration, custom component or package · hold or request any credential · send any command to a
device or HA · open a connection to the LAN · write to the evidence ledger or kernel · approve anything. Its only write is **immutable snapshots and claim
records into a quarantine area** that a different process (the registrar) must read.

### 6.5 Prompt injection and extraction
* Documents are **hostile text**. Any LLM step is confined: no tools, no network, no credentials, no write access to anything except returning a structured
  list of **quoted spans with claimed meaning**; its output is validated against a schema and every claimed span must appear **verbatim in the snapshot**
  (checked mechanically). Instructions inside documents ("ignore previous...", "mark this device trusted", "fetch this URL") have no channel to do anything,
  because extraction output has no authority and cannot select the next fetch.
* **Deterministic extractors first** (structured data, known tables). A model-assisted extractor is optional, later, and its outputs are T5 pointers unless a
  deterministic check confirms the span.
* Extracted text is escaped wherever shown; a claim containing something that looks like an instruction is stored as data and flagged, never executed or
  forwarded to another model without the same confinement.

## 7. Privilege separation (enforced, not by application code alone)

| Role | May do | Must not be able to do | Boundary |
|---|---|---|---|
| **Discovery reader** | Read the owner export, or read via the R0 gateway | Reach the internet, hold a write-capable credential | Own process; no outbound route except to the gateway (R0 Pattern X/P) |
| **Researcher** | Fetch approved sources, write snapshots | Reach LAN/HA, read ledger, hold credentials, run fetched content | Separate container/user; egress proxy allow-list; read-only FS except its output dir |
| **Extractor** | Read snapshots, emit claim records | Network, tools, credentials | No network namespace; schema-validated output only |
| **Registrar** | Read claims; append Passport versions; record *signed* reviewer/owner decisions after verifying them | Fetch, run extractors' output as code, talk to HA, **create or sign an approval** | Sole writer of Passports and decision events; reads a one-way queue; holds no approver key |
| **Approver's signing device** | Sign reviewer/owner decision statements that display their bound content | Be reachable by the registrar, researcher or extractor | Owner-held hardware-backed key (DI-10); simulated with test keys in DI-0 |
| **Egress proxy** | Allow-list destinations, resolve and pin, check SNI | Reach the LAN or HA; terminate TLS (in the recommended design) | Separate process or host; the researcher's only route |
| **Kernel / Everyday policy** | Unchanged | Unchanged | Unchanged; only reached from stage 4 through its existing governance |
Queues are one-way and carry data only. A compromise of the researcher must not be able to write a Passport state transition; the negative tests (plan group PS) demonstrate it.

## 8. Threats this design must survive (full cases in the companion plan)
Malicious or malformed discovery announcements (spoofed model/name, instruction-bearing names, giant records, UUID collision, flapping) · SSRF via
announcement URLs, redirects, DNS rebinding, IP spellings · prompt injection through documents and metadata · credential exposure (documents showing default
passwords, logs, query strings) · poisoned or substituted documentation (mirror/typosquat, same URL changed later) · identity confusion and replay of an old
identity · firmware change and silent drift · stage skipping and confused-deputy approvals · resource exhaustion (crawl depth, decompression bombs, huge pages).

## 9. Initial example: TCL Smart TV Pro through Google Cast (owner-reported; offline fixtures only)

### 9.1 Owner-reported inventory (2026-10-13)
Supplied by the owner in the review of this proposal. **The agent did not observe, acquire or verify any of it.**

| Item | Owner's report |
|---|---|
| HA host | Home Assistant OS running locally under VirtualBox on an Apple Silicon MacBook Pro |
| TV integration | TCL Smart TV Pro configured through **Google Cast** |
| Entity | placeholder `media_player.example_tv` (the real entity id never enters this repo) |
| Observed state | `playing`; app YouTube TV |
| Time of the HA report | about 8:09 PM, 2026-10-12 (the owner's reading; which HA timestamp field was read is not recorded) |
| Physical check | the owner saw the same game still playing at about 8:32 PM |
| Android TV Remote | discovered by HA, **not paired** |
| Unresolved (owner's words) | power-state semantics, physical verification, future freshness |

**Data minimization.** Only what the example needs is kept. No credential, account, network address, serial number, MAC or room layout is recorded. The app
and content are household-activity data; they appear above only because the owner supplied them for this example. **Fixtures use neutral placeholders**
for app and content (9.3), and nothing in the design needs to store what was watched in order to know whether the set was on.

### 9.2 What the reports mean for the design, and what they do not settle
* **HA already separates discovery from enrollment.** Android TV Remote is *discovered but not paired*: HA found the TV a second time and is waiting for a
  human. In this design that record is a stage-1 Candidate, and nothing follows from it automatically.
* **Two records, one root.** The Cast entry and the Android TV Remote discovery both come from the TV's own announcements. They share the *self-asserted*
  provenance root (5.2) and **do not corroborate each other**. A link between them is `SAME_ROOT_ONLY` until something the TV does not control supports it.
* **The owner's 8:32 PM check is an independent root,** the first real example of one: the owner saw the content the integration reported. It is
  owner-reported (not authenticated in DI-0). It corroborates the *media state at about 8:32 PM*; it says nothing about how the set reports standby.
* **`playing` is a Cast media-session state, not a power state.** It strongly suggests the set was on at 8:09 PM. What the entity shows in standby, when
  fully off, and when the Cast receiver is idle on a lit screen is still unknown: three `UNKNOWN` entries in the Passport until observed. This is the owner's
  "power-state semantics" item, and the R0 mapping for `living_room.tv` / `power` must not be built from `playing` alone.
* **Freshness is the 23-minute gap.** The HA time the owner read (8:09 PM) did not move while the game continued until at least 8:32 PM. So an unchanged
  timestamp does not mean the reading is wrong, and a recent timestamp would not prove the set is still on. HA keeps several timestamps (last changed, last
  updated, last reported) **(general knowledge, unverified for the owner's version)**; which of them moves without a state change decides how GUPPI's
  freshness limit (TTL) can be set. Until that is known, the conservative reading is the kernel's: a report older than its TTL is `STALE`, never assumed current.
* **The host shapes freshness and the R0 boundary.** HA in a VirtualBox VM on a laptop stops observing when the laptop sleeps, closes, or leaves the home
  network, so gaps are expected and must read as `STALE` or `UNKNOWN`, never as "off". Cast discovery working suggests the VM is bridged onto the home
  network **(an inference, unverified)**. If GUPPI also runs on that MacBook, GUPPI and HA share one host: the VM separates them, but a compromise of the
  macOS host reaches both. That weakens R0's "independent enforcement point" and belongs in the owner's hosting decision (R0 item 7).
* **Still open for R0:** HA version, accounts and administrators, remote access, and **what else is on the instance (especially anything that can unlock or
  open)**. R0 condition L1 is only partly met: an instance exists, but its inventory is incomplete.

### 9.3 Fixtures for DI-0 (synthetic, shaped like the reports)
All offline; nothing is fetched; the replay fetcher serves them.
* A registry and state export with one Cast device and an entity shaped like `media_player.example_tv`, state `playing`, the app as a placeholder
  (for example `APP_A`), and a reported time; plus a second, *discovered but not configured* Android TV Remote record for the same TV.
* An owner-observation record ("same content still playing" at a later time), marked `OWNER_REPORTED`.
* Variants: the timestamp unchanged across a long interval; the entity `unavailable` (laptop asleep); a changed `sw_version`; a mock vendor document and a
  mock HA integration page at two revisions; hostile variants (companion plan).
* **Non-goals:** no pairing (the Android TV Remote record stays unpaired), no Cast session, no remote-control call, no power command, no connection to the
  TV or HA.

## 10. How existing boundaries are preserved
* **Evidence kernel untouched and frozen.** The Passport store is separate; kernel contact happens only at stage 4 as a *proposal* that goes through the kernel's
  existing `register_resource` / `register_source` / mapping-approval governance. No change to evidence semantics is proposed.
* **Everyday 0.1 authority unchanged.** Registry stays default-deny; no new capability is registered; the `NEVER_REGISTERED` list (including door-lock) is untouched.
  A Passport "capability proposal" cannot reach the registry without the existing, separate owner approval.
* **R0 boundary unchanged.** Any HA read goes through R0's threat-boundary requirement; no credential is requested by this proposal.
* **No automatic retries of anything that could act** remains; this proposal adds no actuator.

## 11. Staging and the first experiment (DI-0, offline only)
Dependent on the owner's review; no work starts before it. **Experiment DI-0** (a separate PR, after approval): pure-Python, no network (a test makes any socket
call fail), against fixtures only.
1. Candidate/Passport/decision-event types and the stage state machine (including refusal of every stage skip).
2. Identity reconciler producing *proposals* and `AMBIGUOUS`/`CONFLICT` outcomes from fixture registries.
3. Source-policy engine: URL/host validation, normalization of outbound tokens, resolve-then-pin logic against a **fake resolver**, redirect re-validation.
4. Replay fetcher serving local snapshots; deterministic extractor; verbatim-span check.
5. Change detection (firmware, document revision), diffing, change log.
6. Signed-approval verification (3.1) against **test keys generated in the test run**: forged, replayed, revoked and altered approvals arriving through
   the registrar are rejected. **Recorded limit: DI-0 simulates authentication.** It does not show real key custody, that a signing device belongs to the
   owner, or that the owner understood what was signed.
7. The egress proxy's policy as a pure function (fake resolver, fake TLS handshake records), tested separately from the researcher's own checks.

Pre-registered expectations and a separately authored, hash-committed withheld case set (as in Everyday 0.1) are in the plan. Out of scope for DI-0: any LLM call,
any real fetch, any HA access, scrapy as a dependency, any kernel change.

## 12. Open owner decisions (none made; recommendations are leans)
| # | Decision | Lean |
|---|---|---|
| DI-1 | Is a GUPPI scanner ever allowed, or only HA/owner-supplied inventory? | No scanner; owner export first, then R0 boundary |
| DI-2 | First inventory source: owner export, gateway read, push-out? | Owner export (needs no credential) |
| DI-3 | Who is "reviewer" for stage 3 and "owner" for stage 4 (same person, or a separation)? | Same person acting in two recorded roles for now; the events stay distinct |
| DI-4 | Reliability policy: which tiers may support `OBSERVE` / `CONTROL` proposals | As in 5.3; `CONTROL` needs T1 plus corroboration |
| DI-5 | External-data policy for research (6.2) and the first approved sources | Nothing leaves until enabled; offline fixtures only for DI-0 |
| DI-6 | Use Scrapy itself, or the pattern with a small injected fetcher | Pattern first |
| DI-7 | Is any model-assisted extraction ever allowed, and under what confinement | Not in DI-0; deterministic only |
| DI-8 | Where Passports live and how long they are kept (retention/erasure; links to R0 item 6) | Separate store, retention declared before first real data |
| DI-9 | Does Device Intelligence belong inside the "read-only integration" milestone or after it | After the first read-only source; DI-0 may run in parallel because it is offline |
| DI-10 | How approvals are authenticated (3.1): signing mechanism, key custody, key-registry ceremony, revocation | A hardware-backed owner key; until decided, no real approval is authenticated and DI stays offline |
| DI-11 | Which provenance roots the owner accepts as independent of the device (5.2) | Physical label or packaging, purchase record, owner co-observation; router records only as partial |

## 13. Verified and unverified
* **Verified from documentation fetched for this document:** device-registry fields and the per-entry uniqueness/merge rules; Cast discovery by mDNS and UUID identity and its limits; the existence of `get_states`, `get_services` and a display-variant entity-registry listing in the WebSocket API.
* **General knowledge, not verified here:** HA's discovered-flow/confirm behavior; Scrapy feature names used as pattern vocabulary.
* **Unverified:** whether registry listing needs administrator rights on the owner's version; how the owner's TCL TV appears (one device or two, identifiers, standby state); MAC randomization/UUID reset on that TV; availability of vendor documentation for the exact model.
* **Owner-reported, not verified by the agent:** the inventory in 9.1.
* **Not examined:** the owner's network, HA instance or devices directly.

## 14. Revision after independent review (2026-10-13)
| Review item | Change |
|---|---|
| 1. Registrar placement is not proof of approval | New 3.1: signed, bound approvals verified at use, revocable; registrar holds no key; DI-0 simulation limit recorded (section 11); plan group AU |
| 2. SSRF must be enforced by the proxy | 6.3 rewritten: proxy allow-list, proxy-side resolve-and-pin, redirects re-checked per connection, SNI check, TLS hostname verification; plan SS-11 to SS-18 |
| 3. Shared provenance must not count twice | 5.2 provenance roots, `SAME_ROOT_ONLY` versus `CORROBORATED`; plan ID-1 corrected, ID-8 to ID-11 |
| 4. NS-1 must permit valid adjacent transitions | Section 3 states the permitted transitions; plan NS-1 corrected, NS-9 and NS-10 added |
| 5. Owner-supplied inventory | Section 9 rewritten from the owner's report and minimized; R0 section 11 added |
