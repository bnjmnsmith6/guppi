# Device Intelligence: design proposal (addendum to the R0 package)

**Status: proposed, 2026-10-13, for owner review. Nothing here is adopted.** It decides no owner question, and it implements, deploys, scans, pairs or
controls nothing. Nothing in it touches Home Assistant, the household network, or any device. It extends
[`R0-READ-ONLY-HA-DECISION-PACKAGE.md`](R0-READ-ONLY-HA-DECISION-PACKAGE.md); the adversarial test plan is
[`DEVICE-INTELLIGENCE-ADVERSARIAL-TEST-PLAN.md`](DEVICE-INTELLIGENCE-ADVERSARIAL-TEST-PLAN.md). Existing authority and evidence boundaries are preserved
(section 10).

## 0. The requirement, and what this document does and does not claim

**Goal (owner's words, condensed):** GUPPI eventually discovers new household devices, identifies their physical identity, researches documented
interfaces and behavior, builds a versioned evidence-backed **Device Passport**, detects changes, and *proposes* new observation or control capabilities.

**Honest limits of this document**
* I have **not seen** the TCL Smart TV Pro / Google Cast observations the request refers to. Section 9 builds the example from the *label* and from public
  documentation only; the first experiment's fixtures must be authored from the owner's real observations (supplied offline) or be clearly synthetic.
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

**Mechanical rule ("no silent grant").** Each stage-transition is a distinct, append-only event type with a required actor and rationale. A consumer at
stage N+1 must check for the **presence of that specific event**, not for the existence of the earlier artifact. Tests (companion plan, group NS) generate
every stage-skipping path and require refusal. A capability *proposal* in a Passport is a claim text; it has no field that any actuator reads.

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
* **Resolve-then-pin:** resolve the host, reject if any answer is loopback, link-local, private (RFC 1918), CGNAT, multicast, unique-local or a cloud
  metadata address (IPv4 and IPv6, including mapped forms and numeric/decimal/octal host spellings), connect to the pinned address, and **re-validate on
  every redirect** (redirects off the registry are refused). This defeats DNS rebinding and redirect SSRF.
* **Egress by construction:** the component runs in a process/container whose network can reach only an egress proxy that itself allow-lists the approved
  hosts. It has **no route to the LAN, HA, or GUPPI's ledger**. Code-level checks are defense in depth, not the boundary (the R0 principle, section 5.1 there).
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
| **Registrar** | Read claims; append Passport versions; record reviewer/owner decisions | Fetch, run extractors' output as code, talk to HA | Sole writer of Passports and decision events; reads a one-way queue |
| **Kernel / Everyday policy** | Unchanged | Unchanged | Unchanged; only reached from stage 4 through its existing governance |
Queues are one-way and carry data only. A compromise of the researcher must not be able to write a Passport state transition; the negative tests (plan group PS) demonstrate it.

## 8. Threats this design must survive (full cases in the companion plan)
Malicious or malformed discovery announcements (spoofed model/name, instruction-bearing names, giant records, UUID collision, flapping) · SSRF via
announcement URLs, redirects, DNS rebinding, IP spellings · prompt injection through documents and metadata · credential exposure (documents showing default
passwords, logs, query strings) · poisoned or substituted documentation (mirror/typosquat, same URL changed later) · identity confusion and replay of an old
identity · firmware change and silent drift · stage skipping and confused-deputy approvals · resource exhaustion (crawl depth, decompression bombs, huge pages).

## 9. Initial example: TCL Smart TV Pro with Google Cast (offline fixtures only)
Built from the label and public documentation, **not** from the owner's observations, which I have not seen. The first experiment needs those observations,
supplied by the owner as files, or synthetic stand-ins marked synthetic.
* **Likely facets** (to be confirmed by the observations): one physical unit may present as a **Cast** device (mDNS, UUID identity, `media_player` entity) **(doc: Cast)**
  and may also present as an **Android TV Remote** entry (the R0 package's candidate for power state), both under different config entries, i.e. possibly two HA
  devices for one TV, a direct test of identity reconciliation (5.2).
* **Expected unknowns:** whether standby is reported as off or unavailable; the model identifier string versus the marketing name "Smart TV Pro"; whether
  the firmware version appears in the registry. These are exactly the Passport's `UNKNOWN` entries until evidence exists.
* **Fixtures (all offline, synthetic or owner-supplied, no network):** a registry export with two devices for one TV; the same with a changed `sw_version`; a
  mock vendor document and a mock HA integration page at two revisions; hostile variants (companion plan). No fixture is fetched; the replay fetcher serves them.
* **Stated non-goals of the example:** no pairing, no Cast session, no remote-control call, no power command, no connection to the TV.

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

## 13. Verified and unverified
* **Verified from documentation fetched for this document:** device-registry fields and the per-entry uniqueness/merge rules; Cast discovery by mDNS and UUID identity and its limits; the existence of `get_states`, `get_services` and a display-variant entity-registry listing in the WebSocket API.
* **General knowledge, not verified here:** HA's discovered-flow/confirm behavior; Scrapy feature names used as pattern vocabulary.
* **Unverified:** whether registry listing needs administrator rights on the owner's version; how the owner's TCL TV appears (one device or two, identifiers, standby state); MAC randomization/UUID reset on that TV; availability of vendor documentation for the exact model.
* **Not examined:** the owner's actual observations, network, HA instance or devices.
