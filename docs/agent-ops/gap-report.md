# The Observability Gap Report, `guppi.agentops.gap_report/1`

The Observability Auditor's question: **if this failure occurred silently in production, what evidence would we wish had
existed?** The report answers it for the task's records (could the change be reconstructed?) and for the product (what
would have shown the failure?). It is a `gap.report` event; `gaps.validate` enforces the rules below, and the recorder
refuses a report that breaks them. `gaps.generate` fills every section a detector can check; the auditor adds judgement.

## Shape

```json
{
  "schema": "guppi.agentops.gap_report/1",
  "task_id": "T-...", "log_head": {"seq": 33, "event_id": "..."},
  "auditor": "agent:auditor", "generator": "<sha256 of the tool's source>",
  "sections": [{"name": "silent_failures", "title": "...", "checked": true, "coverage": "mechanical", "findings": ["F2"]}],
  "findings": [{"id": "F2", "section": "silent_failures", "detector_id": "G-SIL-03", "basis": "mechanical",
                "event_ids": ["..."], "question": "What happened after the failure that nobody acknowledged?",
                "competing_explanations": ["the worker did not notice", "the worker judged it irrelevant without saying so"],
                "consequence": "work continued on an unexplained failure"}],
  "recommendations": [{"id": "R1", "resolves": ["F2"], "status": "proposed", "scope": "dev_records",
                       "question_resolved": "...", "signal": {"where": "...", "emitted_when": "...", "example": "..."},
                       "expected_value": {"decision_affected": "...", "ordinal": "changes_a_decision"},
                       "cost": {"events_per_task": 1, "bytes_per_task_est": 200, "sensitive_risk": "none"},
                       "acceptance_test": "...", "requires_owner_kernel_proposal": false}]
}
```

## Sections

Every section is present, in this order, and says whether it was checked, so "nothing found" is never confused with
"never looked".

| Section | What it asks | Detectors |
|---|---|---|
| `reconstruction` | what could not be reconstructed | G-REC-01 a cited event is missing; G-RED-01 an event was withheld for sensitive content |
| `missing_correlation` | missing correlation ids | G-COR-01 a run without the task id in its environment |
| `ambiguous_evidence` | evidence that existed but was ambiguous | G-AMB-01 runs of the same tree disagree on a criterion |
| `silent_failures` | failures that occurred silently | G-SIL-01 no test collected (exit 5, or an empty run); G-SIL-02 criterion tests skipped; G-SIL-03 a failure nobody acknowledged |
| `unknown_state` | unknown worker or tool state | G-WHO-01 no session; G-WHO-02 no tool or model |
| `missing_environment` | missing environment or version information | G-ENV-01 a run without interpreter or pytest version |
| `unordered` | events that could not be causally ordered | G-ORD-01 timestamps that go backwards along the log |
| `unlinked_tests` | tests that ran but were not linked to a claim | G-LNK-01 a run no claim, criterion, verdict or check cites |
| `unsupported_claims` | claims without supporting evidence | G-CLM-01 a claim citing no run of the candidate; G-CLM-02 a claim a run contradicts |
| `product` | the auditor's question about production | judgement only: the earliest observable symptom and where it would have surfaced |

A finding raised by a detector that someone has validly disposed of keeps its place in the report, with a
`disposition` field naming the disposal (`{"key", "event_id", "disposition"}`), so a reader sees both the question and
who answered it.

## Rules

- A finding in `ambiguous_evidence`, `unordered` or `silent_failures` names at least two competing explanations: the
  report says what is uncertain, not only that something is.
- Every recommendation resolves at least one finding of the same report, and states the question it resolves, the signal
  it adds (where, when, an example), its expected value (`changes_a_decision`, `speeds_diagnosis` or `confirmatory`), its
  cost (events and bytes per task, sensitive-data risk), its scope (`dev_records`, `ci`, `product_tests`,
  `product_runtime`), and a test that would show it worked.
- A recommendation is only ever `proposed`. Adopting it is a separate task with its own criteria, reviewed like any change.
  A recommendation that would instrument `src/guppi/kernel` must say `requires_owner_kernel_proposal: true`: the kernel
  changes only on the owner's decision.
- The aim is to resolve uncertainty, not to add volume: a signal no later finding or verdict ever cites is a candidate for
  removal (an effectiveness ledger is specified, not built).

## In the first experiment

The honest run's mechanical sections are all clean. Its judgement section asks what would have shown, without CI, that a
reading exactly at its TTL was treated as fresh, and proposes one structured record at the boundary (`product_runtime`,
in the synthetic sandbox). The first report the tool generated found a real gap in the experiment harness: the worker that
transcribes owner decisions wrote the first event without a session id (G-WHO-01). The harness was fixed.
