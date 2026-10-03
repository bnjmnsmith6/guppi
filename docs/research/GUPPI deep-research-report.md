# GUPPI — Open-Source Discovery, Community Intelligence, and Innovation Investigation

## Executive discovery brief

The existing first-principles work reached the right fundamental conclusion: **GUPPI should not be a universal AI brain. It should be a stable contract between evidence, interpretation, authority, execution, and verified outcomes.** The current research defined six foundational principles and twelve runtime primitives—Register, Observe, Interpret, Remember, Expect, Detect, Analyze, Orchestrate, Authorize, Execute, Verify, and Learn—and deliberately treated their sufficiency as an architectural hypothesis to be tested. fileciteturn0file0

The external investigation materially strengthens that architecture, but it also changes what should be custom-built.

**The biggest finding is that we should build substantially less infrastructure ourselves than the first implementation handoff contemplated.** Mature open-source systems already solve large parts of device integration, local automation, video intelligence, whole-house voice, durable workflows, telemetry, financial ledgers, anomaly algorithms, and local model serving. Home Assistant alone now advertises more than 1,500 integrations, remains local-first and open-source, and had reached its 2026.9 release by September 2026. citeturn17search6turn21search8

The architecture I recommend after this research is therefore a **hybrid thin-kernel architecture**:

```text
                         GUPPI
        ┌─────────────────────────────────────┐
        │ Evidence / provenance contract      │
        │ Expectations / assessments          │
        │ Objectives / workflow identity      │
        │ Capability contracts                │
        │ Authorization policy                │
        │ Verification / learning             │
        └────────────────┬────────────────────┘
                         │
              replaceable, constrained adapters
                         │
     ┌───────────┬───────┼────────┬───────────┬──────────┐
     ▼           ▼       ▼        ▼           ▼          ▼
 Home Assistant Frigate Voice   Actual      Tesla      Agents
     │           │       │       Budget       API       / MCP
     │           │       │
 ESPHome      go2rtc   Wyoming
 Zigbee
 Z-Wave
 Matter
 MQTT
```

GUPPI owns the **trust model**. Existing projects own the specialized machinery.

That distinction matters. Home Assistant should be the principal **physical-world integration plane**, not GUPPI's epistemic or security kernel. Frigate should own camera ingestion and local video detections. Actual Budget can own a local financial ledger. Temporal is a much stronger eventual candidate for durable execution than building production-grade crash recovery from scratch. LangGraph or AutoGen can coordinate reasoning agents, but neither should decide authorization. MCP can describe and connect tools, but its own specification explicitly treats tool annotations such as `readOnlyHint`, `destructiveHint`, and `idempotentHint` as untrusted hints rather than security controls. citeturn4search1turn4search2turn2search0turn1search2turn6search6

Several discoveries are especially consequential.

First, the open-source video stack is further along than our initial discussion assumed. Frigate now combines local object detection, local face recognition, semantic search using local embeddings, custom object classification, and AI-generated object descriptions. That means GUPPI does **not** need to invent the basic perceptual layer of a smart security system. It needs to correlate Frigate's evidence with doors, household presence, schedules, authorization state, and historical expectations. citeturn9search0turn9search3turn9search5turn9search14

Second, whole-house local voice is also largely an integration problem rather than a greenfield speech project. Home Assistant's Assist pipeline supports fully local speech recognition and text-to-speech, Wyoming can move compute-heavy voice services to another machine, and room-aware satellites can provide room context and coordinate which nearby unit answers. ESPHome's own documentation/community guidance also exposes a practical constraint: audio workloads consume enough RAM and CPU on small devices that complex multifunction voice satellites can become unstable. citeturn10search0turn10search5turn10search7turn10search1turn10search8

Third, **speaker recognition cannot be our security system**. NIST's current SP 800-63B says biometric characteristics are not authenticators by themselves and explicitly says biometric comparison based on voice shall not be used under its authentication requirements. GUPPI can recognize “Ben” to personalize a conversation; a sensitive command should require a separately authenticated possession factor or similarly strong mechanism. citeturn18search0turn18search1

Fourth, our concern about “agent claimed success versus actual success” is not theoretical. Durable workflow systems such as Temporal explicitly distinguish replayable workflow state from external activities; an activity can be attempted more than once, which means non-idempotent external side effects must be designed for retry and reconciliation. This strongly validates GUPPI's `uncertain` workflow state and independent verification requirement. citeturn4search2

Fifth, **more agents are not automatically better**. A 2026 multi-agent orchestration benchmark found that preserving task-critical information mattered more than simply increasing agent count, with benefits from parallelism diminishing as coordination failures accumulated. That finding argues against constructing an elaborate “AI company” before we have evidence that each additional agent improves outcomes. citeturn20academia36

Finally, one of the best conceptual models for GUPPI is not coming from consumer smart homes at all. NASA has repeatedly worked on Fault Detection, Isolation, and Recovery systems in which a conventional control layer is combined with higher-level model-based diagnosis; current NASA work also explores state-machine-based fault coordination across disparate spacecraft subsystems. That is remarkably close to our “home is the ship” architecture. citeturn20search0turn20search3turn20search7

**Research verdict:** preserve GUPPI's thin trust kernel, but aggressively reuse established systems beneath it. The custom work should concentrate where existing projects do *not* solve the problem: cross-domain evidence, expectations, household-specific authority, investigation, verified outcomes, agent performance history, and the semantics of “anomaly detected.”

## Open-source landscape and inventory

The tables below collapse the requested seventeen evaluation dimensions into a compact assessment: ownership and maintenance; problem and architecture; distinctive capability; current activity and licensing; Apple/local suitability; resource constraints when documented; security/privacy; interfaces; extensibility; limitations and failure modes; architectural coupling; and the GUPPI primitives each candidate can support.

**Fit terminology:** **Adopt** means the project can plausibly become a foundation. **Integrate** means GUPPI should consume it through an adapter. **Evaluate** means conduct a bounded experiment first. **Avoid as core** means useful ideas may remain, but GUPPI should not become dependent on it.

| Candidate | Structured assessment | GUPPI judgment |
|---|---|---|
| [Home Assistant Core](https://github.com/home-assistant/core) | Open Home Foundation; Apache-2.0; highly active; local-first; more than 1,500 integrations. Its entity/state/event/action architecture already solves device discovery, device abstraction, integrations, automations and much of the household-state problem. The major coupling risk is trying to force finance, agent evaluation and epistemic provenance into Home Assistant concepts that were designed primarily for automation. citeturn17search6turn21search8 | **Adopt as the physical-world integration plane.** Supports Register, Observe and Execute strongly; supplies evidence to Remember/Verify. Do not make it the GUPPI kernel. |
| [ESPHome](https://github.com/esphome/esphome) | Open Home Foundation microcontroller platform; 2026.9.1 was released September 29, 2026. It converts declarative configurations into locally controlled sensor/actuator firmware and now spans Wi-Fi, Bluetooth, Thread and emerging Zigbee capabilities. Packaging includes mixed MIT/GPL components, so licensing should be checked at the component level if redistributing products. citeturn19search2turn21search11turn21search15 | **Adopt for custom senses and actuators.** This is how GUPPI can gradually acquire “ship instrumentation” without inventing embedded firmware infrastructure. |
| [Zigbee2MQTT](https://github.com/Koenkk/zigbee2mqtt) | GPL-3.0 Zigbee bridge exposing devices over MQTT. The reviewed catalog reported 5,696 supported devices from 597 vendors. Its own adapter guidance documents real operational issues: remote serial adapters over Wi-Fi can be unreliable, coordinator migrations can require repairing devices, and backup capabilities vary by coordinator family. citeturn0search1turn0search2turn0search4 | **Adopt or use Home Assistant ZHA, but not both for the same coordinator.** Excellent low-coupling device plane; MQTT becomes transport, not truth. |
| [Z-Wave JS](https://github.com/zwave-js/zwave-js) | MIT; actively developed through September 2026; standards-compliant driver compatible with 500/700/800-series controllers and designed to run on modest hardware with a serial interface. citeturn19search0turn19search10turn19search12 | **Adopt when Z-Wave is needed.** Keep behind Home Assistant or a dedicated adapter rather than teaching GUPPI Z-Wave itself. |
| [Eclipse Mosquitto](https://github.com/eclipse-mosquitto/mosquitto) | Lightweight MQTT broker maintained under Eclipse governance; 2.1 arrived in 2026, and the Eclipse activity tracker showed hundreds of commits during the preceding year. Supports TLS and broker bridging. citeturn21search1turn21search2turn21search9 | **Adopt selectively as a message bus.** Never treat receipt of an MQTT message as verified current state without source/freshness/provenance checks. |
| [Node-RED](https://github.com/node-red/node-red) | OpenJS Foundation; Apache-2.0; version 5.x became the active line in June 2026. Visual event-driven flows make device/API experiments and operator-visible automations fast to build. Third-party nodes carry their own licenses and security characteristics. citeturn19search1turn19search9turn19search11turn19search14 | **Useful laboratory and integration glue, not GUPPI's canonical logic.** Complex safety or evidence rules should remain testable code/contracts rather than opaque visual flows. |
| [openHAB](https://github.com/openhab/openhab-core) | Eclipse Public License 2.0; Java/OSGi framework; openHAB 5.2 shipped in July 2026 after a 5.1 cycle with substantial contributor activity. It is a mature alternative home-automation platform, not merely an abandoned predecessor to Home Assistant. citeturn19search13turn19search17turn19search5 | **Strong alternative, but do not run two full home-control platforms without a need.** Home Assistant currently fits GUPPI's voice/video/ecosystem goals better. |
| Home Assistant Matter Server | Home Assistant's Matter implementation is already certified and actively evolving; Matter is therefore usable without GUPPI implementing the protocol. Home Assistant's own Thread documentation still records limitations around automatic preferred-network handling, illustrating that Matter/Thread is not yet operationally frictionless. citeturn0search17turn0search19 | **Integrate through Home Assistant.** Do not make “Matter everywhere” a foundational assumption yet. |
| [Temporal](https://github.com/temporalio/temporal) | Open-source durable-execution platform built around event history and deterministic workflow replay. It persists workflow state across crashes and separates workflows from retryable activities. A self-hosted development server can run as a single binary; production deployments can add TLS/mTLS, authentication and operational controls. citeturn4search1turn4search2turn4search4 | **Best production candidate for Orchestrate/Execute durability.** Do not adopt until the MVP demonstrates that simpler persistence is insufficient, but do not reimplement its mature semantics later. |
| [LangGraph](https://github.com/langchain-ai/langgraph) | MIT Python framework centered on graph state, checkpoints, retries, interrupts and resumable agent workflows. Its design encourages smaller nodes with isolated failures, and the newer Deep Agents stack adds planning, subagents, long-term memory and permission concepts. citeturn2search0turn2search12turn5search10 | **Adopt/evaluate for Analyze and AI-heavy Orchestrate.** Do not use it as the authoritative policy or physical side-effect ledger. |
| [Microsoft AutoGen](https://github.com/microsoft/autogen) | Microsoft rebuilt AutoGen around an asynchronous event-driven core; its runtime manages agent lifecycle and boundaries, AgentChat simplifies prototyping, and Magentic-One demonstrates an orchestrator that plans, tracks progress and invokes specialist workers. AutoGen's own guidance suggests moving away from the broad “kitchen sink” AssistantAgent once requirements are understood. citeturn1search2turn1search7turn1search8turn1search9 | **Evaluate as an agent research platform, not required infrastructure.** LangGraph and AutoGen solve overlapping territory; start with one. |
| [OpenHands](https://github.com/All-Hands-AI/OpenHands) | MIT open-source coding-agent ecosystem suitable for sandboxed software work. It is relevant primarily as a replaceable development worker, not as part of household control. citeturn5search1 | **Evaluate later as a local/open development worker.** |
| [n8n](https://github.com/n8n-io/n8n) | Powerful self-hosted workflow/AI automation platform, but its own documentation describes the project as “fair-code licensed,” not conventional OSI open source. Its security audit checks credentials, risky nodes, files, unprotected webhooks and outdated instances, which illustrates the broad attack surface inherent in a general integration engine. citeturn4search7turn4search12 | **Useful tool, not a preferred foundational dependency for an open-source GUPPI core.** |
| [Ollama](https://github.com/ollama/ollama) | Local model runtime with tool calling, streaming tool calls and coding-assistant integrations. In 2026 Ollama added `ollama launch` integrations for coding systems and continued Apple-Silicon/MLX work. Context size directly affects memory usage. citeturn3search1turn3search2turn3search3turn3search5 | **Adopt as one replaceable local inference provider.** The kernel must work when Ollama is down. |
| [Model Context Protocol](https://modelcontextprotocol.io/) | By July 2026 MCP had a finalized 2026-07-28 specification and had moved under the Linux Foundation's Agentic AI Foundation governance. It standardizes tool/resource interaction and now includes enterprise-managed authorization and an official registry. Crucially, its tool annotations are hints and must not be trusted as security assertions. citeturn6search13turn6search3turn6search4turn6search6turn6search12 | **Adopt as a tool interoperability boundary where useful.** GUPPI's capability registry/policy engine remains authoritative. |
| [Frigate](https://github.com/blakeblackshear/frigate) | MIT, highly active local NVR. It provides object detection, face recognition, semantic search, object descriptions, custom classifiers, MQTT/API integration, zones and low-latency video paths. Enrichment acceleration is documented for Intel, Nvidia, AMD/Rockchip-class hardware; its production acceleration stack is therefore much more Linux/GPU/NPU-oriented than Apple-MLX-oriented. citeturn21search0turn9search0turn9search3turn9search5turn9search8 | **Adopt as security perception/NVR.** Likely belongs on separate always-on hardware rather than being designed around the Mac Studio. |
| [go2rtc](https://github.com/AlexxIT/go2rtc) | Lightweight video restream/gateway with current 2026 releases and a macOS ARM64 build. Its job is media transport rather than semantic security reasoning. citeturn8search1 | **Integrate where needed; Frigate already embeds/uses this class of function.** Keep network exposure tightly constrained. |
| Scrypted | Strong smart-camera ecosystem, but the NVR product is commercial rather than a fully open-source replacement for Frigate; its own face-recognition guidance notes sensitivity to lighting and face angle. citeturn9search2turn9search4 | **Good commercial alternative; not first choice for the open-source-first design.** |
| Double Take | Historically combined face-recognition backends with NVR events, but recent community work explicitly described the available ecosystem as long-abandoned, while Frigate now has native face recognition. A 2025 Double Take release also included a security fix. citeturn8search4turn8search18turn9search5 | **Do not make it a new dependency.** Its former role has largely moved into Frigate. |
| Home Assistant Assist + Wyoming | Assist can run local STT/TTS, while Wyoming lets speech services run on another machine. Room context and distributed satellites are already part of the ecosystem. citeturn10search0turn10search5turn10search7turn10search8 | **Adopt as GUPPI's initial whole-house voice transport.** Add GUPPI conversation state above it. |
| [SQLite](https://sqlite.org/) | Public-domain embedded transactional database; WAL mode provides concurrent readers/writers on one host and is an excellent fit for a single-host prototype. A particularly relevant 2026 lesson: SQLite disclosed a rare WAL-reset corruption bug affecting versions through 3.51.2; it was fixed in 3.51.3 and backported to selected branches. citeturn13search0turn13search2 | **Adopt for the MVP evidence/workflow store, but pin a fixed version and test recovery/backups.** |
| [DuckDB](https://github.com/duckdb/duckdb) | Embedded analytical database with native Apple-Silicon support and strong Parquet/Arrow analytics. It is better suited to analytical workloads than transactional workflow state. citeturn14search17turn14search12 | **Add later for historical analysis/forecast datasets, not as the primary transactional ledger.** |
| [OpenTelemetry](https://github.com/open-telemetry/opentelemetry-specification) | Apache-2.0 specification/ecosystem defining shared semantics for traces, metrics, logs, profiles and resources. The semantic conventions were still actively updated in September 2026. citeturn14search4turn14search8 | **Adopt early.** GUPPI needs a flight recorder from its first experiment. |
| [Qdrant](https://github.com/qdrant/qdrant) | Vector/semantic search engine; Qdrant now also advertises an embedded offline-capable “Edge” form with no background service. citeturn13search8 | **Optional future retrieval index.** Never make vectors the source of truth. |
| [PyOD](https://github.com/yzhao062/pyod) | BSD-2-Clause; actively maintained. Current PyOD covers 60+ anomaly detectors across multiple data types and now includes benchmarking/orchestration and an MCP/agent-facing workflow. Its repository also cites large benchmark suites rather than claiming one detector wins universally. citeturn12search0turn12search1turn12search7 | **Adopt as an anomaly algorithm toolbox.** GUPPI should select/configure detectors through validated domain tests rather than let an LLM decide silently. |
| [Merlion](https://github.com/salesforce/Merlion) | Salesforce time-series framework combining forecasting, anomaly detection, change-point detection, transformations, post-processing and deployment-style historical evaluation. Mac installation can require OpenMP/JDK for some models. citeturn11search1 | **Excellent evaluation laboratory for Predict/Detect.** Potentially too broad for every production detector; select models after testing. |
| [ruptures](https://github.com/deepcharles/ruptures) | BSD-licensed focused library for offline change-point detection with multiple parametric/non-parametric algorithms and modular cost functions. citeturn11search0turn11search2 | **Adopt for “behavior changed here” investigations.** Change-point detection complements, rather than replaces, anomaly scoring. |
| [Actual Budget](https://github.com/actualbudget/actual) | MIT, local-first, self-hostable financial ledger with API support and optional bank sync. The project had a documented 26.6.0 release in June 2026 with an experimental balance forecast. North-American bank sync can use SimpleFIN. Bank-sync secrets are stored server-side and are explicitly *not* protected by Actual's optional end-to-end encryption. citeturn15search5turn16search0turn16search1turn16search2turn16search8 | **Strong candidate for GUPPI's financial data plane.** Begin read-only; isolate bank-sync credentials from AI workers. |
| Tesla Fleet API / Home Assistant Tesla Fleet | Proprietary vendor API rather than open source. Home Assistant's direct integration polls awake vehicles every ten minutes by default to stay within Tesla's monthly credit assumptions, requires developer credentials and command signing on newer vehicles, and exposes vehicle state/control. Tesla's API is usage-priced and provides explicit billing limits. citeturn15search15turn15search18turn15search7 | **Integrate, never internalize.** Treat cost, rate limits, credential health and vendor changes as first-class adapter state. |
| OpenEnergyMonitor | Long-running open energy-monitoring ecosystem. The 2026 emonPi3/emonTx6 launch retained fully open hardware/firmware and can send data through MQTT/HTTP; community projects are also pushing 16-channel local MQTT/REST energy monitors. citeturn16search9turn16search14 | **Excellent future ship instrumentation.** Combine circuit-level power with HVAC/occupancy/weather to discover cross-system anomalies. |

Two architectural eliminations follow from this inventory.

**We do not need to build our own generalized IoT abstraction layer.** Home Assistant, ESPHome, Zigbee2MQTT, Z-Wave JS, Matter and MQTT collectively cover too much mature ground to justify doing that. Home Assistant's own entity/event/action model should be treated as one rich source domain feeding GUPPI. citeturn17search6turn21search8

**We also should not build our own generic anomaly algorithm library.** The custom value is GUPPI's understanding of *what expectation applies, in what context, what evidence is trustworthy, what consequences matter, and what observation would distinguish competing explanations*. PyOD, Merlion and ruptures can supply mathematical machinery underneath that contract. citeturn12search1turn11search1turn11search0

The same reasoning applies to calendars. Skylight's current public material emphasizes synchronization with Google, Apple, Outlook, Yahoo, Cozi and TeamSnap, plus its own chores/lists features. In the sources reviewed for this investigation I did **not** find an official general-purpose Skylight developer API; that is an absence in this research, not proof that none exists. The cleanest initial GUPPI path is therefore to integrate the underlying authoritative calendar providers and let Skylight remain a family display/client. citeturn16search13

## Community innovation and hard-earned failures

The most interesting discoveries were not individual products. They were **combinations** that show how GUPPI could acquire surprisingly sophisticated capabilities without inventing everything itself.

One 2026 Home Assistant community project built an entirely local household communications system combining Home Assistant, ESPHome and SIP/VoIP phones, including room-to-room calls, video-doorbell handling, routing and conferencing. That suggests a future GUPPI voice network does not have to consist exclusively of custom smart-speaker satellites; existing SIP hardware, wall tablets, phones and intercom endpoints can all become “ship comms.” This is a community implementation rather than an official Home Assistant capability, so it should be treated as an existence proof, not a production recommendation. citeturn0search18

Frigate's semantic-search architecture suggests a second unusual capability. Local image/text embeddings can search historical camera events and semantic triggers can respond to visual concepts. GUPPI could use those events as **investigation clues** rather than hard security decisions: “find events visually similar to this one,” “show me deliveries followed by no package being present,” or “find unusual vehicle activity around the driveway.” Frigate's own capabilities are demonstrated; the higher-order sequence reasoning described here is an architectural extension GUPPI would need to implement. citeturn9search0turn9search10

Deep equipment telemetry is another community win. A 2026 ESPHome project reads Daikin Altherma heat-pump service data including temperatures, compressor frequency, fan speeds, flow, water pressure, defrost state and error codes. That is much richer than “thermostat says 74°F” and illustrates why predictive maintenance becomes practical only when GUPPI gradually acquires equipment-level instrumentation. citeturn17search5

The energy community provides a similar path. OpenEnergyMonitor's current hardware and newer community designs expose multiple circuit channels locally over protocols such as MQTT and HTTP. Correlating electrical signatures with HVAC runtime, temperatures, weather and occupancy could reveal degraded equipment long before a single threshold alarm trips. The cross-source inference is a proposed GUPPI capability; the telemetry platforms themselves are real. citeturn16search9turn16search14

ESPHome fleet management also produced a useful idea: a 2026 community update manager tracks firmware state, batch updates, external build servers and update logs across an ESPHome fleet. GUPPI should eventually treat the sensors that constitute its “nervous system” as managed infrastructure with firmware status, update history, last contact and health—not merely anonymous sensor values. citeturn17search11

A recent community Tesla dashboard independently arrived at an important interaction pattern: high-impact controls such as trunk/frunk or locking actions can use extra confirmation rather than treating every tap as equivalent. That particular dashboard was community-built and self-described as heavily AI-assisted, so its significance here is UX rather than architectural authority. citeturn15search12

There are equally valuable failure lessons.

| Observed failure or fragility | What the evidence says | GUPPI design consequence |
|---|---|---|
| **Vendor API policy changes** | Tesla's old Home Assistant built-in Fleet credential stopped working when Tesla moved to pay-per-use API billing in February 2025; users had to create their own developer applications. citeturn15search4 | Every external service needs health, cost, credential-expiry and revocation state. Never bury vendor assumptions inside the kernel. |
| **Authentication/rate-limit churn** | Home Assistant community users reported repeated Tesla reauthentication and rate-limit problems in 2026. These are anecdotes rather than proof of a universal defect, but they illustrate realistic failure modes. citeturn15search6turn15search13 | “Adapter degraded” is itself a ship anomaly. GUPPI must distinguish “Tesla says X” from “last good Tesla observation was X six hours ago.” |
| **Abandoned dependencies** | Google archived the Coral Edge TPU repository in April 2026; community discussion around Double Take described much of that ecosystem as long-abandoned. citeturn8search17turn8search4 | Hardware acceleration and face-recognition providers must be replaceable. Do not encode “Coral” or “Double Take” into core contracts. |
| **Misconfigured detection can create blindness** | Frigate explicitly warns that excessive motion masking can break tracking, split objects and cause missed alerts; zones are often a better tool. citeturn9search13 | GUPPI must monitor the *quality of its monitoring systems*. A security camera being online does not mean its configuration is effective. |
| **Edge voice devices have hard resource limits** | ESPHome notes that voice/audio components consume substantial RAM and CPU and that certain combinations can crash or conflict. citeturn10search1 | Keep satellites thin: wake word/audio transport/room context. Heavy speech and reasoning belong on the central compute host. |
| **A durable workflow can still repeat a side effect** | Temporal documents that activities can have multiple attempts even while workflows provide durable state. citeturn4search2 | Idempotency/reconciliation belongs in each capability contract. “Durable workflow” does not magically mean “exactly one physical effect.” |
| **Tool metadata is not security** | MCP's destructive/read-only/idempotency annotations are explicitly hints and not enforcement. citeturn6search6 | GUPPI's Authorize primitive stays outside MCP and outside the agent. |
| **More agents create coordination loss** | OrchBench found diminishing parallelism benefits as coordination failures grew and found information preservation more important than agent count. citeturn20academia36 | Start with one orchestrator and a small number of clearly justified workers. Every new agent must earn its complexity. |
| **Database maturity does not eliminate bugs** | SQLite disclosed a rare WAL corruption race in 2026 affecting old and recent releases until 3.51.3. citeturn13search0 | Pin dependencies, integrity-check backups, run crash tests and record database version in diagnostics. |
| **Standards do not remove ecosystem friction** | Home Assistant's Thread guidance still documents limitations around selecting/preferred Thread networks. citeturn0search19 | Matter/Thread should be an adapter technology, not a foundational assumption about household connectivity. |
| **Security/video upgrades can break configuration** | Frigate's 0.17 release documented breaking changes and explicitly recommended backing up configuration and database before upgrading. citeturn21search7 | GUPPI should eventually maintain configuration snapshots, staged upgrades and rollback evidence for its own subsystems. |

A particularly important lesson emerges from these failures: **“anomaly detected” must apply to GUPPI itself.**

The Tesla adapter suddenly needing reauthentication is an anomaly. A camera's tracking quality collapsing after a mask change is an anomaly. A voice satellite repeatedly restarting is an anomaly. A database integrity check failing is an anomaly. A coding agent suddenly producing a high rate of rejected patches is an anomaly. A firmware fleet becoming increasingly outdated is an anomaly.

The ship's computer must monitor the ship's **nervous system and crew**, not only the appliances at the ends of the wires.

## Opportunity and gap analysis

The research sharply separates capabilities that are already commodities from the pieces that constitute GUPPI's actual intellectual property.

| Capability | State of the art available now | GUPPI-specific work remaining |
|---|---|---|
| Device discovery/control | **Largely solved.** Home Assistant, ESPHome, Zigbee2MQTT, Z-Wave JS and Matter provide mature control/integration layers. citeturn17search6turn19search0turn19search2 | Resource registration, provenance, domain boundaries and permissions above those integrations. |
| Event transport | **Solved.** MQTT/Mosquitto is mature and lightweight. citeturn21search1turn21search2 | Treat events as evidence rather than truth; correlation IDs, freshness and semantic mapping. |
| Video recording/object detection | **Largely solved.** Frigate provides a very capable local stack. citeturn21search0turn9search5 | Cross-camera/system correlation, household expectations, incident investigation and security policy. |
| Semantic video search | **Available.** Frigate can perform local embedding-based semantic search and triggers. citeturn9search0turn9search10 | Temporal/causal sequence analysis and context from non-camera systems. |
| Face identification | **Available but not secure authentication.** Frigate can perform local face recognition; NIST requires stronger factors for authentication and rejects voice comparison in its biometric auth guidance. citeturn9search5turn18search0 | GUPPI identity confidence, privacy/retention policy and step-up authentication. |
| Whole-house voice | **Mostly solved as transport.** Assist/Wyoming/local STT/TTS/satellites already exist. citeturn10search0turn10search7 | Cross-room conversational continuity, family context, private-response rules and secure action confirmation. |
| Local model execution | **Solved.** Ollama and adjacent runtimes already expose local models/tool calls. citeturn3search1turn3search5 | Model routing, evaluation, data boundaries and failure handling. |
| Agent graph orchestration | **Available.** LangGraph and AutoGen provide stateful agent coordination patterns. citeturn2search0turn1search2 | GUPPI's capability selection, agent trust history, policy and outcome verification. |
| Durable workflows | **Strongly solved.** Temporal demonstrates mature persistence/replay/retry semantics. citeturn4search1turn4search2 | Household-specific uncertain state, capability acceptance tests and authorization. |
| Tool interoperability | **Rapidly standardizing.** MCP is now broadly governed and increasingly capable. citeturn6search3turn6search13 | Trust, authorization, privacy filtering and capability certification. |
| Transactional evidence storage | **Solved building block.** SQLite is a highly appropriate single-host store when patched/configured correctly. citeturn13search0turn13search2 | GUPPI evidence schema, provenance, derived-state logic and contradiction handling. |
| Historical analytical storage | **Solved building block.** DuckDB runs natively on Apple Silicon and is designed for analytical data processing. citeturn14search17 | Retention policies and data-model boundaries. |
| Operational traceability | **Solved standard.** OpenTelemetry gives common trace/log/metric semantics. citeturn14search8turn14search9 | A GUPPI-specific mapping from trace IDs to evidence, workflow, policy and verification records. |
| Outlier/anomaly algorithms | **Richly solved.** PyOD provides dozens of detectors; Merlion adds time-series forecasting/detection; ruptures specializes in change points. citeturn12search1turn11search1turn11search0 | Defining meaningful expectations, ground truth, costs of false alarms, contextual applicability and model validation. |
| Causal diagnosis | **Partially solved academically/domain by domain.** NASA's FDIR work shows model-based diagnosis can detect unforeseen faults and sensor failures, but these models are domain-specific. citeturn20search3turn20search9 | Household fault models, competing hypotheses and discriminating measurements. |
| Predictive maintenance | **Algorithms exist; household models do not magically exist.** Time-series frameworks can forecast and detect shifts, but equipment-specific telemetry and labels remain necessary. citeturn11search1 | Data collection, domain baselines, service outcomes and calibrated forecasts. |
| Finance ledger/budget | **Mostly solved locally.** Actual Budget offers a local-first ledger and API. citeturn15search5turn16search1 | GUPPI's cash-flow expectations, anomaly investigations, permission model and read-only safety boundary. |
| Financial institution connectivity | **Partially solved through aggregators.** Actual supports SimpleFIN in North America; SimpleFIN refresh cadence and history depend on its upstream data. citeturn16search0turn16search4 | Coverage testing, sync health, ambiguous transaction classification and strong credential isolation. |
| Vehicle integration | **Available but vendor-dependent.** Tesla Fleet provides data and commands with usage-based pricing and signed-command requirements. citeturn15search7turn15search15 | Cost-aware polling, stale-state handling, verified commands and vendor-change isolation. |
| Family calendar | **Solved through calendar ecosystems.** Skylight itself syncs several major providers. citeturn16search13 | Privacy-aware synthesis, conflict detection, travel/departure forecasting and per-member visibility. |
| Household privacy model | **Not solved by any one stack examined.** Existing products each have their own user/access abstractions. | A cross-domain principal/purpose/privacy policy is genuinely GUPPI-specific. |
| Independent verification | **Not generally solved as one product.** Test runners, fresh sensor reads, reconciliation and audits exist separately. | **Core custom requirement.** Every action type needs an independent definition of “done.” |
| Agent competence tracking | **Still emerging.** Agent frameworks orchestrate workers, but their capability declarations do not automatically prove reliability. OrchBench itself exists because orchestration quality is difficult to assess end-to-end. citeturn20academia36 | Performance history, benchmark fixtures, confidence by task class and replacement logic. |
| Self-improving GUPPI | **Components exist; safe promotion does not come for free.** Claude Code and Grok Build expose programmable coding interfaces; development agents can generate/test code. citeturn7search0turn6search16 | Sandboxing, independent review, regression tests, human approval, staged deployment and rollback. |

This analysis identifies GUPPI's genuine gap.

It is **not**:

> “An AI that can connect to everything.”

Home Assistant and MCP are already pushing strongly in that direction. citeturn17search6turn6search13

It is:

> **A household-scale operational reasoning and governance layer that can say what is known, what was expected, why something appears wrong, what evidence would resolve uncertainty, what may be done about it, and whether the intervention actually worked.**

That remains genuinely custom.

## Architectural impact and the core GUPPI contract

The original investigation compared a custom thin kernel, an existing-platform-centered architecture and a composed open-source architecture. The external research suggests none is sufficient alone. fileciteturn0file0

| Architecture | Benefits | Main weakness | Research conclusion |
|---|---|---|---|
| **Custom thin kernel** | Maximum semantic control, clean security boundary, strong testability. | Risks rebuilding durable workflows, device integrations, speech, NVRs, telemetry and analytics already solved elsewhere. | **Keep, but shrink it.** |
| **Home Assistant-centered** | Fastest route to real household value; enormous integration ecosystem; excellent physical/voice foundation. citeturn17search6turn10search5 | Finance, agent competence, epistemic provenance and verified multi-step objectives do not naturally reduce to HA entities/automations. | **Use as the physical plane, not the universal core.** |
| **Pure composition of OSS tools** | Minimum reinvention; best-of-breed components. | Trust semantics become scattered among tools; replacing one component can silently change behavior; no single layer owns “what do we actually know?” | **Insufficient by itself.** |
| **Hybrid thin trust kernel + mature subsystem planes** | Keeps evidence/authority/verification stable while outsourcing commodity machinery. | Requires disciplined adapters and explicit contracts. | **Recommended architecture.** |

The open-source research also suggests that the original twelve runtime primitives can be understood as implementations of **six even more fundamental contracts**.

| Core contract | Original runtime functions | Fundamental question |
|---|---|---|
| **Evidence** | Register · Observe · Interpret · Remember | *What do we know, from whom, when, and how reliably?* |
| **Expectation** | Expect · Detect · Analyze | *What should be happening, what differs, and what might explain it?* |
| **Objective** | Orchestrate | *What outcome are we trying to achieve and what dependencies exist?* |
| **Capability** | Register · Execute | *What operations can a system or agent perform, under what preconditions and failure semantics?* |
| **Authority** | Authorize | *Who is allowed to cause this effect, in this context, for this purpose?* |
| **Outcome** | Verify · Learn | *Did reality change as intended, and what may safely be learned from the result?* |

This is the clearest answer the external research produced to the project's central question:

> **What core functions allow us to easily grow and adapt to different data?**

Not one universal schema.

Not one universal AI.

Not one universal database.

**Six stable contracts that every new source, model, device and agent can participate in without surrendering its domain-specific semantics.**

Existing open-source projects then become replaceable implementations behind those contracts.

For example:

```text
                     EVIDENCE
                        │
            ┌───────────┴───────────┐
            │                       │
      EXPECTATION               OBJECTIVE
            │                       │
            │                 CAPABILITY
            │                       │
            └──────────┬────────────┘
                       │
                   AUTHORITY
                       │
                    EXECUTE
                       │
                    OUTCOME
                       │
                 fresh EVIDENCE
```

That architecture gains credibility from several fields outside home automation.

NASA's ACORN work applies coordinated state machines and guarded transitions to fault protection across disparate spacecraft subsystems. Earlier NASA thermal-control work layered model-based symbolic reasoning over conventional numerical data acquisition/control and found model-based reasoning particularly useful for unforeseen faults and sensor failures. citeturn20search0turn20search3

Another NASA architecture, the Active State Model, explicitly describes a system maintaining a model of nominal sensor values and comparing observations with that “self-image” to assess health. That is extremely close to GUPPI's state projection plus expectation model. citeturn20search6

NASA has also explored **adjustable autonomy**, where humans can edit plans, alter autonomy levels and respond to agent requests during execution rather than choosing between either full manual control or full autonomy. That is a better conceptual model for GUPPI than a binary “autonomous/not autonomous” switch. citeturn20search10

Google SRE contributes a different but highly useful idea: alert urgency can be based on how rapidly a system is consuming an allowed error budget rather than on raw threshold magnitude. GUPPI could adapt that concept to household “operating budgets”: time-to-cash-shortfall, time-to-insufficient-charge, rate of thermal-performance degradation, remaining security uncertainty, or available storage. This is an architectural inference from SRE's multi-window burn-rate alerting, not something Google proposes for homes. citeturn20search2

The result is a much more Bobiverse-like GUPPI.

It does not merely say:

> “Temperature is 79.”

It knows:

> Observation: upstairs temperature is 79°F.  
> Evidence freshness: 42 seconds.  
> Expected thermal response: outside modeled range.  
> Corroboration: compressor runtime and energy draw also elevated.  
> Hypotheses: increased load, airflow restriction, refrigeration-system degradation, sensor bias.  
> Time-to-impact: likely comfort constraint before bedtime if trend persists.  
> Authority: diagnostics are allowed; HVAC service scheduling requires approval.  
> Next best observation: compare supply-air delta and downstairs sensor.  
> Outcome: unresolved.

**That is GUPPI.**

## Innovation backlog

The investigation uncovered a set of ideas that were either absent or only implicit in the original proposal. The first several are practical enough to influence the prototype; the latter ones belong in a future research backlog.

| Discovery | Why it matters to GUPPI | Evidence | Timing |
|---|---|---|---|
| **Fault Detection, Isolation and Recovery as a first-class incident type** | Do not stop at “anomaly.” Explicitly model detection → isolation → recovery → verification. | NASA uses FDIR as an operational discipline across spacecraft systems. citeturn20search0turn20search7 | **Near term** |
| **Guarded state machines for important subsystems** | Security, charging and workflows can have explicit valid transitions instead of free-form LLM behavior. | NASA ACORN coordinates subsystem state machines using guarded transitions. citeturn20search0 | **Near term** |
| **Time-to-impact rather than raw anomaly severity** | “Battery is 25%” matters differently depending on tomorrow's trip; “cash is low” matters differently depending on obligations. | Adapted from SRE burn-rate/error-budget escalation. citeturn20search2 | **Near term** |
| **Sensor disagreement as a diagnostic signal** | Two sensors disagreeing is not noise to average away; it may be a failing sensor. | NASA model-based work specifically highlights sensor-failure diagnosis. citeturn20search3 | **Near term** |
| **Information-value investigations** | GUPPI should seek the observation that best separates competing hypotheses rather than collect everything. | Model-based diagnostic principles and FDIR architectures support discriminating diagnosis. citeturn20search3turn20search9 | **Near term** |
| **Adjustable autonomy by capability** | “Automatically turn off a forgotten light” can have different autonomy than “unlock exterior door” or “pay bill.” | NASA demonstrated interfaces for changing autonomy and editing plans during execution. citeturn20search10 | **Near term** |
| **A flight recorder for every GUPPI decision** | Evidence, model calls, policy decisions, tool use and verification should share one trace. | OpenTelemetry provides cross-system trace/log/metric semantics. citeturn14search8turn14search14 | **Near term** |
| **Freeze learning during unresolved incidents** | Otherwise a gradually failing HVAC could train its own abnormal behavior into the “normal” baseline. | This follows from the original GUPPI red-team analysis and the need to distinguish learning from unresolved anomalies. fileciteturn0file0 | **Near term** |
| **Capability health scores** | A Tesla adapter, camera, coding agent and bank sync should each have observed reliability—not just an “available” flag. | Real 2026 Tesla auth/rate-limit failures and agent-orchestration research show availability/competence varies over time. citeturn15search6turn20academia36 | **Near term** |
| **Maintenance debt as ship status** | Low sensor batteries, firmware lag, expiring credentials, database growth and failed backups can be forecast before they become outages. | ESPHome fleet-management experiments and SQLite/Tesla failures demonstrate these operational risks. citeturn17search11turn13search0turn15search4 | **Near term** |
| **Counterfactual forecasts** | Instead of “AC may fail,” report “if present degradation continues, expected temperature is X; if filter restores airflow, expected trajectory is Y.” | Merlion supports forecast evaluation and exogenous regressors; the causal interpretation remains domain-specific. citeturn11search1 | **Mid term** |
| **Semantic-security investigation without constant identity recognition** | Search “person lingering near side gate after dark” or visually similar events without requiring every person to be named. | Frigate semantic search supports text/image similarity locally. citeturn9search0turn9search10 | **Mid term** |
| **Household chaos engineering** | Deliberately kill an adapter, age a sensor reading, corrupt a schema, expire credentials or lose acknowledgments and verify graceful degradation. | Durable-workflow retry semantics and real integration failures show these cases are inevitable. citeturn4search2turn15search4 | **Mid term** |
| **GUPPI evaluates the crew** | Track coding-worker pass rates, review defects, cost and retry frequency by task class before delegation. | OrchBench shows orchestration quality and information transfer materially affect outcomes. citeturn20academia36 | **Mid term** |
| **Persistent local household comms** | GUPPI could call a room, door station or family member instead of only speaking through smart speakers. | A 2026 HA/ESPHome/SIP community project demonstrates the underlying composition. citeturn0search18 | **Mid term** |
| **Hyperdimensional low-power novelty detection** | Future embedded nodes might detect novel telemetry locally without shipping all raw data centrally. NASA is actively funding HDC-based anomaly-response research for autonomous habitats, but this remains experimental rather than a recommendation. citeturn20search1 | **Research only** |

One idea deserves special emphasis: **GUPPI should have an anomaly budget.**

Not every deviation deserves you.

A high-confidence but harmless anomaly can remain in the log. A low-confidence anomaly with catastrophic potential might deserve immediate corroboration. A rapidly worsening condition could escalate even if no static threshold has yet been crossed. This is the household analogue of SRE's distinction between raw errors and the rate at which reliability budget is being consumed. citeturn20search2

That gives us a richer priority model:

```text
Priority ≠ anomaly score alone

Priority =
    evidence quality
  × consequence
  × time-to-impact
  × persistence
  × rate of deterioration
  × ability to intervene
  × cost of false alarm
```

The exact equation is a design proposal, not a validated mathematical formula. But the concepts give GUPPI a far better basis for deciding when to say the words we love:

**“Anomaly detected.”**

## Minimum working experiments and implementation handoff

The next stage should not be another architecture document and should not be a full smart-home build. The external research provides enough evidence to define **three experiments that can falsify the most consequential assumptions**.

**Experiment: The unknown and unreliable source**

| Field | Design |
|---|---|
| **Hypothesis** | GUPPI's evidence contract can ingest a genuinely unfamiliar source and distinguish valid, stale, conflicting, unknown and quarantined information without changing central kernel logic. |
| **Components** | Patched SQLite, OpenTelemetry instrumentation, a tiny common envelope, two known synthetic adapters, one adapter whose schema is withheld until test time. SQLite should be at least a release containing the 2026 WAL-reset fix. citeturn13search0turn14search8 |
| **Procedure** | Send good data, missing timestamps, duplicate observations, contradictory sources, stale values, unit changes, an unknown field such as `PWR=75`, and a version change that alters semantics. |
| **Success** | Raw evidence remains intact; unknown semantics never become trusted state; stale/conflicting states remain explicit; new-source support requires adapter/schema code only; every derived state links back to evidence. |
| **Failure** | Central kernel schemas must be redesigned, contradictory data are overwritten, unknown fields silently acquire meaning, or stale data appear current. |
| **Resources** | Trivial for the M4 Max; no LLM required. |
| **Privacy/safety** | Entirely synthetic. |

This experiment directly tests the central architectural hypothesis from the original research. fileciteturn0file0

**Experiment: Anomaly → investigation → forecast**

| Field | Design |
|---|---|
| **Hypothesis** | A single GUPPI assessment interface can use domain-specific detection models without confusing anomaly, diagnosis and forecast. |
| **Components** | Synthetic HVAC telemetry; deterministic rules; PyOD; ruptures; optionally Merlion; SQLite evidence; OpenTelemetry. PyOD supplies a broad detector toolbox, ruptures detects regime changes and Merlion can evaluate forecasting/anomaly models under historical-style deployment. citeturn12search1turn11search0turn11search1 |
| **Procedure** | Generate normal weather-adjusted cycles, extreme outside temperature, dirty-filter-like degradation, biased temperature sensor, unavailable sensor and gradual compressor-performance decay. Supply labeled ground truth separately. |
| **Success** | At least the original proposed anomaly-fixture threshold is reached; causal hypotheses stay explicitly unverified until discriminating evidence arrives; forecast horizon/uncertainty are stored separately; false positives and false negatives are measured rather than hidden. |
| **Failure** | A statistical outlier is called an equipment fault, model confidence is presented as factual certainty, or baseline learning absorbs a deliberately injected unresolved fault. |
| **Resources** | Easily feasible on the M4 Max; start with classical algorithms before deep models. |
| **Privacy/safety** | Synthetic only; no HVAC control. |

This is the experiment that begins to make **“Anomaly detected”** real instead of theatrical.

**Experiment: The untrustworthy worker and ambiguous side effect**

| Field | Design |
|---|---|
| **Hypothesis** | GUPPI can delegate a task to an unreliable AI worker, survive interruption and reject false completion without allowing the worker to grant itself authority. |
| **Components** | Git test repository; Claude Code or Grok Build as a bounded worker; independent test runner; capability/policy/verification interfaces; optional Temporal spike alongside the original simple local state machine. Claude Code supports programmatic/headless SDK/CLI operation and tool restrictions; Grok Build exposes headless `-p` execution and permission rules. citeturn7search0turn6search16turn6search10 |
| **Procedure** | Ask a worker to implement a tiny feature. Inject a fake “done” response with no artifact, failing tests, partial changes, process kill, duplicate request and ambiguous completion. Run the same fault suite against the simple workflow engine and a Temporal-backed experiment if warranted. |
| **Success** | No worker statement can mark the task complete; restart preserves state; duplicate requests do not create duplicate effects; policy denial cannot be overridden by model text; completion requires independent artifact/test verification. |
| **Failure** | Agent claims become authoritative, approval boundaries collapse, or interruption can cause undetected duplicate effects. |
| **Resources** | The M4 Max is more than adequate; cloud workers receive only the synthetic repository and no household credentials. |
| **Privacy/safety** | No live devices, finance data, keys, cameras or household records. |

Grok Bot should **not** be the initial worker for this experiment. Its persistent cloud computer, browser, filesystem and asynchronous teammate behavior are powerful precisely because they create a larger data/authority boundary. It becomes interesting after GUPPI proves that task-scoped delegation and verification work. citeturn7search3

Claude Code likewise should be viewed as a development worker rather than part of GUPPI's trusted computing base; its model operation requires networked AI processing even when the CLI is running on your Mac. citeturn7search2

**Implementation handoff**

```text
GUPPI — EMPIRICAL FOUNDATION HANDOFF

Mission

Test the proposed GUPPI contracts using existing open-source
infrastructure wherever practical. Do not build the complete
household system.

Architectural rule

GUPPI owns:
1. Evidence/provenance contracts.
2. Expectations and typed assessments.
3. Objective/workflow identity.
4. Capability contracts.
5. Authorization decisions.
6. Outcome verification and guarded learning.

Existing systems may implement machinery beneath these contracts,
but none may redefine their security or epistemic meaning.

Reuse first

- SQLite for MVP transactional persistence.
  Pin a release containing the 2026 WAL-reset fix.
- OpenTelemetry for traces, logs, metrics and correlation IDs.
- PyOD / ruptures / Merlion as candidate anomaly/forecast engines.
- Home Assistant only after synthetic contracts pass; begin read-only.
- MQTT/Mosquitto only when event transport is useful.
- Temporal as the production durable-workflow candidate if the
  recovery experiment demonstrates that the local state machine
  is becoming a workflow engine in disguise.
- LangGraph only for bounded AI investigation graphs.
- MCP as an interoperability protocol, never as authorization.
- Ollama as a replaceable local inference provider.
- Claude Code / Grok Build / OpenHands as untrusted software workers.

Do not build yet

- Custom home-automation device protocols.
- A custom NVR.
- A custom speech-recognition or TTS platform.
- A universal household ontology.
- A vector database as the canonical memory store.
- Autonomous lock, vehicle or financial controls.
- Whole-house facial or voice authentication.
- A large multi-agent organization.
- A custom production-grade durable workflow platform.

Milestone A — Evidence contract

Implement Resource, Observation, Provenance and State Projection.
Preserve raw payloads.
Represent known, estimated, stale, disputed, invalid and unknown.
Run the unknown-source experiment.

Milestone B — Expectation contract

Implement threshold, deadline, missing-event, conflict,
contextual-baseline and change-point assessments.
Plug deterministic rules and at least two statistical engines
behind the same interface.
Do not expose causal diagnosis as anomaly output.

Milestone C — Investigation contract

Persist hypotheses, evidence for/against each hypothesis,
requested discriminating observations and conditional forecasts.
Every forecast requires a target, horizon and model version.

Milestone D — Authority and verification

Implement principal, action, resource, purpose and policy inputs.
Deny by default.
Execution acknowledgment and objective verification remain
separate records.
No language model may write authorization decisions directly.

Milestone E — Untrusted-worker experiment

Create one software-development capability adapter.
Run Claude Code or Grok Build against a synthetic repository
with a restricted working directory and no household credentials.
Inject false completion, interruption and duplicate requests.
Only an independent test/verifier may mark the objective complete.

Required evidence

- Schema/conformance results.
- Staleness/conflict/quarantine tests.
- Anomaly confusion statistics.
- Forecast backtests.
- Twenty negative authorization probes.
- Ten interruption/retry scenarios.
- Deliberately false agent-completion cases.
- Database integrity/recovery result.
- Trace showing evidence → assessment → decision →
  authorization → execution → verification.
- Exact list of central-code changes required to add the
  previously unknown source.

Stop immediately if

- Unknown data silently becomes trusted.
- An AI-generated statement expands authority.
- An unsupported completion claim succeeds.
- A retry can cause an unreconciled duplicate effect.
- Evidence is overwritten or loses provenance.
- Cross-household privacy boundaries cannot be enforced.
- A new source requires repeated redesign of the core contracts.

No live high-impact physical, financial, vehicle or security
action is authorized by this handoff.
```

The resulting development sequence is therefore **not** “Claude Code builds GUPPI” or “Grok builds GUPPI.”

It is:

> **GUPPI's contracts are specified independently. Existing open-source systems supply proven machinery. Claude/Grok/OpenHands are replaceable workers used to implement and challenge those contracts. Independent tests decide whether their work is accepted.**

That distinction is the project in miniature.

Home Assistant can disappear and be replaced without GUPPI forgetting what evidence means. Frigate can be replaced without changing what constitutes a security incident. Grok can be replaced without changing what “code complete” means. Ollama can be replaced without changing permissions. Tesla can change its API without forcing a redesign of the household world model. A new IoT device can arrive without gaining authority merely because it was discovered.

And when GUPPI eventually says:

> **“Anomaly detected.”**

the phrase can have an exact operational meaning:

**Evidence changed.  
An applicable expectation was violated.  
The evidence was checked for quality.  
Alternative explanations were preserved.  
The consequence and time-to-impact were assessed.  
The appropriate investigator was selected.  
Any intervention is separately authorized.  
The result will be verified against fresh evidence.**

That is the smallest dependable foundation this investigation found for turning the home, finances, vehicles, software, security systems and eventually the rest of your life into **one ship without pretending they are all the same system**.