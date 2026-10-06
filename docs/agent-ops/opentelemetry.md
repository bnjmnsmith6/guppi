# OpenTelemetry: evaluation and recommendation

**Recommendation: do not adopt OpenTelemetry now.** No dependency was added. The reasons, and when to look again, follow.

## The questions telemetry would have to answer

| # | Question | Who asks | Answered today by |
|---|---|---|---|
| Q1 | What happened in a task, in what order, by whom, on which commit? | owner, historian | the task log (`seq`, `actor`, `repo`), the historian's report |
| Q2 | Which independent evidence supports accepting this candidate? | release guardian, owner | the verifier's acceptance runs, the independent replay (in CI for a real task), verified GitHub facts |
| Q3 | Did any command fail, time out, or get skipped without being acknowledged? | auditor | `run` events and the IGNORED detector; the gap report's silent-failure section |
| Q4 | Which evidence discriminates between two hypotheses? | verifier, reviewer | `hypothesis.status` with the runs it cites |
| Q5 | Where did time go; which commands are slow or flaky? | auditor | `duration_ms`, `started_at`, `ended_at` on every run; the AMBIGUOUS detector for disagreeing runs |
| Q6 | Which CI runs, pull requests, commits and reviews belong to a task? | anyone | the task id in trailers and the PR body; `ci.result`; owner decisions' GitHub references |
| Q7 | After the merge, did anything regress? | release guardian | the observation plan and its post-change checks |
| Q8 | Which worker, model, tool version and session produced each claim? | owner, auditor | `actor`, `recorder` (the tool's source hash) |

The first experiment's records answered Q1 to Q8 for every scenario. None needed a trace.

## Which events are which

| Class | Events | Where they belong |
|---|---|---|
| Decisions and their evidence: durable, reviewable, never sampled | reports, criteria, roles, hypotheses, candidates, verdicts, reviews, approvals, merges, checks after the merge, refusals | the hash-chained task log on its records branch, then `dev-records/` |
| Execution facts that support decisions | recorded runs with their timings | the task log too: they are evidence for verdicts |
| Fine-grained execution telemetry | per-test timings, process trees, an agent's tool calls, token use, retries | nowhere today; only if a question needs it, and never the only evidence for a decision |
| Household runtime telemetry | none | out of scope: the runtime has its own evidence ledger, and runtime telemetry is a separate decision for the owner |

## Fit

OpenTelemetry is built for live, distributed, request-scoped tracing: SDKs, exporters, a collector and a backend, with
sampling and mutable pipelines. These records are different: tens to hundreds of events per task, reviewed in a pull
request, tamper-evident through git history, written offline in CI and on a single machine, and never sampled, because a
dropped event could be the rejection that matters.

Adopting it now would add packages (the API, the SDK, an exporter, and their dependencies), infrastructure for anything
beyond files, semantic-convention churn, sampling that could drop evidence, and no tamper evidence. The redaction rules
would also have to cover span attributes.

Version 1 of the architecture proposed deriving a trace id from the task id and a span id from the event id. The design
critique pointed out that a task lasts days or weeks, while trace backends expect request-scoped traces and limit their
duration: late spans would be dropped or split. That commitment is withdrawn. If OpenTelemetry is adopted later, the
natural mapping is one trace per worker session or per recorded command group, the task id as a resource attribute
(`guppi.agentops.task_id`), and links from spans to event ids; captured commands would also receive the W3C
`TRACEPARENT` environment variable next to `GUPPI_AGENT_TASK`. Nothing in the records has to change for that.

## When to look again

Adopt it only when a recurring question needs traces, for example:
1. workers run concurrently across machines and need live debugging;
2. per-test or per-tool-call timing is needed at volume, beyond the run durations recorded now;
3. the household runtime adopts OpenTelemetry for operational telemetry (a separate decision);
4. the CI provider emits OpenTelemetry natively and a question needs it.

Before adopting, show that a trace answers a question the records cannot, using a standard-library OTLP/JSON file export
loaded once into a collector outside CI; and state the cost in packages, infrastructure, retention and redaction. No
OpenTelemetry in CI and no endpoint secrets.
