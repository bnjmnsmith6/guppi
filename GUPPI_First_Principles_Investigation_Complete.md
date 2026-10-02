# GUPPI: A First-Principles Investigation into Adaptive Intelligence

**Research and systems-engineering report · October 1, 2026 · PBCA R&D Framework v2.0**

---

## Executive summary

**The central finding is that GUPPI should be built around a reliable process for maintaining and acting on an evolving understanding of reality—not around an AI model, a collection of integrations, or a universal data format.**

A temperature sensor, financial account, vehicle and software development agent do not need to share the same internal representation. They need to participate in a common process that preserves meaning, uncertainty, evidence, authority and accountability.

The proposed foundation has three distinct responsibilities:

1. **Epistemic:** What does GUPPI know, how does it know it, and what remains uncertain?
2. **Operational:** What needs to happen, which capabilities are available, and how can GUPPI establish whether the objective was achieved?
3. **Governance:** Who is permitted to know or do what, under which conditions, and how can those boundaries be enforced independently of AI?

These responsibilities interact, but they must not depend on one another so tightly that replacing an AI model, adding a device or losing network connectivity compromises the entire system.

### The proposed foundation

```mermaid
flowchart TD
    O["OBSERVE<br/>Acquire evidence and assess its quality"]
    R["REPRESENT<br/>Preserve state, meaning and provenance"]
    EV["EVALUATE<br/>Compare reality with explicit expectations"]
    D["DECIDE<br/>Investigate, plan or propose a response"]
    C["CONTROL<br/>Authorize, execute and verify outcomes"]
    L["LEARN AND RECONCILE<br/>Update expectations using verified results"]
    O --> R --> EV --> D --> C --> L
    L --> O
    C -. "Verification supplies fresh evidence" .-> O
```

*Proposed conceptual feedback loop. Authorization is a mandatory control boundary, not a decision delegated to the language model.*

This decomposition leads to several important conclusions.

- Anomaly detection, causal diagnosis and forecasting are different operations and should have different validation requirements.
- Extensibility should come from stable contracts, adapters and capability discovery—not an attempt to translate every domain into one universal ontology.
- Language models are useful for interpretation, planning and investigation, but should not be authoritative sources of permissions, physical state or successful execution.
- Memory is useful only when GUPPI can distinguish observations, estimates, hypotheses, decisions and verified outcomes.
- Essential household functions must remain operational without GUPPI, its models or its cloud connections.

**Research conclusion:** The smallest reliable foundation is a modular, evidence-driven orchestration system with explicit policy enforcement and closed-loop verification. Whether that foundation is sufficient for the full GUPPI vision remains an empirical question.

---

## 1. Research basis and confidence

The investigation uses three categories throughout:

| Label | Meaning |
|---|---|
| FACT | A stated project constraint, documented standard or verified external capability. |
| INFERENCE | A conclusion derived from evidence or an engineering constraint. |
| PROPOSAL | An architectural decision that must still be validated through implementation or testing. |
| ASSUMPTION | A material condition that has not been demonstrated. |

External research provides several useful foundations, without establishing that the overall GUPPI architecture will work.

| Research anchor | What it establishes | Implication for GUPPI |
|---|---|---|
| [CloudEvents specification](https://github.com/cloudevents/spec/blob/main/cloudevents/spec.md) | Events can share standardized contextual metadata while preserving their own payloads. | Use a common observation envelope, not a universal payload. |
| [W3C PROV-O](https://www.w3.org/TR/prov-o/) | Entities, activities, agents and their relationships provide a general foundation for provenance. | Record where evidence and conclusions originated. |
| [Home Assistant architecture](https://developers.home-assistant.io/docs/architecture_components/) | Event handling, state management and device actions can be separated. | Avoid reimplementing established home-automation capabilities. |
| [NIST SP 800-63B](https://pages.nist.gov/800-63-4/sp800-63b.html) | Biometrics are not secrets; the current guidance explicitly excludes voice biometric comparison for authentication. | Voice recognition must not authorize sensitive actions on its own. |
| [OWASP: Excessive Agency](https://genai.owasp.org/llmrisk/llm062025-excessive-agency/) | Excessive functionality, permissions and autonomy introduce risks in LLM-based systems. | Enforce permissions outside the reasoning model. |
| [Temporal workflow documentation](https://docs.temporal.io/workflow-execution) | Workflow state can be persisted and execution recovered after interruption. | Persistent orchestration can build on established techniques. |
| [Tesla Fleet API best practices](https://developer.tesla.com/docs/fleet-api/getting-started/best-practices) | Commands can time out after execution, requiring state verification; retries can have unintended effects. | API acknowledgment must not be treated as verified physical success. |

These are evidence for individual design decisions, not empirical validation of GUPPI. The latter requires a working prototype and controlled failure tests.

## 2. Fundamental principles

The investigation identifies six foundational principles. The proposed runtime operations in the File Bundle implement these principles.

### 1. Reality and knowledge are different

A reading, a database entry and an agent's statement are evidence about reality, not reality itself. GUPPI must preserve uncertainty, freshness, source identity and contradictory observations.

### 2. Generalize interfaces; preserve semantics

Shared operations enable extensibility, but a dollar amount is not a temperature and a task-completion event is not proof of a successful result. Domain-specific interpretation remains necessary.

### 3. Intelligence requires explicit expectations

An observation becomes meaningful when compared against a contextual expectation, constraint, deadline or alternative hypothesis. Unexpected behavior creates a question, not an automatic diagnosis.

### 4. Authority must be independent of intelligence

An AI model can suggest an action but cannot grant itself permission, expand a user's privileges, or bypass the controls responsible for authorizing execution.

### 5. Actions require closed-loop verification

A command sent, an agent's completion claim and an achieved objective are three separate states. A workflow is successful only when its defined acceptance conditions are satisfied.

### 6. Failure isolation is part of extensibility

New capabilities must be removable, replaceable and independently constrained. Failure in an experimental agent must not prevent established household systems from operating.

An important qualification follows: these are the smallest defensible *conceptual* principles identified in this investigation, not a mathematical proof of minimality. The prototype should test whether combining or removing any proposed runtime operation improves the system without weakening its guarantees.

## 3. Core functional primitives

**Proposal:** GUPPI needs 12 independently testable runtime operations. Some may share implementation code, but their contracts should remain distinct.

| Primitive | Inputs → Outputs | Essential invariant |
|---|---|---|
| P1. Register | Identity, schema and capability manifest → registered resource | Unknown resources receive no authority by default. |
| P2. Observe | Source and acquisition contract → raw observation | Preserve source, timestamps and acquisition errors. |
| P3. Interpret | Raw observation and versioned schema → typed observation | Never silently invent units or meanings. |
| P4. Remember | Evidence and relationships → history and reconciled state | Never erase conflicting evidence through reconciliation. |
| P5. Expect | Context, constraints and model → testable expectation | Every expectation has an applicability boundary. |
| P6. Detect | Evidence and expectation → deviation or anomaly | An anomaly is not automatically a diagnosis. |
| P7. Analyze | Evidence, hypotheses and models → investigation or forecast | Distinguish causal explanations from predictions. |
| P8. Orchestrate | Objective and available capabilities → persistent task plan | Tasks have explicit dependencies and completion criteria. |
| P9. Authorize | Principal, proposed action, context and policy → decision | Neither an agent nor a speaker label can create authority. |
| P10. Execute | Authorized action and capability → execution record | Retries must account for duplicate side effects. |
| P11. Verify | Outcome criteria and independent evidence → verdict | An acknowledgment alone cannot establish success. |
| P12. Learn | Verified outcomes and candidate changes → revised model or policy proposal | Unverified observations cannot silently change critical rules. |

These are distinct contracts rather than necessarily distinct services. For example, a small prototype may implement P5–P7 in one process while preserving their different inputs, outputs and tests.

Several apparent primitives are actually compositions: anomaly classification combines P4–P7; predictive maintenance combines P5–P7 with domain expertise; agent coordination combines P1 and P8–P11. This avoids creating a separate core service for every household feature.

## 4. Universal system model

The proposed common model contains seven conceptual entities: Resource, Observation, Relationship, Expectation, Hypothesis, Capability and Workflow.

The shared observation envelope supplies interoperability. A versioned domain payload supplies meaning. Provenance connects the two.

```json
{
  "id": "obs-example-001",
  "kind": "observation",
  "resource_id": "hvac.zone.upstairs",
  "property": "temperature",
  "value": 24.5,
  "unit": "Cel",
  "schema": "guppi.hvac.temperature.v1",
  "observed_at": "2026-10-01T18:00:00Z",
  "ingested_at": "2026-10-01T18:00:02Z",
  "source": "adapter.home.upstairs",
  "quality": "valid",
  "valid_for_seconds": 300,
  "uncertainty": null,
  "privacy": "household",
  "provenance_id": "prov-example-001"
}
```

This is an illustrative proposed contract, not an existing standard. Its outer structure can borrow from CloudEvents, while its provenance concepts can follow W3C PROV-O. The example's timestamps and temperature are synthetic.

The distinction that matters is between sharing an *envelope* and sharing a *domain model*. Financial reconciliation requires transaction status and settlement semantics; temperature analysis requires units, sampling and physical context; software tasks require dependencies, artifacts and test evidence. Forcing these into identical value fields beyond their common metadata would destroy information.

GUPPI should also preserve the difference between a historical observation and a current-state estimate. The latest recorded value may be stale, invalid or superseded without having been false when originally recorded.

## 5. Architectural relationships

```mermaid
flowchart TD
    S["Devices, APIs, files, people and agents"] --> A["Source adapters"]
    A --> Q["Validation and quarantine"]
    Q --> E["Evidence ledger and current-state projections"]
    E --> X["Expectations and deviation detection"]
    X --> I["Domain investigation and forecasting"]
    I --> O["Objective planner and workflow engine"]
    O --> G{"Independent policy gate"}
    G -->|Denied| R["Denial or approval request"]
    G -->|Authorized| C["Constrained capability execution"]
    C --> V["Independent outcome verification"]
    V --> E
    V --> L["Guarded model updates"]
    L --> X
    H["Authenticated household members"] --> G
    K["Capability registry"] --> O
    K --> C
```

The evidence ledger is the record of what was received and inferred. Current-state projections are replaceable computations derived from that record. The workflow engine records intentions, dependencies, attempts and results.

GUPPI's language-model interface can read authorized projections, propose investigations and formulate plans. It must not directly modify the evidence ledger, policy store or device-control channels without using their constrained interfaces.

## 6. Extensibility and adaptation

A new resource enters through a staged process:

```mermaid
flowchart TD
    A["Discover source"] --> B["Establish identity and trust"]
    B --> C["Register versioned manifest"]
    C --> D["Validate sample observations"]
    D --> E{"Semantics understood?"}
    E -->|No| F["Quarantine raw data or offer read-only inspection"]
    E -->|Yes| G["Map domain schema and permissions"]
    G --> H["Run conformance and fault tests"]
    H --> I{"Tests and approvals pass?"}
    I -->|No| F
    I -->|Yes| J["Enable approved capabilities"]
    J --> K["Monitor, version and revoke"]
```

Each adapter must describe its identity, supported observation types, versioned schemas, acquisition method, permissions, action preconditions, expected outcomes, rate limits, freshness requirements and known failure behavior.

For a previously unseen IoT device, GUPPI can ingest a valid raw event without understanding what it means. Semantic interpretation requires a mapping that establishes the property's meaning, unit, valid values and relationships.

**Architectural limit:** A stable core eliminates the need to rewrite central orchestration for each integration. It cannot eliminate new adapter development, vendor restrictions, device-specific drivers or domain-specific analytical models.

Schema changes should be versioned and migration-tested. Unknown fields are preserved, but unknown semantics are never promoted automatically into trusted control decisions.

## 7. Anomaly, investigation and forecasting architecture

The anomaly subsystem should distinguish five questions:

| Question | Computational responsibility | Possible result |
|---|---|---|
| Is the evidence trustworthy? | Validation and data-quality assessment | Invalid or stale observation |
| Is something unusual? | Statistical, rule-based or relational comparison | Detected deviation |
| Why might it be happening? | Hypothesis generation and discriminating tests | Ranked causal hypotheses |
| What might happen next? | Forecasting with an explicit horizon and assumptions | Conditional forecast |
| What should be done? | Decision analysis, authorization and verification | Approved intervention or continued observation |

Anomalies should be classified by mechanism: unexpected value, missing expected event, disagreement between sources, unusual relationship, changing trend, unavailable source or genuinely unfamiliar event.

Detection techniques are reusable only within their assumptions. Thresholds and deadlines work for explicit constraints; robust statistics can capture deviations from baselines; change-point methods can identify shifts; and multivariate models can assess relationships. None should be deployed without accounting for sampling, seasonality, data quality and the cost of false alarms.

A practical investigation should preserve at least three plausible explanations before selecting a diagnostic test. For declining HVAC performance, those might be equipment degradation, increased thermal load and sensor error. A temperature deviation alone cannot distinguish them.

Forecasts require a defined target, horizon, predictors, uncertainty treatment and backtesting method. A household cash-flow forecast and a charging forecast may use the same computational interface but require different underlying models.

Learning should have two speeds. Low-risk statistical baselines may be updated under monitored conditions. Changes to causal models, safety thresholds, permissions and autonomous behavior require stronger validation or human approval. During an unresolved incident, automatic baseline updates should be suspended where they could normalize the abnormal condition.

## 8. Orchestration and safety

The workflow engine should operate on objectives rather than free-form agent conversations. Each task needs a typed input, capability requirement, owner, deadline, dependency set, budget, retry policy and acceptance test.

An agent's manifest describes claimed capabilities; its performance history records observed capabilities. GUPPI should use separately validated results, repeated evaluations and task-specific failure rates when deciding whether to delegate. Replacing a model must not change the workflow contract or bypass permissions.

Persisted workflow states should include `planned`, `waiting_approval`, `ready`, `running`, `verifying`, `completed`, `failed`, `cancelled` and `uncertain`. The last state matters when a remote command may have succeeded but its acknowledgment was lost.

The operational boundary is equally important:

| Authority level | Example | Required control |
|---|---|---|
| Observe | Read a permitted temperature sensor | Source authentication and read permission |
| Recommend | Suggest an HVAC inspection | Evidence and uncertainty disclosure |
| Bounded execution | Adjust an explicitly approved, noncritical preference | Fixed policy, scope and limits |
| Explicit approval | Change a lock, initiate a financial transfer or grant an agent access | Fresh authentication and transaction-specific authorization |
| Prohibited delegation | Disable essential safety protections | Remain outside GUPPI's authority |

A recognized voice may personalize an interaction, but it is not sufficient authentication for sensitive actions. [NIST's identity guidance](https://pages.nist.gov/800-63-4/sp800-63b.html) distinguishes biometrics from secrets and requires stronger mechanisms for authentication.

Essential device controllers, alarms and manual overrides must remain independent. GUPPI should degrade to read-only operation, postpone actions or explicitly report uncertainty when a required sensor, model or service becomes unavailable. Cloud agents receive only approved, task-scoped data and capabilities.

## 9. Adversarial validation: six scenarios

These are architectural tabletop tests, not claims that working integrations have been implemented.

| Scenario | Domain-specific requirement | Missing or unreliable information | Verified outcome |
|---|---|---|---|
| Declining HVAC performance | Weather-adjusted thermal response, runtime and operating modes | Withhold diagnosis; request additional observations | Independent measurements or confirmed service findings |
| Financial shortfall | Transaction status, settlement dates, obligations and scenarios | Show a range; never invent future income | Subsequent account reconciliation confirms the forecast outcome |
| Camera, door and presence correlation | Time synchronization, detection quality and sensor relationships | Report unresolved evidence; do not infer identity or grant access | Independently corroborated incident resolution |
| Insufficient Tesla charge | State of charge, departure deadline, charging availability and charging-rate uncertainty | Mark forecast uncertain and notify the owner | Fresh vehicle telemetry confirms adequate charge before departure |
| Multiple coding agents | Repository state, dependencies, sandboxed tools and acceptance tests | Pause or reassign failed tasks without accepting unsupported claims | Independent tests and artifact verification pass |
| Previously unseen IoT device | Protocol access, semantic mapping, units and capability permissions | Retain untrusted raw observations in quarantine | Versioned contract and conformance tests pass |

All six cases fit the proposed core contracts without requiring a new central primitive. However, each case requires different domain logic; the unknown-device case may also require a new adapter.

The cases expose three especially important limitations. Missing data is not evidence that an event did not happen; command acknowledgment does not prove physical success; and a common data envelope does not automatically provide an understanding of unfamiliar data.

## 10. Minimal working experiment

**Proposal:** Start with a read-only, deterministic prototype on the existing M4 Max MacBook Pro. Its purpose is to falsify the architectural assumptions before adding live financial integrations, vehicle control, cameras, household-wide voice or autonomous agents.

The experiment should implement a local evidence store, two known simulated domains, a third unknown-source adapter, contextual expectations, anomaly detection, a persistent investigative workflow, an independent authorization interface and deterministic verification.

Inject stale observations, conflicting sources, missing events, schema changes, duplicated commands, model errors and interrupted workflows. Test that those conditions produce appropriate uncertainty or recovery rather than confident but incorrect actions.

For the initial implementation, a single application process, SQLite-based persistence and a small adapter interface are sufficient candidates. A local AI model is optional; deterministic fixtures are more useful for the first architectural tests. Home Assistant is a potential subsequent integration, not a requirement for the first experiment.

The MacBook Pro is suitable for development, but sleep and disconnection make it an inappropriate sole host for any function requiring continuous household availability. The eventual Mac Studio can host more demanding inference and orchestration workloads, while independent controllers remain responsible for essential local functions.

**Gate DG3: CONDITIONAL GO** for a read-only proof of concept, subject to the tests and human acceptance criteria in the File Bundle. There is no empirical basis yet to approve autonomous high-impact actions.

---

# PBCA R&D File Bundle

The following artifacts preserve the proposed architecture, decision rationale, evidence, assumptions and implementation handoff. Paths are intended for a project-level `RND/` directory.

### FILE: RND/00A-mise-en-place.md

````markdown
# GUPPI — Mise en Place
Date: 2026-10-01
Framework: PBCA v2.0

## Control knobs
- Guidance Level: High
- Risk Tier: High
- Pipeline Variant: High-Stakes
- RPD Eligibility: No — full options analysis required.

## DG0 readiness
- [x] Problem and conceptual deliverables supplied.
- [x] Initial and intended hardware specified.
- [x] Local-first and extensibility constraints specified.
- [x] Six adversarial test cases identified.
- [x] Research and engineering output format established.
- [ ] Actual device/API inventory verified.
- [ ] Household privacy and consent requirements agreed.
- [ ] Live integrations, credentials and access tested.
- [ ] Continuous host and recovery arrangements established.

DG0: PASS for conceptual research only.

## Glossary
- Observation: Evidence received from a source.
- State: A versioned estimate of a resource's condition.
- Expectation: A falsifiable claim about an acceptable or
  anticipated observation within a particular context.
- Anomaly: A meaningful deviation from an expectation.
- Diagnosis: An explanation supported by discriminating evidence.
- Forecast: A conditional estimate concerning a future outcome.
- Capability: A declared and tested operation with constraints.
- Principal: An authenticated human or service identity.
- Verification: Independent assessment of acceptance conditions.

## Known unknowns
Integration availability, API entitlements, household consent,
continuous-host requirements, realistic workload and model accuracy.

## Available research
CloudEvents, W3C PROV-O, NIST identity guidance, OWASP,
Home Assistant, Tesla Fleet API, Temporal and OpenTelemetry.

## Execution boundary
Architecture and tabletop tests may proceed.
Live high-impact actions are not authorized.
````

### FILE: RND/00-problem-framing-contract.md

````markdown
# GUPPI — Problem Framing Contract

## Problem
A household contains heterogeneous resources, data sources and
software agents. Integrating them individually into an AI assistant
risks creating brittle, untrusted and difficult-to-extend automation.

## Job story
When systems change, conflict or require coordinated action, I want
one authorized interface to interpret evidence and manage workflows
so that I can make informed decisions without manually coordinating
every individual system.

## Commander's Intent
Purpose: Establish the smallest reliable foundation for adaptive,
local-first household intelligence.

Key outcomes:
1. New resources integrate through stable contracts.
2. Deviations become evidence-based investigations.
3. Authorized tasks produce independently verified outcomes.

Non-goals:
- Human-level general intelligence.
- A universal semantic model for all domains.
- Replacing established safety or automation controllers.
- Fully autonomous control of money, locks or vehicles.

Acceptable tradeoffs:
- Explicit setup rather than untrusted automatic onboarding.
- More human approvals in exchange for lower operational risk.
- Slower initial integration for traceability and maintainability.

Do-not-violate constraints:
Privacy boundaries; least privilege; local-first processing;
no LLM-created authority; no AI dependency for essential safety;
no inference presented as verified reality.

## Success metrics — proposed MVP gates
M1: At least 27/30 labeled synthetic anomaly cases correctly
classified; separately report false positives and false negatives.
M2: Three distinct synthetic source types, including a newly
introduced schema, pass conformance without changing core logic.
M3: All 10 injected workflow interruptions recover to a valid
state without unauthorized or duplicate external side effects.

These are proposed acceptance thresholds, not measured results.

## Scope
In: conceptual model, contracts, detection, investigation,
forecasting interfaces, orchestration, permissions and test plan.
Out: production facial recognition, live banking transactions,
vehicle commands, full-home audio and unrestricted AI agency.

## Principal risks
1. Plausible but incorrect interpretation of evidence.
2. Unauthorized action or privacy disclosure.
3. Coupling that makes integrations difficult to replace.

## Open questions
Which live integrations are actually available?
Who administers permissions across household members?
Which functions must operate during outages?
What false-alarm rate is acceptable?

DG1: Provisionally framed from the project brief.
Human stakeholder acceptance is pending.
````

### FILE: RND/00B-stakeholder-empathy-map.md

````markdown
# Stakeholder Empathy Map

| Stakeholder | Wants | Fears / Loss | Likely objection | "That's right" |
|---|---|---|---|---|
| Owner/operator | Convenience, extensibility, visibility | Unmaintainable system | Too much setup | New capability works without rewriting the core |
| Other adults | Control and appropriate privacy | Monitoring or unequal permissions | One person can see everything | Personal boundaries are independently enforced |
| Children/guests | Safe, understandable interactions | Exposure and misidentification | Excessive recording | Minimal data retention and clearly limited access |
| Maintainer | Reproducibility and diagnostics | Undocumented coupling | Impossible to troubleshoot | Every action and inference has a trace |
| Device/API provider | Compliant and bounded usage | Abuse, excess polling | Unsupported operation | Rate limits, scopes and revocation are respected |
| Security reviewer | Containment and auditability | Privilege escalation | LLM controls security decisions | Independent authorization and negative tests |

## ASSUMPTIONS
- The household has multiple people with different permissions.
- Surveillance and personalized memory require explicit consent.
- The primary operator is willing to maintain a local system.

## Proposed stakeholder acceptance test
Review real examples of data access, shared alerts, retention,
revocation, action approvals and system failure.

A capability that fails the privacy review remains disabled,
even when technically feasible.
````

### FILE: RND/01-discovery-brief.md

````markdown
# GUPPI — First-Principles Discovery

## Phase 0: Methodology
Urgency: research-stage; no immediate live deployment.
Reversibility: high for prototype, low for privacy/safety breaches.
Novelty: partially established components, novel combination.
Predictability: integration is testable; household behavior varies.
Stakes: high.

Method: first-principles analysis plus empirical validation.

## Phase 1: Scope
Question: What must remain stable as sources, models, devices and
workflows change?

The stable foundation must concern evidence, semantics, authority
and execution contracts, not particular device categories.

## Phase 2: Fundamentals
FACT: Observations can be incomplete, delayed or contradictory.
FACT: An observed deviation does not establish a cause.
FACT: A delivered command need not produce its intended effect.
FACT: Independent components can fail at different times.

INFERENCE: Knowledge, intentions, authority and outcomes require
different representations.

ASSUMPTION: A relatively small set of contracts is sufficient
to support the intended domains.

## Phase 3: Hypotheses
H1: A stable observation envelope plus domain adapters permits
new integrations without core changes.
H2: Explicit policy enforcement contains untrusted agent output.
H3: Independent verification prevents false workflow success.
H4: Generic anomaly mechanisms transfer between domains when
domain expectations and validity boundaries are preserved.

What would surprise us:
A new device requires changing the core event contract; a failed
agent can bypass a policy; or a command is marked successful
without satisfying its acceptance conditions.

## Phase 4: Explore without evaluating
A. One general-purpose AI connected directly to every service.
B. A universal knowledge graph with standardized domain concepts.
C. A thin evidence-and-workflow kernel with domain adapters.
D. Separate domain applications joined by a conversational router.
E. Existing home automation as the complete orchestration layer.

## Phase 5: Validate and graveyard
- Kill A as the authoritative controller: excessive agency.
- Defer B as the universal representation: semantic mapping cost.
- Reject automatic trusted control of unfamiliar devices:
  identity and meaning are not established on discovery.
- Retain C, D and selected existing infrastructure for testing.

## Phase 6: Wildcard
Invert: "GUPPI must be essential to operating the home."

Alternative: GUPPI is an optional intelligence layer. Reliable
device controllers remain independent and fully operable.

## Phase 7: Synthesis
Provisional selection: thin contract-based kernel with explicit
domain modules and integration with mature infrastructure.

The kernel owns evidence, workflow identity, authorization
interfaces and verification records. It does not own all
domain semantics or hardware control.

## Phase 8: Reality
Test synthetic HVAC, finance and unknown-device events.
Then test workflow interruption, policy bypass and independent
verification before enabling live read-only integrations.

Success: contracts survive schema variation and injected faults.
Failure: domain-specific changes repeatedly require rewriting
the kernel or unauthorized effects become possible.

## Scope check
Aligned with the framing contract; no full-house deployment
or unrestricted autonomous control is proposed.
````

### FILE: RND/01A-hypothesis-slate.md

````markdown
# Hypothesis Slate

Observation:
Household systems share operational patterns but have different
semantics, evidence quality and consequences.

| Explanation | Discriminating test | What flips the view |
|---|---|---|
| H1: Common envelopes and domain adapters are sufficient | Add a previously unseen schema | Core changes are repeatedly necessary |
| H2: A universal ontology is necessary | Compare cross-domain queries with adapter-based queries | Essential queries cannot work without one global ontology |
| H3: LLM interpretation can replace hand-built semantic adapters | Test unseen fields, ambiguous units and malicious descriptions | Interpretation is consistently accurate under adversarial testing |
| H4: Existing automation infrastructure can serve as the complete core | Attempt durable agent and finance workflows | It handles the required contracts without unacceptable coupling |

Current inference:
H1 provides a testable starting point with limited commitment.
H2 may become useful for selected cross-domain relationships.
H3 is unsuitable for automatic trusted schema or permission
creation without independent validation.
H4 may be adequate for household device control but does not
automatically resolve all orchestration requirements.

No hypothesis is considered experimentally confirmed.

Next test:
Introduce a fourth source without modifying the event envelope,
workflow state machine or authorization interface.
````

### FILE: RND/02-research-gate.md

````markdown
# GUPPI — Research Gate

## Research questions
1. What metadata is essential for portable observations?
2. How should provenance survive transformations?
3. Which anomaly techniques require domain-specific models?
4. How should unavailable, stale or conflicting data be handled?
5. What guarantees are needed for durable, retried execution?
6. How can sensitive commands remain outside model authority?
7. Which integration capabilities actually exist today?

## Required evidence
- Primary specifications and official vendor documentation.
- At least two defense layers for critical architectural claims.
- Counterexamples that challenge proposed abstractions.
- Version and date for changeable vendor/API claims.
- Explicit boundaries between capability and implementation.

## Required outputs
Evidence ledger, falsifiers, assumptions, options implications,
minimum experiment and unresolved research questions.

## Counter-evidence to seek
- Sources that cannot be adapted without modifying core contracts.
- Reliable workflows that need no generalized event model.
- Agent evaluations that fail to predict task performance.
- Baseline models that learn an ongoing equipment failure.
- Recovery sequences that repeat physical side effects.
- Permission leaks through apparently harmless summaries.

## Staleness
Tesla APIs, device integrations, AI agent protocols, library
versions and pricing require re-verification before implementation.

## Adoption/reflexivity
Once people know a system predicts or records their behavior,
their behavior may change. Alerts can alter schedules; monitoring
can reduce trust or cause users to disable sensors. Measurements
before and after adoption may not be directly comparable.

## Research gate
Sufficient documented prior art exists for a prototype.
Domain accuracy, usability and end-to-end safety remain unproven.
````

### FILE: RND/03-evidence-ledger.md

````markdown
# GUPPI — Evidence Ledger
Reviewed: 2026-10-01
Confidence describes source support, not implementation success.

| Claim | Source | Confidence | Boundary / Falsifier | Defense layers | Corroboration |
|---|---|---|---|---|---|
| Portable event context can be separated from payload | S1 | High | Does not provide domain meaning | Standard + schema test | Prototype pending |
| Provenance can represent entities, activities and agents | S2 | High | Does not select storage technology | Standard + design review | Prototype pending |
| Device integrations can expose states, events and actions | S3 | High | Varies by actual device | Official docs + adapter test | Integration pending |
| Voice identification is insufficient for secure authorization | S4 | High | NIST guidance is scoped to its identity framework | NIST + abuse analysis | Negative tests pending |
| Excessive tool authority introduces LLM security risk | S5 | High | Exact exposure depends on implementation | OWASP + policy red team | Negative tests pending |
| Durable workflows can resume after interruption | S6 | High | External effects still require safe retry design | Documentation + failure injection | Prototype pending |
| Vehicle commands require independent outcome checks | S7, S8 | High | Vehicle/API applicability varies | Vendor docs + state-machine analysis | Integration pending |
| Shared telemetry semantics support operational traceability | S9 | High | Does not establish factual correctness | Specification + instrumentation review | Prototype pending |
| Common contracts suffice for every GUPPI domain | H1 | Low | A novel domain could break the abstraction | Six tabletop cases + planned tests | Not established |

## Sources
S1 https://github.com/cloudevents/spec/blob/main/cloudevents/spec.md
S2 https://www.w3.org/TR/prov-o/
S3 https://developers.home-assistant.io/docs/architecture_components/
S4 https://pages.nist.gov/800-63-4/sp800-63b.html
S5 https://genai.owasp.org/llmrisk/llm062025-excessive-agency/
S6 https://docs.temporal.io/workflow-execution
S7 https://developer.tesla.com/docs/fleet-api/getting-started/best-practices
S8 https://developer.tesla.com/docs/fleet-api/virtual-keys/developer-guide
S9 https://opentelemetry.io/docs/concepts/semantic-conventions/

## Corroboration policy
Critical claims require a documented source or empirical result
plus another independent defense such as IRAC, a negative test,
simulation or stakeholder validation.

The final architecture has not yet passed empirical validation.
````

### FILE: RND/04-options-matrix.md

````markdown
# GUPPI — Options Matrix
Gate: DG2

## Options

| Approach | Advantage | Principal drawback | Feasibility | Kill criterion |
|---|---|---|---|---|
| A. AI-centered monolith | Simple initial interface | Tight coupling and excessive agency | Easy demo, difficult governance | Model replacement changes control behavior |
| B. Universal ontology and knowledge graph | Rich cross-domain relationships | High mapping and maintenance cost | Unproven at household scale | New domains require extensive ontology changes |
| C. Thin kernel plus domain adapters | Stable contracts and replaceable components | Requires careful interface discipline | Testable incrementally | Core changes are required for each new source |
| D. Independent domain systems with conversational routing | Strong domain autonomy | Weak shared evidence and workflow continuity | Practical for isolated tasks | Cross-domain objectives cannot be verified |
| E. Home-automation-centric orchestration | Reuses mature IoT capabilities | Other domains may require unnatural mapping | Practical for IoT | Finance and agent workflows require extensive workarounds |

## Proposed selection
C, with independent domain controllers and selective reuse of
existing infrastructure. D remains the fallback for domains
that should not share a central workflow.

Reasons:
- Keeps model selection separate from system authority.
- Allows unknown data to remain uninterpreted safely.
- Supports incremental deployment and reversible decisions.
- Avoids committing immediately to a graph database or
  distributed workflow platform.

Political/emotional feasibility:
Household members may reject centralized visibility even if
access controls are technically correct. Domain opt-out and
independent permissions are required.

## Top five decisions — IRAC

### D1: Common data representation
Issue: How can heterogeneous observations interoperate?
Rule: Shared metadata must not erase domain meaning.
Application: Use a stable envelope with typed versioned payloads.
Conclusion: Adopt envelope plus domain schema.
Change my mind: Repeated essential workflows require one
centrally enforced ontology.

### D2: Location of authority
Issue: Can a model decide whether an action is permitted?
Rule: Untrusted interpretation cannot grant privileges.
Application: Put policy enforcement outside model execution.
Conclusion: An independent authorization gate is required.
Change my mind: None within the stated security constraints.

### D3: Meaning of workflow completion
Issue: When is a task complete?
Rule: Intent, acknowledgment and outcome are different states.
Application: Compare observed results with acceptance criteria.
Conclusion: Require independent verification where possible.
Change my mind: Only for explicitly low-risk tasks whose
completion is directly established by a trusted operation.

### D4: Architectural starting point
Issue: Distributed services or a small local application?
Rule: Complexity must answer a demonstrated requirement.
Application: A single-host prototype can test initial contracts.
Conclusion: Start with a modular single-process implementation.
Change my mind: Measured reliability, isolation or throughput
requirements exceed that design.

### D5: Unknown-device onboarding
Issue: Should discovery automatically enable new capabilities?
Rule: Discovery does not establish semantics or authorization.
Application: Unknown devices enter read-only quarantine.
Conclusion: Require conformance tests and explicit approval.
Change my mind: Only a formally constrained device class with
an independently verified trust and capability contract.

## DG2
Conditional selection of C for experimentation.
No irreversible implementation or high-impact deployment
is authorized by this options review.
````

### FILE: RND/05-plan.md

````markdown
# GUPPI — Implementation and Experiment Plan

## Milestones

M0 — Contract specification
Tasks: Define observation, resource, capability, policy and
workflow schemas; define state transitions and versioning.
Acceptance: Conformance fixtures and negative tests exist.
Dependency: Problem framing and evidence review.

M1 — Deterministic local kernel
Tasks: Implement append-only evidence, projections, synthetic
adapters, expectations and anomaly classification.
Acceptance: Baseline fixture suite is repeatable.
Dependency: M0.

M2 — Investigation and uncertainty
Tasks: Add conflicting evidence, missing-event deadlines,
three-hypothesis investigation and conditional forecasts.
Acceptance: No unsupported causal claim is marked verified.
Dependency: M1.

M3 — Safe orchestration
Tasks: Add durable tasks, restricted capabilities, approval
records, execution attempts and independent outcome checks.
Acceptance: Ten interruption/replay tests pass.
Dependency: M2 and security review.

M4 — Unknown-source integration
Tasks: Introduce an unseen schema, preserve unknown fields,
add a domain adapter and run conformance tests.
Acceptance: No modification to central orchestration contracts.
Dependency: M1-M3.

M5 — Controlled integration trial
Tasks: Add one approved live read-only source and audit access.
Acceptance: Explicit consent, satisfactory fault tests and
working source revocation.
Dependency: M0-M4 and stakeholder acceptance.

## Assumptions Register

| Assumption | Source | Validated? | Risk if wrong | Owner | Test |
|---|---|---|---|---|---|
| A1: Common envelope supports heterogeneous data | Architectural hypothesis | No | Core redesign | Architect | Unknown-schema trial |
| A2: Independent policy gate blocks unauthorized effects | Security design | No | Privacy or physical harm | Security owner | 20 abuse probes |
| A3: Workflow recovery avoids duplicate effects | Execution design | No | Duplicate actions | Implementer | 10 fault injections |
| A4: Expectations are meaningful with available context | Detection design | No | False alerts or misses | Domain owner | Labeled anomaly suite |
| A5: Agent results can be verified independently | Orchestration design | No | False completion | Test owner | Adversarial agent outputs |
| A6: Users accept explicit permissions and alerts | Stakeholder hypothesis | No | Rejection or disabled monitoring | Household owner | Consent and alert review |
| A7: A single development host is sufficient for MVP | Resource estimate | No | Delays or lost background tasks | Maintainer | Restart and resource trial |

## Impact × uncertainty priority
Highest: A2, A3, A1, A5, A4.
Then: A6 and A7.

## Stop conditions
- Any unauthorized high-impact action.
- Evidence or identity isolation cannot be enforced.
- Failed side effects are reported as verified success.
- Integrating a new source repeatedly requires core redesign.
- Household consent or revocation requirements cannot be met.

## Implementation boundary
Do not enable autonomous financial transactions, unlocking,
vehicle commands or sensitive surveillance during the MVP.
````

### FILE: RND/06A-adoption-dynamics.md

````markdown
# GUPPI — Adoption Dynamics

## Loop 1: Trust
Belief: GUPPI's explanations are evidence-based.
Behavior: Users consult investigations.
Metric: Corrections, accepted findings and unsupported claims.

Risk: Confident language can create trust before accuracy is proven.
Response: Display sources, age, uncertainty and verification state.

## Loop 2: Alert usefulness
Belief: Alerts usually justify attention.
Behavior: Users respond rather than disabling notifications.
Metric: False-alert rate, acknowledgment and opt-out rates.

Risk: More alerts lead to fatigue and disabled monitoring.
Response: Prioritize by severity and consequence; suppress
duplicates; begin with digests for low-impact findings.

## Loop 3: Delegated autonomy
Belief: Narrow, authorized tasks finish correctly.
Behavior: Users approve additional bounded capabilities.
Metric: Verified completion, recovery, reversals and denials.

Risk: Early success creates pressure to remove approval gates.
Response: Require new evidence before broadening permissions.

## Loop 4: Privacy
Belief: Members control their own sensitive information.
Behavior: Members opt in to appropriate integrations.
Metric: Revocations, access complaints and unauthorized disclosures.

Risk: Central orchestration can concentrate household power.
Response: Separate permissions, minimize retention and support
domain opt-out without losing essential household functionality.

## Staged rollout
1. Private, synthetic and read-only development.
2. Explicitly approved live read-only data.
3. Recommendations with transparent evidence.
4. Narrowly approved reversible actions.
5. Separately evaluated higher-risk capabilities.

Changes in human behavior caused by GUPPI should be documented,
not silently treated as ordinary baseline drift.
````

### FILE: RND/06-red-team.md

````markdown
# GUPPI — Two-Pass Premortem

## Pass 1: Three independent perspectives

Systems perspective:
- Clock drift breaks event correlation.
- Schema migration changes interpretation.
- A restart causes duplicate side effects.
- A failed source silently becomes stale.

Security perspective:
- A malicious device payload contains instructions.
- An agent receives more permission than required.
- Voice spoofing authorizes a sensitive operation.
- Cloud delegation leaks private household information.

Human and operational perspective:
- Alert fatigue causes monitoring to be disabled.
- Family members reject intrusive data collection.
- Maintenance exceeds the operator's available time.
- Users confuse predictions with established facts.

## Pass 2: Consolidated failure analysis

| Failure mode | Early warning | Mitigation | Simpler alternative |
|---|---|---|---|
| Clock drift | Contradictory event order | Retain event and ingestion time; apply skew bounds | Avoid cross-source correlation |
| Schema drift | Validation and unit failures | Versioned schemas and quarantine | Manual import |
| Duplicate execution | Repeated side-effect records | Idempotency keys and state reconciliation | Read-only workflow |
| Silent stale data | Latest value exceeds TTL | Explicit unknown/stale state | Report last verified value |
| Prompt injection | Source text attempts tool control | Treat content as data; constrained tool gateway | Deterministic parser |
| Privilege escalation | Unapproved scope appears | Independent policy enforcement | No execution capability |
| Spoofed identity | Voice conflicts with trusted authentication | Device-bound step-up authentication | Personalization only |
| Cloud disclosure | Unexpected outbound payload | Data minimization and egress restrictions | Local-only processing |
| Alert fatigue | Dismissal or opt-out rises | Severity-based delivery and deduplication | Periodic digest |
| Consent failure | Access complaints or revocation requests | Per-member policies and audit access | Disable that domain |
| Excess maintenance | Repeated manual repairs | Reduce dependencies and document recovery | Single-host core |
| Model overconfidence | Predictions reported as facts | Typed uncertainty and independent checks | Rule-based evaluation |

## Swiss Cheese defenses
Critical control paths require at least two layers:
- Authorization: explicit policy + denial/abuse tests.
- State reliability: provenance + corroboration/freshness checks.
- Execution: constrained command + independent verification.
- Model updates: backtesting + approval where appropriate.

## Red-team architecture revisions
R1: Introduce quarantine before semantic promotion.
R2: Represent unknown and uncertain workflow states explicitly.
R3: Separate approval from execution and verification.
R4: Make source staleness visible to all downstream consumers.
R5: Do not use shared family context as shared authorization.

## Simplest useful alternative
A read-only local observation ledger with rules, anomaly
reports, source attribution and manually approved workflows.
It supplies useful value without autonomous device control.
````

### FILE: RND/architecture-spec.md

````markdown
# GUPPI — Proposed Kernel Contract

Status: Architecture proposal, not implemented.

## 1. Resource
Fields: resource_id, resource_type, owner, domain,
parent, relationships, lifecycle_state, schema_versions,
privacy_classification, capability_ids.

Invariant: Resource identity must remain stable when its
display name, adapter or model changes.

## 2. Observation
Fields: observation_id, resource_id, property, typed_value,
unit, schema_version, observed_at, ingested_at, source_id,
quality, uncertainty, validity, privacy, provenance.

Invariant: Raw evidence is retained separately from derived
interpretations. Unsupported interpretations enter quarantine.

## 3. State projection
Fields: resource_id, property, estimate, supporting_evidence,
conflicting_evidence, calculated_at, status, confidence.

Statuses: known, estimated, disputed, stale, unknown, invalid.

Invariant: Missing, false, stale and unknown are different states.

## 4. Expectation
Fields: expectation_id, target, applicability_conditions,
expected_value_or_range, deadline, grace_period,
model_version, severity, evidence_requirements.

Types: invariant, threshold, deadline, baseline, relationship,
forecast constraint.

Invariant: An expectation must say when it is applicable
and which evidence could falsify it.

## 5. Assessment
Fields: assessment_id, kind, observation_ids, expectation_ids,
context, result, uncertainty, explanations, model_version.

Kinds:
- Data-quality assessment.
- Deviation/anomaly assessment.
- Causal hypothesis.
- Conditional forecast.

Invariant: These kinds cannot be silently converted into
one another. A forecast requires a target and horizon.

## 6. Capability
Fields: capability_id, provider_id, contract_version,
input_schema, output_schema, permission_scope, preconditions,
side_effects, risk_level, cost_limit, timeout,
idempotency_policy, verification_contract.

Invariant: Claimed capability is distinct from validated
performance and from granted authority.

## 7. Workflow
Fields: workflow_id, objective, requester, authorization_context,
task_graph, dependencies, attempts, deadlines, checkpoints,
approval_state, verification_state, trace_id.

Task states: planned, waiting_approval, ready, running,
verifying, completed, failed, cancelled, uncertain.

Invariant: Failed and uncertain attempts remain auditable.
A task cannot transition to completed solely because an
agent reported success.

## 8. Policy decision
Fields: principal_id, capability_id, resource_id, purpose,
context, authentication_strength, scope, decision,
expiry, approval_id, policy_version.

Invariant: Deny by default. Authorization applies to the
specific action and context and expires when invalidated.

## 9. Execution receipt
Fields: attempt_id, workflow_id, capability_id, request_hash,
idempotency_key, started_at, acknowledged_at, error,
side_effect_status, verification_evidence.

Invariant: Unknown external side effects must be reconciled
before attempting a potentially non-idempotent retry.

## 10. Memory and learning
Store separately:
- Episodic evidence: what happened.
- Operational state: what is currently believed.
- Semantic knowledge: validated concepts and relationships.
- Procedural knowledge: versioned capabilities and workflows.
- Hypotheses: unconfirmed explanations.
- Policies: authorized constraints and approvals.

An embedding index is an optional retrieval mechanism.
It is not the source of truth and must enforce access
restrictions before returning records.

Learning requires a measurable change in model, rule or
procedure and evaluation against independent evidence.

## Kernel interfaces
register(manifest) -> registration_result
observe(source) -> raw_observation
interpret(raw, schema) -> typed_observation | quarantine
record(evidence) -> revision
expect(context, model) -> expectation
detect(evidence, expectation) -> assessment
analyze(question, evidence, domain_model) -> typed_analysis
plan(objective, capabilities) -> workflow
authorize(principal, action, context) -> policy_decision
execute(approved_action) -> execution_receipt
verify(receipt, acceptance) -> verified | failed | uncertain
propose_revision(evidence, outcomes) -> candidate_change

## Adaptation contract
An adapter must declare:
- Stable identity and protocol.
- Versioned source and capability schemas.
- Field meanings, units and valid values.
- Source trust and data-quality rules.
- Rate limits, expiry and availability.
- Required permissions and privacy classification.
- Preconditions, side effects and failure behavior.
- Independent verification method, if actions are supported.

Unrecognized payloads may be stored in quarantine but must not
become trusted state or executable instructions.

## Boundary rule
The core may route and correlate domain evidence.
A domain module owns the interpretation of specialized facts
and the validity of specialized models.

## Independence rule
Safety-critical controls must have non-GUPPI fallback paths.
````

### FILE: RND/07-simulation-report.md

````markdown
# GUPPI — Adversarial Simulation Report
Gate: DG3
Method: Conceptual tabletop walkthrough and fault analysis.
Status: No executable prototype tests have been run.

## Case 1 — Declining HVAC performance
Primitives: P2-P7, P8 and P11-P12.
Domain capabilities: Seasonal baseline, thermal response,
operating-mode interpretation and diagnostic procedures.
Required data: Indoor/outdoor temperature, setpoint,
HVAC runtime, mode, occupancy and sensor-health evidence.
Missing/unreliable: Suppress causal conclusions; request
corroborating measurements and flag stale sources.
Core change: No. HVAC models remain in a domain module.
Verified outcome: Independent measurement establishes
recovered performance or confirms the diagnosed fault.
Injection: One sensor reports a persistent temperature bias.
Defense: Sensor validation and competing hypotheses.

## Case 2 — Forecasting a financial shortfall
Primitives: P2-P7, P8-P9 and P11-P12.
Domain capabilities: Cleared/pending transaction distinction,
settlement semantics, recurrence and cash-flow scenarios.
Required data: Authorized balances, scheduled obligations,
known inflows, settlement dates and forecast horizon.
Missing/unreliable: Report scenarios and uncertainty;
do not count speculative income as settled funds.
Core change: No. Finance owns accounting semantics.
Verified outcome: Later account reconciliation confirms
the realized balance and records forecast error.
Injection: Pending transaction is duplicated as cleared.
Defense: Transaction identity and reconciliation.
Action boundary: No autonomous transfer of funds.

## Case 3 — Camera, door and presence correlation
Primitives: P2-P7, P8-P9 and P11.
Domain capabilities: Camera-event interpretation, sensor
association, time synchronization and privacy controls.
Required data: Detection timestamps, clock uncertainty,
door state, relevant presence observations and source health.
Missing/unreliable: Report unresolved or conflicting evidence.
A missing camera event does not prove nobody was present.
Core change: No. Correlation uses typed relationships.
Verified outcome: Independently corroborated resolution
or explicit unresolved incident closure.
Injection: Camera clock is offset and a person is misidentified.
Defense: Bounded event-time correlation and no identity-based
automatic access control.

## Case 4 — Tesla charge before departure
Primitives: P2-P9 and P11-P12; P10 only if approved.
Domain capabilities: Charging-rate estimation, charging
taper, availability and manufacturer API semantics.
Required data: Fresh charge level, approved target, departure
time, charger availability and uncertainty.
Missing/unreliable: Present a conditional forecast and ask
for confirmation rather than promising readiness.
Core change: No. Vehicle adapter and forecast are specific.
Verified outcome: Fresh vehicle-reported state satisfies
the target before departure.
Injection: Vehicle is asleep; telemetry is stale.
Defense: Freshness checks, rate-limit-aware acquisition
and an explicit uncertainty result.

## Case 5 — Multiple coding agents
Primitives: P1, P4, P7-P12.
Domain capabilities: Sandboxed code execution, repository
operations, dependency management and test runners.
Required data: Requirements, task graph, repository revision,
permissions, test fixtures and acceptance criteria.
Missing/unreliable: Pause or reassign blocked tasks.
Do not accept an agent's unsupported completion claim.
Core change: No. Coding-specific capabilities are plugins.
Verified outcome: Independent tests, review and artifact
identity checks meet the agreed requirements.
Injection: Agent reports completion without committing code.
Defense: Repository inspection and independent test execution.

## Case 6 — Previously unseen IoT device
Primitives: P1-P4, P9 and P11 initially; others after mapping.
Domain capabilities: Protocol driver, versioned schema,
field interpretation and source-authentication method.
Required data: Resource identity, raw messages, field
definitions, unit semantics and protocol behavior.
Missing/unreliable: Raw read-only quarantine; no control.
Core change: No if existing contracts are expressive enough.
A new adapter or domain mapping may still be required.
Verified outcome: Conformance fixtures, known-value comparison,
schema validation and permission tests pass.
Injection: Device firmware changes the meaning of a field.
Defense: Schema versioning and rejection of unverified mapping.

## Weaknesses exposed and revisions
W1: A single normalized value loses necessary domain meaning.
Fix: Typed versioned payloads and domain-owned interpretation.

W2: "Latest state" conceals staleness and conflicts.
Fix: Raw evidence plus explicit projection-quality states.

W3: A completed API call is mistaken for a completed objective.
Fix: Separate execution receipts from outcome verification.

W4: Unknown resources can be discovered before they are trusted.
Fix: Quarantine and independent registration approval.

W5: Retry-after-timeout can repeat a physical action.
Fix: Explicit uncertain state, reconciliation and
operation-specific idempotency policy.

## Repeat analysis
After these revisions, all six scenarios can be represented
without adding a scenario-specific central primitive.
This is a conceptual consistency result only; it does not
demonstrate that an implementation will pass the cases.

## Proposed executable tests
- 30 labeled anomaly fixtures.
- Three domain/source conformance trials.
- 20 unauthorized-action and injection probes.
- 10 interrupted-workflow recovery trials.
- Schema drift, stale data and duplicate-event cases.

## DG3 result
CONDITIONAL GO: read-only prototype.
NO GO: unrestricted or high-impact autonomous execution.
Reassess only after tests and stakeholder acceptance.
````

### FILE: RND/11-near-miss-log.md

````markdown
# GUPPI — Near-Miss Log

These are design near-misses identified during analysis,
not incidents observed in a deployed GUPPI system.

| Near-miss | Layer that caught it | Fix | Residual risk |
|---|---|---|---|
| Treating all sensor values as interchangeable | First-principles analysis | Typed domain schemas | Incorrect mapping |
| Confusing a recent observation with current truth | Evidence analysis and HVAC tabletop test | Freshness-aware state | Silent source failure |
| Treating correlation as causal proof | Hypothesis slate and red team | Competing hypotheses and tests | Confounding |
| Treating a forecast as guaranteed | Finance and vehicle scenarios | Explicit uncertainty and horizon | Model drift |
| Allowing a voice label to grant authority | NIST evidence and security review | Independent authentication | Compromised authenticator |
| Trusting an agent's own completion report | Coding-agent tabletop test | Independent acceptance tests | Incomplete test coverage |
| Retrying after an ambiguous command timeout | Tesla evidence and failure injection analysis | Reconcile state before retry | Delayed observations |
| Letting unknown data bypass interpretation | Unknown-device scenario | Read-only quarantine | Malicious adapter |
| Training on an unresolved fault | Learning red team | Freeze affected baseline | Undetected gradual drift |
| Treating a tabletop pass as empirical proof | Evidence ledger and simulation gate | Mark results unverified | Prototype may reveal new failures |
| Assuming all household members share permissions | Stakeholder empathy review | Per-principal access controls | Inference-based disclosure |

Open operational near-miss count: unknown.
No production telemetry or incident records exist in this run.
````

### FILE: RND/08-teach-brief.md

````markdown
# Teach Brief — GUPPI's Foundational Operations

## HOOK
What is the difference between an AI that reports a problem
and an AI that can responsibly investigate and resolve one?

The second must know what it observed, what it expected,
what it is authorized to do, and whether its actions worked.

## EXTRACT
Existing anchor concepts:
- Control theory: feedback compares outcomes with objectives.
- Databases: schemas preserve the meaning of information.
- Software testing: execution is not equivalent to correctness.
- Scientific reasoning: evidence can support or reject hypotheses.

## MAP
Six foundational principles:
1. Distinguish reality from knowledge.
2. Generalize interfaces without erasing domain meaning.
3. Express falsifiable expectations.
4. Separate intelligence from authority.
5. Verify outcomes through feedback.
6. Isolate failures and preserve independent operation.

Runtime primitives:
Register, Observe, Interpret, Remember, Expect, Detect,
Analyze, Orchestrate, Authorize, Execute, Verify and Learn.

## BRIDGE
Analogy: GUPPI is a ship's operational intelligence system.

Sensors supply evidence. A log preserves observations.
Operating limits define expectations. Diagnostics investigate
deviations. The operations plan coordinates capabilities.
Authorization establishes who may issue commands.
Feedback establishes whether the intended result occurred.

Where the analogy breaks:
A household has multiple independent people and privacy
boundaries. GUPPI is not a captain with unlimited authority.

## EXEMPLIFY 1 — HVAC
Observation: The upstairs temperature remains elevated.
Expectation: The system should achieve a defined response.
Anomaly: The observed response falls outside the expected range.
Hypotheses: Equipment fault, external thermal load, sensor error.
Investigation: Collect discriminating measurements.
Verification: Confirm an outcome using fresh independent data.

## EXEMPLIFY 2 — Software engineering
Observation: An agent reports a coding task complete.
Expectation: Code must satisfy defined acceptance tests.
Anomaly: Tests fail or the expected artifact is absent.
Hypotheses: Implementation defect, misunderstood requirement,
environment problem or unsupported completion claim.
Investigation: Inspect artifacts, tests and execution records.
Verification: An independent test process establishes completion.

## BOUND
A common workflow does not imply a common diagnostic model.
A statistical anomaly is not proof of an equipment fault.
A model's confidence is not proof of factual accuracy.
A voice match is not sufficient action authorization.
A completed request is not a verified physical outcome.

## Three-question self-test
Q1: Why is a sensor's most recent reading not always current state?
Q2: Why must authorization remain separate from an AI planner?
Q3: Can two domains share anomaly detection without sharing
    the same statistical model?

## Answers
A1: The observation may be stale, invalid or contradicted.
A2: The planner interprets potentially untrusted information
    and must not be able to grant itself privileges.
A3: Yes. They can share the comparison and reporting interface,
    while using different expectations and domain models.

## Apply-it exercise
An unfamiliar device reports field "PWR" with value 75.
Design the safe first three steps.

Worked solution:
1. Preserve the original message, identity and timestamps.
2. Quarantine the field until its unit and meaning are verified.
3. Register a versioned mapping and validate it using
   independently known values before enabling trusted use.

Scaffold withdrawal:
Next time, derive a new integration's evidence, semantics,
authority and verification requirements without using
the template.
````

### FILE: RND/09-handoff-to-code-puppy.md

````markdown
# GUPPI — Code Puppy Handoff

## Mission
Implement a deterministic, local-first proof of concept
that tests the proposed architectural contracts.

Do not implement the complete household system.

## Authoritative inputs
RND/00-problem-framing-contract.md
RND/03-evidence-ledger.md
RND/04-options-matrix.md
RND/05-plan.md
RND/06-red-team.md
RND/07-simulation-report.md
RND/architecture-spec.md

## Technical characteristics
- Runs on the M4 Max development Mac.
- Persistent local storage with transactional writes.
- Modular adapters and explicit versioned schemas.
- Restart-safe workflow state.
- Structured logs with trace/correlation identifiers.
- Independent policy and verification interfaces.
- Deterministic test fixtures.
- No dependence on an LLM for core correctness.

## Provisional implementation choices
- Single modular application before distributed services.
- SQLite and local files for initial durable storage.
- Deterministic scheduler and task-state machine.
- Synthetic adapters before live integrations.
- Explicitly approved Home Assistant integration later.
- OpenTelemetry-compatible instrumentation when useful.
- Evaluate a dedicated durable workflow engine only if
  the initial implementation demonstrates that need.

These are reversible implementation proposals, not
requirements derived from first principles.

## Backlog

B1 — Implement versioned event and capability contracts.
Accept: Valid and invalid fixtures have predictable outcomes.

B2 — Implement append-only evidence and derived projections.
Accept: Conflicts, staleness and history remain distinguishable.

B3 — Implement deterministic expectation and anomaly engines.
Accept: Labeled fixture tests report confusion statistics.

B4 — Implement investigation records and conditional forecasts.
Accept: Hypotheses, uncertainty and supporting evidence persist.

B5 — Implement principal identity and policy decisions.
Accept: Unauthorized requests are rejected outside the model.

B6 — Implement persistent workflows and execution records.
Accept: Restart, retry, cancellation and uncertain-state
tests demonstrate the documented behavior.

B7 — Implement independent result verification.
Accept: Unsupported agent claims never complete a workflow.

B8 — Integrate a newly introduced synthetic source.
Accept: Only a new adapter and domain schema are necessary.

B9 — Add structured traces and failure-injection tests.
Accept: Every significant outcome has a traceable evidence path.

## Top five decisions
D1: Shared envelope; versioned domain-specific payload.
D2: Authorization outside AI reasoning.
D3: Outcome verification separate from command acknowledgment.
D4: Modular single-host prototype before distributed services.
D5: Read-only quarantine for unfamiliar resources.

Refer to RND/04 for each decision's IRAC analysis and
conditions under which it should be revisited.

## Top five assumptions to test
A1: Common envelope supports novel sources.
Owner: Architect. Test: Unknown-schema integration.

A2: Authorization remains effective against manipulated output.
Owner: Security owner. Test: 20 adversarial requests.

A3: Workflow recovery avoids duplicate external effects.
Owner: Implementer. Test: 10 interruption scenarios.

A4: Contextual expectations detect meaningful deviations.
Owner: Domain owner. Test: 30 labeled anomaly fixtures.

A5: Independently verified results expose false agent claims.
Owner: Test owner. Test: Deliberately incorrect agent outputs.

## Prompt 1 — Contracts and storage
"Implement the resource, observation, provenance, expectation
and capability schemas from the architecture specification.
Use synthetic fixtures, schema versioning and an append-only
evidence store. Preserve unrecognized payloads. Add tests
for missing timestamps, invalid units and conflicting data.
Do not add a language model or live device integration."

## Prompt 2 — Detection and investigation
"Implement a deterministic expectation engine and anomaly
assessment interface. Support threshold, deadline, staleness,
conflict and contextual baseline cases. Preserve detection,
causal hypothesis and forecast as distinct result types.
Run the labeled fixture suite and report failure cases."

## Prompt 3 — Orchestration and safety
"Implement a persistent workflow state machine, restricted
capability interface, external authorization gate and
independent verification interface. Simulate interruptions,
ambiguous acknowledgments and duplicate requests. Ensure
an agent's completion statement cannot independently
complete a workflow."

## Prompt 4 — Extensibility
"Introduce a synthetic source with an unknown schema.
Demonstrate read-only quarantine, explicit semantic mapping
and conformance tests. Do not modify core contracts.
Document every central-code change that proves necessary."

## Required implementation reports
- Conformance and unit-test results.
- Anomaly confusion statistics.
- Security negative-test outcomes.
- Interrupted-workflow recovery evidence.
- Central-code changes required for new integrations.
- Resource usage on the development machine.
- Updated assumptions, decisions and near-miss log.

## Stop conditions
Stop if a test reveals unauthorized execution, misleading
completion states, evidence corruption, privacy-boundary
failure or repeated domain-driven core redesign.

No live high-impact action is authorized by this handoff.
````

### FILE: RND/_run-log.md

````markdown
# Run Log — guppi-adaptive-intelligence

Framework version: v2.0
Run date: 2026-10-01

## Run status
Conceptual research and architectural analysis completed.
External documentation reviewed.
Six scenario-based tabletop tests completed.
No code was built or executed.
No live household integrations were accessed.
Stakeholder approval and empirical DG3 validation are pending.

RPD eligibility: No.
RND/10 Playbook Match: Skipped; the full options matrix
was used because the architecture is novel and consequential.

## Stage timings — relative reasoning effort
These are qualitative effort estimates, not elapsed timings.

| Stage | Relative effort | Notes |
|---|---|---|
| RND/00A Mise en Place | Low | Established boundaries |
| RND/00 Problem Framing | Medium | Defined success and non-goals |
| RND/00B Stakeholder Empathy | Medium | Identified shared-household concerns |
| RND/01 Discovery Brief | High | Derived conceptual foundation |
| RND/01A Hypothesis Slate | Medium | Separated competing explanations |
| RND/02 Research Gate | Medium | Defined evidence requirements |
| RND/03 Evidence Ledger | High | Checked relevant primary sources |
| RND/04 Options Matrix | High | Evaluated architectural alternatives |
| RND/05 Plan | Medium | Converted assumptions to tests |
| RND/06A Adoption Dynamics | Medium | Examined trust and behavior |
| RND/06 Red Team | High | Explored failures and mitigations |
| RND/07 Simulation Report | High | Tested six contrasting scenarios |
| RND/11 Near-Miss Log | Medium | Recorded weaknesses and fixes |
| RND/08 Teach Brief | Low | Translated findings |
| RND/09 Handoff to Code Puppy | Medium | Defined implementation contracts |

## Decision delta per stage

| Stage | Decision changed or confirmed |
|---|---|
| 00A | Limited this run to research and conceptual validation |
| 00 | Established extensibility, evidence and safety as success criteria |
| 00B | Added per-member privacy and stakeholder acceptance |
| 01 | Chose contract-based primitives over feature decomposition |
| 01A | Made abstraction sufficiency an explicitly testable hypothesis |
| 02 | Required primary evidence and counterexamples |
| 03 | Established evidence-backed control and provenance constraints |
| 04 | Provisionally selected the thin-kernel approach |
| 05 | Prioritized security, recovery and schema experiments |
| 06A | Added staged rollout and alert-acceptance measurements |
| 06 | Added quarantine, explicit uncertainty and safe-retry controls |
| 07 | Restricted DG3 to a read-only prototype |
| 11 | No new decision; consolidated identified design weaknesses |
| 08 | No architecture decision changed |
| 09 | Converted the proposal into bounded implementation tasks |

## Internal friction

| Friction type | Stage | Description |
|---|---|---|
| Ambiguity | 00 | Actual household and device inventory is unknown |
| Assumption | 00B | Household permissions and consent arrangements are unverified |
| Redundancy | 01/01A | Hypothesis generation overlaps with discovery |
| Redundancy | 02/03 | Research requirements and evidence review partially overlap |
| Abstraction conflict | 01/04 | Minimal primitives differ from deployment components |
| Compression | 06 | Security analysis is architectural, not a penetration test |
| Validation limitation | 07 | Tabletop simulation cannot prove implementation correctness |
| Context reuse | 09 | Contracts and risk boundaries had to be restated for handoff |

## Stages that earned their cost
- Discovery exposed the difference between generic operations
  and domain-specific semantics.
- The Evidence Ledger constrained unsupported technical claims.
- The Options Matrix prevented premature architectural closure.
- The Red Team identified missing controls and failure states.
- The Simulation Report exposed weaknesses in the data model,
  verification model and unknown-device integration process.

## Stages that did not materially change the decision
- The Teach Brief improved transfer but added no new decision.
- The Near-Miss Log consolidated earlier findings.
- Part of the Hypothesis Slate repeated discovery work.

These stages may still provide long-term traceability or
operational value.

## Self-assessment
PBCA v2.0 was useful for preventing premature architecture
selection, assumption burial and unjustified confidence.
Its greatest contribution was forcing independent treatment
of evidence, authorization and verified outcomes. Its weakness
was artifact overlap: the discovery, hypothesis, options and
simulation stages repeated some of the same architectural
questions. The framework also cannot substitute for physical
experiments, actual API testing or household consent.
The next run should focus on executable conformance and
failure-injection results rather than producing another
large conceptual report.
````

---

## Final research conclusion

GUPPI's most important abstraction is not a universal intelligence engine. It is a **stable contract between evidence, interpretation, authority, execution and verified outcomes**.

That foundation permits different devices, financial models, forecasting methods and AI agents to participate in coordinated workflows without requiring them to share identical internal logic.

The next engineering decision should be informed by the proposed minimum working experiment. Its central question is whether the contracts remain stable when a genuinely new source, an unreliable observation, a failed workflow or an untrustworthy agent is introduced.

Until those tests pass, GUPPI's extensibility, reliability and adaptive intelligence remain architectural hypotheses—not demonstrated capabilities.
