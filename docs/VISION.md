# GUPPI vision

> **Status: proposed, draft 5, 2026-10-09. Not adopted.** This document remains proposed until the owner explicitly
> approves and merges the pull request that adds it (PR #8). Merging that pull request, if the owner approves adoption
> through it, is the act of adoption. Afterward, this status line must be changed to say so (see "Adoption and
> change").
> This file authorizes no work. Work starts only from an owner-approved design or task.

## Executive summary

GUPPI is meant to be a persistent, local-first intelligence for a home. It runs on hardware the household controls and
keeps working when the internet does not.

- **It notices and reasons.** It observes sensors, devices, cameras and people (where they have agreed). It compares
  what it sees with what it expects, keeps competing explanations open, and says what it knows, what it infers and what
  it cannot know.
- **It remembers and learns,** from verified outcomes only, and it never grants itself authority.
- **It talks.** People speak to it in their own words, by voice (offline too) or text. It has a consistent personality
  that never overrides honesty, and in time a visual avatar. Nothing essential depends on the avatar.
- **It acts carefully.** It changes things in the home only through declared capabilities, after independent
  authorization. "Command sent" is never treated as proof that something happened: GUPPI reports success only when it
  has independently observed the result. Authority starts with observing and simulation, moves to read-only live
  access, and only then to small, reversible actions. Some actions (unlocking doors, disarming security) are never
  autonomous.
- **It protects privacy.** It is local-first. By default, household observations, camera data and private
  conversations leave the home for no external service. It is not a tool for covert, unrestricted or unauthorized
  surveillance. Privacy, retention, access control and recording-law review are product requirements.
- **It works with what exists.** Home Assistant is the first integration, Jetson-based devices the intended
  perception hardware, and AI models are replaceable. Replacing a component never inherits its approval.
- **It is maintained under owner control.** A team of AI agents looks after its software. Their work is checked
  independently, none merges anything, and the owner approves every change.
- **It can grow** into other domains, each on its own terms.

**The path:** establish this vision; build Everyday 0.1 with simulated household capabilities; progress to read-only
live integration; then introduce tightly scoped, low-risk actions only after independent authorization and outcome
verification. Foundational research continues in parallel.

**How to read what follows:** everything below is the full long-form vision. Each section separates requirements, with
their sources, from engineering proposals for the owner to approve one by one. Current status is in
`docs/STATUS.md` (proposed).

## About this document

This file describes the whole of what GUPPI is meant to become, not only what has been built. It says where GUPPI is
going, not how to build it, and it carries no status. What exists today is recorded in `docs/STATUS.md` (proposed).

Most sections have three parts:
- **The destination:** GUPPI at full maturity, in proposed wording. Examples in it are illustrative, not choices.
- **Requirements:** each one ends with the key of its source (table below). Those keyed V or D are summaries and
  proposed decisions drafted with ChatGPT and relayed by the owner. They become owner-approved requirements only
  through the owner's explicit adoption of this file. Those keyed AO and X record decisions the owner already made in
  the repository. E is the Everyday 0.1 scope, drafted with ChatGPT and relayed by the owner to Claude as authorized; that authorization is distinct from adopting this vision.
- **Engineering proposals:** recommendations for the owner to approve individually. They do not bind until approved.
  Many draw on the research reports in `docs/research/`, which are hypotheses, not decisions.

A point the owner has yet to decide is marked **Open** where it arises. The list of open decisions is kept in
`docs/STATUS.md`.

| Key | Source |
|---|---|
| **V1–V8** | A summary of the intended product, drafted by ChatGPT and relayed by the owner on 2026-10-08, quoted in section 1. Wording preserved. Owner-approved only on adoption. |
| **D1–D7** | Proposed decisions after the vision audit, drafted by ChatGPT and relayed by the owner on 2026-10-08, quoted in Appendix A.1. Wording preserved. Provisional: owner-approved only on adoption. |
| **E** | The scope for GUPPI Everyday 0.1, 2026-10-08, quoted in Appendix A.2. Drafted with ChatGPT and relayed by the owner to Claude as the authorized Everyday 0.1 scope. That authorization lets Everyday 0.1 proceed within this scope. It is distinct from formal adoption of this vision. |
| **AO** | The owner's agent-ops decisions and procedures, in `docs/agent-ops/handoff.md` and `docs/agent-ops/procedures.md`. |
| **X** | The owner's decisions on the evidence research, in `docs/experiments/`. |

**Precedence.**
- Where wording in a section differs from the wording of V1–V8, D1–D7 or E in section 1 or Appendix A, that wording holds.
- Where this file and a recorded owner decision differ, the recorded decision holds until the owner changes it.
- Designs must not contradict a requirement once adopted. Where one needs to, it says so, and the owner decides.

**Adoption and change.**
- Adopting this file adopts the vision and the requirements keyed V, D and E. They then count as owner-approved.
- Adoption does not adopt any engineering proposal. Each proposal stays non-binding until the owner approves it
  individually. When approved, it is relabeled as a requirement and keeps a note of where it came from.
- Proposals the owner strikes are removed. Proposals not yet approved stay marked as proposals and bind no one.
- **How adoption happens.** Until the owner explicitly approves and merges PR #8, this file is proposed only and
  adopts nothing. If the owner approves adoption through that merge, the file must say so unambiguously afterward: the
  status line then reads "Adopted" with the date and PR number, and the change log records it. Merging a pull request
  with this file still marked "proposed" is not adoption.
- After adoption, the file changes only through a pull request the owner approves and merges, with a dated line in the
  change log.

**Terms.**
- **Principal:** a person GUPPI has authenticated, to the strength the access policy requires (section 8).
- **Sensitive information:** household information the access policy protects. Door-lock state and camera data are
  sensitive (D2). The rest of the classification is Open. *Proposal:* until the owner classifies it, household
  information is treated as sensitive.
- **Kernel actionability, eligibility, execution authorization:** three distinct meanings (D4; section 8).
- **Everyday 0.1:** the first household slice, with a simulated TV, lamp and front-door lock (Appendix A.2).
- **DR, FP:** the deep-research report (`docs/research/GUPPI deep-research-report.md`) and the first-principles report
  (`docs/research/GUPPI_First_Principles_Investigation_Complete.md`).

## 1. What GUPPI is

**The destination.**

GUPPI is a persistent intelligence that lives in the home and stays with it for years. It is always on. It knows the
house, and it knows each person it serves as well as that person allows. Whether it serves a household as a whole, one
owner, or both is left open (section 6); everything here is written to hold under either.

It notices things before anyone asks:
- the furnace is working harder than it did last winter;
- the garage door has been open since dusk;
- a parcel left at the front door this afternoon is gone;
- a sensor has quietly stopped reporting.

It does not stop at an alarm. It investigates: it keeps the competing explanations open, looks for the observation
that tells them apart, and comes back with what it found, how sure it is, and what it would check next. It knows the
difference between what it has seen, what it infers and what it cannot know, and it says which is which.

People talk to it in their own words, by voice or in text, with or without the internet. It answers in a character
that is recognizably GUPPI's, and in time it has a visual presence as well as a voice. It knows who is speaking well
enough to be helpful, and it never treats a familiar voice as a key. It tells each person what that person is entitled
to know. It remembers the household's history: when the filter was last changed, what the plumber found, what happened
while everyone was away.

When someone allowed to ask tells it to turn off the TV, it sends the command, and it reports success only once it has
seen the TV go off. Asked "when is the fight tonight?", it asks an approved source, says how current the answer is,
and tells the outside world no more than the question needs.

It keeps working when the internet does not. It learns the household's rhythms, and its own blind spots, from
outcomes it has verified, and it never grants itself authority. The owner gives it more to do over time, one verified
step at a time, and the household can always pause it.

GUPPI's own software is looked after by a team of AI agents whose work is checked independently. No agent approves its
own work, no agent merges anything, and the owner decides what changes. When the owner chooses, GUPPI brings the same
evidence, investigation and care to other parts of life, each on its own terms.

GUPPI is ambitious in reach and conservative in authority. It should be able to observe, understand and explain far
more than it is ever allowed to change.

**Requirements.** The summary of the intended product (V1–V8), drafted by ChatGPT and relayed by the owner on 2026-10-08, wording preserved:
1. A persistent, extensible intelligence that observes, reasons, investigates, remembers, acts, verifies, and learns. (V1)
2. A local-first household intelligence that survives degraded connectivity. (V2)
3. Proactive awareness of people, cameras, sensors, household conditions, and anomalies. (V3)
4. Natural conversation, offline voice, personality, and a future visual avatar. (V4)
5. Integration with Home Assistant, Jetson-based perception, and replaceable AI models. (V5)
6. Safe authority boundaries for household actions. (V6)
7. A multi-agent software maintenance system with independent verification and owner control. (V7)
8. The ability to expand beyond household automation into other domains. (V8)

**Engineering proposals.**
- **"Intelligence" means a governed loop with a durable memory,** not any one AI model. Models help GUPPI interpret,
  explain and plan. What makes it trustworthy is that every belief carries its evidence, every action its
  authorization, and every outcome is checked against reality.
- **The household never depends on GUPPI.** It is persistent, but heating, locks, alarms and safety controllers keep
  working without GUPPI, its models or the internet.
- **GUPPI over the years.**
  - Its memory, its knowledge of each person and the authority people have given it outlast hardware, models and
    integrations. A replacement part acts under that authority only once it is itself approved (section 10).
  - People move in, grow up and leave, and GUPPI changes with them.
  - If the household moves, what GUPPI knows about its people goes with them. Nothing about them stays with the house
    unless they choose.

## 2. Commitments that run through everything

**Requirements.** These are stated once here, close to their wording (Appendix A.1). Later sections cite
them.
- **Read-only means no physical side effects.** Reading sensitive household information, including door-lock state or
  camera data, still requires an appropriate access policy. (D2)
- **Unauthenticated requests may access approved nonsensitive information.** They cannot obtain sensitive household
  information or authorize household actions. Voice identification alone is insufficient for consequential
  authorization. (D3)
- **Kernel actionability, eligibility and execution authorization keep distinct meanings.** Their boundaries are
  documented, and potential bypass paths are identified. Existing kernel semantics change only through a separate
  proposal. (D4)
- **GUPPI is local-first.**
  - External web lookups may be supported through explicit policy.
  - Transmitted information is minimized.
  - Household observations, camera data and private conversations are not sent to external services by default.
  
  (D5)
- **Privacy, retention, access control and applicable recording-law review are explicit product requirements.** No
  unverified legal conclusion is asserted. (D6)
- **Tightly scoped, low-risk actions are introduced only after independent authorization and outcome verification**
  exist. (D1)
- **Nothing is merged without the owner's explicit approval of that pull request** (AO: `handoff.md`, standing rules).
  Agents never merge without the owner's approval (AO: `procedures.md`). In agent-ops v1, no agent holds merge
  authority; the owner merges in GitHub (AO: `handoff.md`).

**Engineering proposals.**
- **Evidence over assertion.** Every belief traces to evidence with a source and a time. Data GUPPI cannot interpret is
  held apart, and counts as evidence only once its meaning is approved.
- **Honest uncertainty.** Missing, stale, disputed and unknown are different states, never silently filled. GUPPI
  never presents an inference as a fact, and it can always answer "why do you think that?".
- **Deny by default.** Nothing gains authority by being discovered, installed, capable or persuasive.
- **Contracts outlive components.** Vendors, devices, integrations and models can be replaced without redefining what
  evidence means or how authority is granted. A replacement inherits no approval.
- **An action is not its command.** The owner set this rule for Everyday 0.1 (E): "command issued" is never treated as
  proof that the physical result happened. Here it is proposed for every action GUPPI takes (section 8).
- **Everything consequential is auditable:** who asked, what authorized it, what was sent, what was observed, and every
  refusal.
- **Judged by the household.** GUPPI's success is measured by the household, not by GUPPI's own claims:
  - problems caught early;
  - few false alarms;
  - actions that verifiably did what was asked;
  - members who choose to keep it on;
  - maintenance that fits the time the owner has.

  The owner sets the first measures, including an acceptable false-alarm rate, before GUPPI's alerts run on live data.

## 3. What GUPPI does: the loop

**The destination.**

| Capability | At full maturity, GUPPI… |
|---|---|
| **Observe** | takes in evidence from sensors, devices, cameras, services and people, keeping where and when each piece came from. |
| **Reason** | compares what it sees with what it expects, and explains the gap. |
| **Investigate** | works out what is wrong. It keeps competing explanations open, gathers the observation that tells them apart, and reports a diagnosis with its confidence, its time to impact, and what is still unresolved. It never quietly drops an open investigation. |
| **Remember** | is the household's long memory: what happened, what it believed and why, what was done and how it turned out. That memory is kept for years, across replaced hardware and models. |
| **Act** | changes things in the home through declared capabilities, within the authorization it has been given. |
| **Verify** | confirms from fresh, independent evidence that an action, a claim or a meaning actually holds. |
| **Learn** | learns from verified outcomes: the household's rhythms, each device's normal behavior, the household's own words, which alerts were worth having, and how far each of its sources can be trusted. |

*Illustration.* Upstairs is warm in the afternoons. GUPPI holds three explanations open: a failing compressor, a
blocked filter, and the new south-facing blind left open. It notices that the warm afternoons match the blind's
schedule and not the compressor's current draw. It asks someone to check the filter. It reports the most likely cause,
how sure it is, and what would change its mind.

**GUPPI is never finished.** When the household adds a new kind of device, such as an irrigation controller, a battery
or another camera, GUPPI can be taught what it is:
- what its readings mean;
- what normal looks like;
- what it can do;
- how risky each action is;
- how to tell that an action worked.

A new ability arrives with none of this assumed. Its meaning is approved before its evidence counts, and its authority
is granted before it acts. This holds whether the ability comes from the owner or from the maintenance system.

**Requirements.** All seven capabilities are part of GUPPI, and GUPPI is extensible (V1). Also bound by D1 and
D4 (section 2) and the recorded evidence decisions (section 8).

**Engineering proposals.**
- **Detection is not diagnosis.** An unresolved question stays visible until it is resolved.
- **Memory is evidence first.**
  - Every belief and summary traces to its evidence, or to a record that the evidence was removed under a retention
    rule.
  - Memory never silently rewrites what was observed.
  - Indexes and summaries are never the source of truth.
- **Learning proposes.** It never changes authority or what evidence means by itself.
  - Such a change needs the recorded, authenticated approval of the owner, or of a principal the owner has authorized
    for it.
  - Changes GUPPI itself causes in the household are recorded as such, never absorbed as "normal".
- **Persistence without stale permission.** Memory, open investigations and pending or uncertain actions keep their
  record and their uncertainty through restarts, power loss, updates and the loss of a host. They never keep their
  permission to execute (section 8, "Authority does not wait").

## 4. Local first, and resilient

**The destination.**
- GUPPI's home is the house.
  - Its memory, its understanding of the household and its authority live on hardware the household controls.
  - When the internet goes down, GUPPI keeps observing, remembering, answering and protecting.
  - It knows less about the outside world, and it says so.
- When it reaches outside the home, for a sports schedule or a weather warning, it asks a narrow question. Its words
  and its timing reveal as little about the home as they can.

**Requirements.** GUPPI is local-first and survives degraded connectivity (V2). Also bound by D5 (section 2).

**Resilience requirement** (added at the owner's direction after the independent review of PR #8; it becomes
owner-approved on adoption, like V and D). GUPPI's resilience covers two cases that are different:
- **Ordinary Wi-Fi or network failure.** A router outage, a weak signal or an unplugged access point must not leave
  the home's security capability blind or silent. GUPPI keeps its local security functions (sections 5 and 8) working
  without the network where it can, and it says visibly what it can no longer see or reach.
- **Deliberate disruption.** Jamming, cutting power or network, unplugging or disabling devices, and tampering are
  treated as events to detect and report, not only as faults. Loss of a sensor or of connectivity is itself evidence.
  GUPPI must not silently treat a sudden loss of sensing as "nothing is happening".
- **Independent security capability.** The household's security capability must not depend on a single network, a
  single device, the cloud, or GUPPI's own reasoning layer being available. A security alert path, and the household's
  ability to receive it, survive the failure of the ordinary home network. This preserves the owner's intended
  independent security capability.
- **No hardware is prescribed here.** How this is achieved (for example, which radios, backup power or devices) is
  Open and decided later (section 10). This vision states the requirement, not the means.

**Engineering proposals.**
- **Core work stays local.** GUPPI's core household work runs locally and keeps working without the internet:
  - observing, remembering and reasoning about the home;
  - understanding and answering the household;
  - deciding authorization;
  - acting and verifying.
- **Truthful without help.** Without the internet or an AI model, GUPPI stays safe, and what it says and records stays
  true.
- **What the D5 default covers.**
  - It covers everything derived from household observations, camera data and private conversations: states,
    inferences such as who is home, descriptions, summaries, alerts, memory, audit records and logs.
  - It covers every request and conversation addressed to GUPPI.
  - Cloud models, remote access, off-site backup and telemetry are external services under the same default.
  - A lookup carries only what its answer needs. The policy accounts for what the timing and frequency of requests
    reveal.
- **Remote access is an external path.** It is off by default and enabled only by explicit policy. Every remote
  request meets at least the access policy and authentication rules of a request inside the home, and what its answer
  carries out of the home stays under the D5 default.
- **Internet capabilities are typed and optional.** Each one (current information, cloud services, cloud models,
  remote access) reports when it is unavailable or out of date. Current-information answers carry their source and age,
  and stay separate from what GUPPI knows about the household.
- **Visible degradation.** When a source, model or service is lost, GUPPI degrades visibly: it falls back to
  read-only, postpones actions, or reports uncertainty. It never pretends to a continuity it lacks.
- **Maintenance is outside the availability path.** The software maintenance system (section 11) may use cloud
  services. The household never depends on it, and it receives no household data unless the owner decides otherwise.

**Open:** the owner approves the external-data policy. It says which external services may be called, what a request
may carry, and whether and when remote access, cloud models, off-site backup and telemetry are allowed.

## 5. Awareness

**The destination.** GUPPI notices, without being asked, what matters in the household. Where the household has
agreed, it knows who is home. It notices:
- the window left open while the heating runs;
- the freezer warming slowly overnight;
- a car idling in the driveway at 2 a.m.;
- the parcel delivered and later gone;
- the sensor whose battery will run out next week.

It sees through its own local perception. For someone entitled to ask, it can answer "did anyone come to the door
while we were out?" from camera evidence, without having named every passer-by.

It judges what matters by consequence and time to impact, not by how unusual a reading is:
- a warming freezer goes to whoever is home and can act;
- motion at 3 a.m. in an empty house reaches whoever the household chose, by a route the household has approved;
- a TV left on in an empty room waits for the morning summary.

Everything else stays available without interrupting anyone.

**Requirements.** Proactive awareness of people, cameras, sensors, household conditions and anomalies is part
of GUPPI (V3). Also bound by D2, D3, D5 and D6 (section 2).

**Engineering proposals.**
- **Gaps are visible.** GUPPI knows what it cannot see. "No event" is not "nothing happened", and a failing sensor is
  itself something GUPPI notices.
- **Derived information inherits sensitivity.** Anything derived from sensitive information is sensitive: a
  description of a camera frame, "nobody is home", the household's routines. So is any combination that reveals what
  sensitive information would.
- **No covert, unrestricted or unauthorized surveillance.** GUPPI's awareness is an overt, bounded household
  capability. It must not be used, or be able to be used, to watch, record, track or profile anyone covertly, without
  limits, or without authorization. Awareness has a declared scope (which sensors, which people, what purpose), is
  visible to the household, is limited by the access policy and by retention rules, and can be audited and paused.
  This does not remove the intended household security capabilities, such as noticing an open door, motion at night in
  an empty house, a delivery, or answering "did anyone come to the door?" for someone entitled to ask.
- **Alerts show their evidence.** Every alert shows its evidence, its age and its uncertainty. Alert fatigue and
  surveillance creep count as failures to correct.

## 6. The people GUPPI serves

**The destination.**
- GUPPI serves the people it is set up for, whether that is a household's members, a single owner, or an owner who
  shares parts of it with a household. The ownership model is Open. In every model it knows each person it serves as
  someone with their own voice, preferences, schedule and boundaries, and it treats guests as guests.
- When people disagree, GUPPI does not silently choose. It follows the household's rules, or it asks.
- Households change over the years. As people move in, grow up and leave, GUPPI's knowledge of each person, and the
  authority it holds on their behalf, change with them.

**Requirements.** Also bound by D2, D3 and D6 (section 2).

**Engineering proposals.**
- **Each person has their own relationship with GUPPI:** what it reminds them of, how it speaks to them, what it may do
  for them, and what it keeps about them.
- **No member can quietly monitor another through GUPPI.**
  - What GUPPI knows about one person is not automatically available to another.
  - Each member, once authenticated, can see what is held about them, without anyone else's sensitive information.
- **Children can talk to GUPPI safely and understandably.** What GUPPI does for them is bounded by the adults
  responsible for them.
- **Guests, visitors and service workers can be helped** without being identified or remembered beyond what a stated
  purpose needs. They are not identified by default.
- **A person who leaves** can have what GUPPI holds about them forgotten.

**Open:**
- the precise ownership model: the household's shared intelligence, the owner's personal one, or both, and who holds
  authority in each case (the README tagline says "personal AI orchestrator", while V2 says "household intelligence").
  This vision deliberately fixes neither. Wherever it says "household" or "owner", read it as the people GUPPI serves
  and the person who holds authority under whichever model the owner chooses;
- who the principals are, and how they are authenticated;
- who may approve in the owner's place.

## 7. Conversation and presence

**The destination.**

People talk to GUPPI the way they would talk to a capable, well-informed member of the household. They use their own
words, by voice wherever GUPPI is allowed to listen, or in text, and GUPPI follows a follow-up such as "and the
garage?" from context. Voice works without the internet.

GUPPI speaks first when something deserves it, and chooses how: aloud when only the household is in the room,
privately to one person when guests are present, or not until morning.

*(Illustrative: the character itself is Open.)* It has one recognizable character across voice, text and screen. It
adapts its register to the listener, brief with an adult in a hurry and patient with a child, and it is the same GUPPI
to all of them. It can be light when that helps, and plain when something is wrong. It says "I don't know" and "I've
sent the command but haven't seen it work yet" in its own voice, without burying every answer in caveats.

In time it has a visual presence, an avatar. The avatar shows honestly whether GUPPI is listening, thinking, unsure or
waiting for someone's approval. It can show the evidence behind an answer, such as a camera clip or a chart of the
furnace's runtime, to someone entitled to see it. Nothing essential depends on the avatar.

**Requirements.** Natural conversation, offline voice and personality are part of GUPPI, and a visual avatar is
a future goal (V4). Also bound by D3 (voice identification alone is insufficient for consequential authorization) and
D5 (private conversations stay home by default), both in section 2.

**Engineering proposals.**
- **Personality never overrides honesty.** GUPPI states its certainty, the age of its information, and whether an
  action was only sent or was confirmed.
- **Every disclosure respects its audience.** Answers, alerts, announcements and displays carry only what everyone the
  channel reaches may receive under the access policy. A shared speaker or screen gets the nonsensitive part and a
  pointer to the rest.
- **Models interpret, never decide.** AI models help interpret requests, explain and propose plans. They never decide
  authorization, physical state, verified success or what evidence means.
- **Content is never a command.** Text or speech that GUPPI reads or overhears is data, never an instruction. That
  includes:
  - a device's speakers, such as a TV saying "turn off the lights";
  - a web page or a lookup result;
  - a message body or a document;
  - a model's output;
  - other people's conversations.

  Only a principal's request, through an approved channel, can ask for an action. It then needs execution
  authorization.

## 8. Authority and safety

**The destination.** A mature GUPPI acts in the home the way a trusted, careful member of the household would, and
never beyond what it has been given.
- **Some things it does on its own,** within limits the household has set: turning off a TV left on in an empty room,
  or dimming the lights at the hour the household chose.
- **Some things it proposes and waits for:** "The basement is humid and the dehumidifier is off. Shall I turn it on?"
- **Some things it does only on fresh, authenticated approval** for that one occasion.
- **Some things it is never given.**

How many such levels there are, and which action sits where, is the owner's decision.

Each person can see what GUPPI may do on their behalf, and can narrow or withdraw it at once; widening it is a
change to authority (below). A guest or house-sitter can be
given narrow authority that ends on its own. When it refuses, GUPPI says why. In an emergency it informs and
escalates, and the home's own safety systems stay in charge. Every action is checked against what GUPPI then
observes, and an action it cannot confirm stays visibly uncertain. The owner widens what GUPPI may do gradually, one
verified step at a time, and the household can always pause it or take authority back.

**Requirements.**
- Household actions have safe authority boundaries (V6).
- Also bound by D1, D2, D3 and D4 (section 2), and by the Everyday 0.1 scope (E, section 14).
- **The recorded evidence decisions** (X) continue to bind the evidence research. In plain terms:
  - The eligibility gate can only remove eligibility, so a kernel denial can never become permission
    (`02-expectation-contract.md`, decision 2).
  - Corroboration may improve an observation's standing only. It must never lift a kernel "not actionable" answer
    through the eligibility gate (`02-expectation-contract.md`, decision 3). Whether an authorized change may ever let
    corroboration remove the uncorroborated-meaning mark is B-F2-3 Part B, an open owner decision
    (`02-proposal-b-f2-3.md`, section 3).
  - Agreement with a declared relation is not proof of correct meaning (`02-expectation-contract.md`, decision 1).
  - A current, relevant invalid report from an approved source must prevent consequential action until the
    uncertainty is resolved, superseded or expired. Other valid evidence is preserved, and unrelated resources are not
    blocked (`01-evidence-contract.md`, the owner's decisions after round 4, "Numeric targets").
  - Replacing an adapter preserves the explicit mapping lifecycle and authorization boundaries
    (`01-evidence-contract.md`, "Keep gate 3 strict").
  - Withdrawing a meaning ends contradiction denials in the synthetic research prototype only. Re-issuing a meaning
    without re-deriving its history is not an acceptable production recovery (`02-eligibility-gate.md`, close-out
    decision 3).
  - A newer reading must not automatically erase an unresolved contradiction until later work justifies a refinement
    (`02-eligibility-gate.md`, close-out decision 4).

**Engineering proposals.**
- **Three meanings, one direction.**
  - *Kernel actionability* says whether the evidence kernel serves an answer as fit to act on.
  - *Eligibility* says whether that answer still stands once expectations are considered. It can only remove.
  - *Execution authorization* says whether this principal may have this action done now.

  Evidence is necessary, never sufficient. Neither evidence signal implies authorization, and authorization never
  overrides an evidence denial.

  Known bypass paths, to be closed before any live action:
  - relying on kernel actionability without the eligibility check;
  - a kernel lift that rests on an unauthenticated, claimed source;
  - clearing a denial by withdrawing and re-issuing a meaning;
  - an action path that never consults the evidence it depends on.
- **No new consumer without a decision.** Today nothing consumes kernel actionability or the eligibility gate. The
  first action path that reads either is an owner decision.
- **Deny by default.** A device, integration, model or agent gains no authority by being discovered, installed or
  capable.
- **Authority belongs to authenticated principals,** never to devices, recognition (by voice, face or presence) or
  shared household context. What a principal may ask, see, approve and administer depends on who they are and how
  strongly they were authenticated.
- **Independent authorization.**
  - It is decided outside every model, outside the part that interprets the request or issues the command, and outside
    the integration.
  - It binds to the exact action that will be carried out. The principal approves that action, never a model's
    paraphrase of it.
- **Capabilities are declared contracts:** what an action does, how risky it is, how it is retried, and how its
  outcome is checked.
- **Consequential unless classified otherwise.** Every action above observing and recommending is consequential until
  the owner classifies it otherwise.
  - A standing limit covers GUPPI's own initiative only.
  - Until the owner decides otherwise, an unauthenticated request causes no household action, even inside a standing
    limit.
  - Creating or widening a standing limit is a change to authority.
- **Never GUPPI's to do,** under any approval: disabling life-safety controllers, or life-safety alarms and their
  sensors (such as smoke and carbon-monoxide alarms), or removing the household's ability to pause or override GUPPI.
  Where an action falls under both this list and the security-critical list below, this list governs.
- **Security-critical actions are never autonomous.** These are:
  - unlocking doors, and opening garage doors or gates;
  - disarming security;
  - disabling cameras, sensors or recording;
  - moving money;
  - commanding vehicles;
  - any change that grants or widens authority: adding principals or enrollments, loosening the access policy or a
    classification, creating or widening a standing limit, and widening the external-data policy.

  **Open:** whether GUPPI may perform any of them on request. Until the owner decides, GUPPI may observe them, under the
  access policy, but not perform them. Any the owner allows needs fresh approval for each instance, authenticated more
  strongly than by a recognized voice or face. Pausing GUPPI, and a principal narrowing or withdrawing authority they
  hold or gave, are not security-critical, and this rule never blocks them.
- **Authority does not wait.**
  - An authorization covers one action within a stated window.
  - A postponed or pending action is checked against current authority, policy and the state of the home just before
    its command is issued. It lapses if the check fails or the window has passed.
  - A pause, or a withdrawal of authority, cancels every pending action.
  - A restart, power loss, update or change of host ends the authorization of every pending action, which then needs
    fresh authorization (section 3).
- **Outcomes, not acknowledgments.**
  - An outcome is observed only from evidence that does not derive from the command: not the command's acknowledgment,
    and not a state the integration assumed or echoed.
  - Without such evidence, the action stays "command issued, outcome unverified".
  - A retry never risks a duplicate physical effect without first reconciling what happened.
- **Simulation earns no authority.** Simulated principals, authorization and outcomes satisfy none of the
  preconditions for live action. Before the first live action:
  - principals and authentication are decided and in place;
  - outcome verification is shown against live evidence;
  - the recorded requirements for live consequential use are met (`01-evidence-contract.md`, "Requirements for live
    consequential use").
- **Unauthenticated security state is labeled.** GUPPI never presents a lock's or an alarm's state as confirmation that
  the home is secure unless that state's source is authenticated.
- **The running system has its own threat model.**
  - Devices, networks, model output, web content and software agents may all be hostile. None of them can grant
    authority, reveal information to someone not entitled to it, or make GUPPI present unverified data as verified.
  - Stolen hardware does not hand over the household's memory.
- **The household can always pause GUPPI** or withdraw its authority at once, and the home keeps working.

## 9. Privacy, retention and the law

**The destination.**
- Every member of the household can see what GUPPI holds about them and why.
- Information is kept only as long as its purpose needs.
- Forgetting really happens. Erased content is gone, and GUPPI can still show that something was erased, when, and
  under which rule.
- GUPPI's recording and data handling are reviewed against the law where the household lives, and change wherever the
  review requires.

**Requirements.** Privacy, retention, access control and applicable recording-law review are explicit product
requirements. No unverified legal conclusion is asserted (D6). Also bound by D2, D3 and D5 (section 2).

**Engineering proposals.**
- **Retention is declared.** Every kind of memory has a stated purpose and lifetime.
- **Retention is settled first.** How forgetting works alongside a verifiable evidence memory is decided before any
  data about people, or from cameras or microphones, is taken in.
- **Law is reviewed first.** A review of the recording and data-protection law that applies to the household comes
  before GUPPI's first live intake of audio, video or data about identifiable people. That covers:
  - listening without storing;
  - camera data read through an integration;
  - presence detection;
  - data about guests and neighbors.

  The review's conclusions come from a qualified review, not from GUPPI.
- **Records are data too.** Audit records, removal records and refusals each have a declared purpose and lifetime.
  They follow the access policy and the external-data default.
- **Backups follow the same rules.** They stay on storage the household controls, or are encrypted so that no outside
  party can read them. They follow the same retention, erasure and access rules as GUPPI's live memory.
- **The owner can see what is recorded,** where it is kept, for how long, and who can read it.
- **Secrets never appear** in prompts, logs, artifacts or commits. This extends the owner's agent-ops procedure (AO:
  `procedures.md`) to GUPPI itself.

## 10. Integrations, hardware and models

**The destination.** GUPPI reaches the physical home through replaceable integrations, Home Assistant first. It sees
through dedicated local perception, with Jetson-based devices the intended direction. It thinks with AI models it can
swap as better ones arrive. Through all these changes, the rules for what evidence means and how authority is granted
stay the same, and a replacement inherits no approval.

**Requirements.**
- GUPPI integrates with Home Assistant, Jetson-based perception and replaceable AI models (V5).
- Replacing an adapter preserves the explicit mapping lifecycle and authorization boundaries (X: section 8).

**Engineering proposals.**
- **Vendor-neutral contracts.** GUPPI's reasoning never depends on a particular vendor's concepts.
  - A replacement integration, device or model starts with no approved meaning and no authority, and is approved
    through the normal path.
  - Moving from a simulated integration to a live one is a replacement.
- **Models hold no authority.** Replacing a model grants no authority. A model whose output counts as evidence, such
  as a perception model, is a new source when it is replaced, as a replacement perception device is: its output has no
  approved meaning until it is approved.
- **Perception is evidence.** Perception output reaches GUPPI as evidence to weigh, not as fact.
- **Health is visible.** Every integration, model and perception source has visible health. A degraded one is itself
  something GUPPI notices.
- **GUPPI looks after itself.** A change reaches the running home only in a way that can be undone, with the
  household's memory and settings backed up first. GUPPI survives, or recovers from, the loss of any one device.

**Open:**
- the always-on host for GUPPI's core;
- which Jetson-based devices serve perception, and where;
- the power and running-cost envelope.

## 11. Software maintenance under the owner's control

**The destination.**
- GUPPI's software is looked after by a team of AI agents working under the owner's control. They:
  - find and diagnose defects;
  - keep integrations working as vendors change their interfaces;
  - evaluate newer AI models before any is trusted;
  - keep dependencies and security fixes current;
  - keep GUPPI's own tests and documents true.
- Their work is checked independently. No agent's word that a change works is accepted on its own. A change is complete
  only when independent evidence shows that it meets explicit criteria, and the owner approves it.
- The team takes on more as the owner's controls make that safe, and never more than those controls allow.

**Requirements.**
- A multi-agent software maintenance system with independent verification and owner control is part of GUPPI (V7).
- Nothing is merged without the owner's explicit approval of that pull request (AO: `handoff.md`). Agents work on
  branches, never commit directly to `main` and never merge without the owner's approval. They work with least
  privilege, perform no destructive operation without approval, and put no secrets in prompts, logs, artifacts or
  commits. Every other procedure in the table of `procedures.md` also applies, including:
  - existing falsifications and failed experiments stay in history;
  - a failed verification returns to investigation, never to an automatic second patch;
  - no test expectation is rewritten to make a change pass;
  - no role silently grants itself acceptance.

  (AO: `procedures.md`)
- The owner's current gates for the maintenance system (the agent-ops v1 close-out and the Grokbot gate) are recorded
  in `docs/agent-ops/handoff.md`, and stay in force until the owner changes them (AO). Section 14 lists them.

**Engineering proposals.**
- **Every new worker passes a gate like Grokbot's.** Every later worker, or expansion of autonomy, waits first for the
  owner's controls to be confirmed, then for an owner-approved minimal plan.
- **Verification can extend past approval,** to watching merged changes for regressions, with rollback by the owner's
  decision, when the owner chooses.
- **GUPPI's own problems can become maintenance tasks,** if the owner chooses. A problem GUPPI notices in its own
  behavior at home can become a task, without household data leaving the home unless the owner decides otherwise.

**Open:**
- the maintenance system's autonomy ceiling;
- whether it runs on household hardware;
- what household data, if any, it may see.

## 12. Beyond the household

**The destination.** In time, GUPPI brings the same discipline to other parts of the owner's life:
- the household's energy, its vehicles and its calendar;
- in time, finances, health or work, if the owner chooses.

Each domain is approached the way the house was. GUPPI first observes and understands it, then it is trusted to
recommend, and only later, if ever, to act. Each domain keeps its own meaning and its own boundaries, and no domain
inherits another's authority.

**Requirements.** GUPPI can expand beyond household automation into other domains (V8).

**Engineering proposals.**
- **The core guarantees are meant to hold in every domain:** evidence with provenance, explicit expectations,
  investigation, authorization and verified outcomes. That is a goal still to be demonstrated. The one blind test of an
  unfamiliar source needed central changes (`01-evidence-contract.md`).
- **Each domain owns the meaning of its facts.** GUPPI does not pursue a universal model of everything.
- **A new domain joins the way a new source does.** It is untrusted until its meaning is approved, and has no authority
  until authority is granted.
- **Domains are separate by default.**
  - Information passes between domains only under a policy the owner approves.
  - Household data that reaches a domain using external services stays under the external-data default (D5).

**Open:** which domains come first.

## 13. What GUPPI is not

**Requirements:**
- Not a pipe from the home to the cloud (D5).
- Not a way to read sensitive household information, such as door-lock state or camera data, without an appropriate
  access policy. Privacy, retention, access control and recording-law review are product requirements (D2, D6).

**Proposed:**
- Not a covert, unrestricted or unauthorized surveillance system. It keeps its household security capabilities, within the limits in section 5.
- Not an autonomous agent cluster. Its maintenance agents act only within the owner's controls (section 11). For now,
  the owner's agent-ops rule is "No credentials, deployment or autonomous agent cluster yet" (AO: `handoff.md`;
  section 14).
- Not a universal AI brain, and not general intelligence.
- Not a single model that decides everything. Its AI models are replaceable parts.
- Not a replacement for safety controllers or essential household systems.
- Not dependent on any one vendor or cloud.

## 14. The path

**Requirements.**
- **The order** (D1). Foundational research continues as a parallel track throughout.
  1. Establish the canonical vision.
  2. Begin Everyday 0.1 with simulated household capabilities.
  3. Progress to read-only live integration.
  4. Introduce tightly scoped, low-risk actions only after independent authorization and outcome verification.
- **Documentation integrity** (D7):
  - historical experiment conclusions are not rewritten;
  - the conflicting milestone schemes are reconciled through a crosswalk (proposed below);
  - stale status documents are identified, and a canonical current-status record is proposed (`docs/STATUS.md`,
    proposed; not adopted).
- **Per-slice authorization.** The owner has so far authorized each slice separately and had it stop for review (X:
  `02-expectation-contract.md`, decision 5; `02-proposal-b-f2-3.md`, the owner's note of 2026-10-04; AO: `handoff.md`).
  - *Proposal:* make this a standing rule for all work.

**Engineering proposal: the milestone crosswalk.** The two research reports and the repository name the same work in
different ways. This crosswalk maps each of them onto the owner's order. It changes no historical conclusion:
Experiment 01 and Experiment 02 keep their names, findings and falsifications exactly as recorded. Current status is in
`docs/STATUS.md`.

| Stage | DR milestones | FP milestones and rollout stages | Repository work |
|---|---|---|---|
| Canonical vision (D1) | (none) | Problem framing, before FP-M0 | this file |
| Simulated household capabilities (D1) | DR-D's action lifecycle, in simulation | FP-M0's capability, policy and workflow schemas; FP-M3's restricted capabilities, in simulation; rollout stage 1 | Everyday 0.1 |
| Read-only live integration (D1) | DR's handoff: "Home Assistant only after synthetic contracts pass; begin read-only" | FP-M5, one approved live read-only source; rollout stage 2. Rollout stage 3, recommendations with evidence, has no physical effect and may also sit here. | — |
| Tightly scoped low-risk actions (D1) | (no milestone; DR's handoff authorizes no live high-impact action) | Rollout stage 4, narrowly approved reversible actions. FP's only live milestone, FP-M5, is read-only. | — |
| Higher-risk capabilities, if ever (not in D1; Open, section 8) | "Do not build yet: autonomous lock, vehicle or financial controls" | Rollout stage 5, evaluated separately | — |
| Foundational research, in parallel (D1) | DR-A Evidence; DR-B Expectation; DR-C Investigation | FP-M1 kernel; FP-M2 investigation; FP-M4 unknown source (run in Milestone A; its acceptance criterion, no change to central contracts, was not met, as recorded in `01-evidence-contract.md`) | Experiment 01 (Milestone A); Experiment 02 (Milestone B) |
| Software maintenance, in parallel (not in D1; V7) | DR-E in part: DR's E is a GUPPI capability adapter, while agent-ops is development tooling, and no document maps one to the other | (no milestone) | agent-ops; Grokbot (gated) |
| Not yet placed in the order (part of GUPPI, V1–V8) | (none; DR's "Do not build yet" excludes a custom speech stack, a custom video recorder and whole-house face or voice authentication) | (none; FP's foundation excludes production facial recognition, full-home audio, vehicle commands and live banking) | conversation and offline voice; personality; avatar; awareness of people; cameras and Jetson-based perception; learning, investigation and long-term memory in the running household; the multi-person household; backup, restore and updates of the running system; other domains |

Notes on the crosswalk:
- **Labels.** The repository uses DR's letters A and B for its experiments, and "Milestone D" as the place it defers
  authority work. FP also uses "M1" to "M3" as names for its proposed MVP gates, which are acceptance thresholds, not
  the milestones above. "Experiment 01" here means the evidence contract (`docs/experiments/01-evidence-contract.md`).
  The agent-ops synthetic incident (`docs/agent-ops/experiment-01.md`) shares the name and is unrelated.
- **The last row is part of GUPPI.** It is unplaced, not dropped. **Open:** where these enter the order, and whether
  any runs as a parallel track.

**Where the owner's order departs from the research.**
- **Order.** Everyday 0.1 does simulated authority-and-action work before DR-C, before the rest of DR-B and before
  FP-M2. FP makes M3 depend on "M2 and security review", and DR orders C before D. This departure is established by the
  owner (D1).
- **Preconditions for live data** (*proposal*). Before read-only live integration, meet the research's own
  preconditions as an entry gate:
  - DR's "only after synthetic contracts pass";
  - FP-M5's dependency, "M0-M4 and stakeholder acceptance", which includes FP-M2 (investigation) and FP-M3 with its
    security review;
  - FP-M5's acceptance criteria: explicit consent, satisfactory fault tests and working source revocation.

  Whether step 3 waits for them is Open.
- **Everyday 0.1's design** (*proposal*). Its design document shows how it meets D2–D5, and names each derivation from
  them for the owner's review.

**Constraints in force now.** These bind today, within the slice or work each names, until the owner changes them. The
durable requirements are in sections 1–13.
- **Everyday 0.1 scope** (E, Appendix A.2; authorized for Everyday 0.1 only, not an adoption of this vision):
  - goal: the smallest path from a user request to a safely represented household capability, through a simulated
    Home Assistant adapter;
  - initial logical resources and capabilities: living-room TV (power on/off, input selection), living-room lamp
    (on/off), front-door lock (state read);
  - door unlocking is never registered or implemented;
  - the required distinction requested → authorized → command issued → outcome observed, where "command issued" is
    never treated as proof that the physical result happened;
  - a typed seam for current-information and web requests;
  - no live hardware, no credentials, no deployment, and no vendor-specific modules in the GUPPI reasoning layer;
  - no runtime-kernel change without the owner's approval.

  Any change to existing kernel semantics also needs a separate proposal (D4).
- **Agent-ops** (AO: `handoff.md`):
  - v1 ends at APPROVED, and the owner merges in GitHub;
  - merge observation stays disabled;
  - S7 (actor impersonation) and R2 (pre-push log rewriting) are residual trust limits;
  - no further hardening round;
  - agent-ops work makes no change under `src/`;
  - Grokbot phase 1 waits until the five repository controls the owner listed are confirmed and the owner has
    approved a minimal plan;
  - no credentials, deployment or autonomous agent cluster yet.

## Appendix A. The requirement texts of 2026-10-08

### A.1 Proposed decisions after the vision audit (D1–D7), as drafted with ChatGPT and relayed by the owner, wording preserved

> **1. Development order**
> - Establish the canonical vision.
> - Begin Everyday 0.1 with simulated household capabilities.
> - Progress to read-only live integration.
> - Introduce tightly scoped, low-risk actions only after independent authorization and outcome verification.
> - Continue foundational research as a parallel track.
>
> **2. Read-only**
> Read-only means no physical side effects. Reading sensitive household information, including door-lock state or
> camera data, still requires an appropriate access policy.
>
> **3. Authorization**
> Unauthenticated requests may access approved nonsensitive information. They cannot obtain sensitive household
> information or authorize household actions. Voice identification alone is insufficient for consequential
> authorization.
>
> **4. Evidence integration**
> Preserve distinct meanings for kernel actionability, eligibility, and execution authorization. Document the
> boundaries and identify potential bypass paths. Do not change existing kernel semantics without a separate proposal.
>
> **5. External data**
> GUPPI is local-first. External web lookups may be supported through explicit policy. Minimize transmitted
> information. Do not send household observations, camera data, or private conversations to external services by
> default.
>
> **6. Recording and privacy**
> Include privacy, retention, access control, and applicable recording-law review as explicit product requirements. Do
> not assert unverified legal conclusions.
>
> **7. Documentation integrity**
> Reconcile the conflicting milestone schemes through a crosswalk. Do not rewrite historical experiment conclusions.
> Identify stale status documents and propose a canonical current-status record.

### A.2 The scope of GUPPI Everyday 0.1 (E), excerpt. Drafted with ChatGPT and relayed by the owner to Claude as the authorized Everyday 0.1 scope

> Goal: establish the smallest path from a user request to a safely represented household capability through a
> simulated Home Assistant adapter.
>
> Initial logical resources:
>
> * living room TV
> * living room lamp
> * front door lock
>
> Initial capabilities:
>
> * TV power on/off
> * TV input selection
> * lamp on/off
> * front-door lock state read
>
> Do not register or implement door unlocking.
>
> Required distinction:
>
> requested → authorized → command issued → outcome observed
>
> "Command issued" must never be treated as proof that the physical result happened.
>
> Design: […] typed seam for current-information/web requests such as "when is the UFC fight today?"
>
> No live hardware. No credentials. No deployment. No vendor-specific modules in the GUPPI reasoning layer. No
> runtime-kernel change without owner approval.

## Change log

- 2026-10-09, draft 5, amended after independent review of PR #8: adds the Wi-Fi-failure and deliberate-disruption
  resilience requirement (section 4) and clarifies that adoption happens only through the owner's explicit approval and
  merge of PR #8. Not adopted.
- 2026-10-09, draft 5 (E labeled as drafted with ChatGPT and relayed as the authorized Everyday 0.1 scope): corrects the attribution of V1–V8 and D1–D7 (drafted with ChatGPT, owner-approved only on
  adoption); keeps engineering proposals non-binding until individually approved; leaves the ownership model open;
  states the surveillance limit; adds an executive summary. Not adopted.
- 2026-10-08, draft 4: incorporates the owner's provisional decisions D1–D7, separates owner requirements from
  engineering proposals, and quotes the owner's words. Not adopted.
