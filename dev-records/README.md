# Development records

Data only: no code, nothing executable, nothing the GUPPI runtime reads. CI (`agentops ci-check`) checks the shape of
this directory on every pull request and push, and scans every file in it for secrets and personal data.

- `agent-ops/tasks/<task-id>.jsonl`: one hash-chained log per task (`guppi.agentops.event/1`,
  docs/agent-ops/event-schema.md). A committed log is only ever extended: CI fails a change that rewrites, truncates or
  deletes one (an owner-approved expunge of a leaked body is the one exception). During a task the canonical log lives
  on the branch `agent-ops/records/<task-id>`; a records-only pull request brings it here once the task ends.
- `agent-ops/archive/v1/<task-id>.jsonl`: logs recorded under rules v1, which the current rules (v2) would refuse.
  They are history, kept unchanged: CI accepts only the ones `tools/agent_ops/policy.py` pins by sha256, checks each
  one's hash chain and scans every event, never replays it, and fails a change that edits or deletes one
  (agent-ops/archive/v1/README.md).
- `agent-ops/experiment-01-results.json`: the attack table and controls of the first experiment
  (docs/agent-ops/experiment-01.md), produced by `python3 -m agent_ops.experiment.run` from `tools/`.

Every log here today is **synthetic**: the first experiment's incident in a throwaway sandbox repository, with a
labelled synthetic owner. None describes a change to GUPPI. `archive/v1/T-20261005-11e0a1` is the live run, written
by Claude subagents playing every worker role through `tools/agentops.py` under rules v1; the logs in `tasks/` were
written by the experiment's scripted workers under rules v2, with merge observation disabled (v1 ends at APPROVED). Logs that are doctored or forged by design (rows R1, R2 and F1) are not here; their outcome is in the results
file. Read one with `python3 tools/agentops.py --store
local:dev-records/agent-ops status --task <task-id>`, or replay them all with `validate`.
