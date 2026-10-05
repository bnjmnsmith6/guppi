# Development records

Data only: no code, nothing executable, nothing the GUPPI runtime reads. CI (`agentops ci-check`) checks the shape of
this directory on every pull request and push.

- `agent-ops/tasks/<task-id>.jsonl`: one hash-chained log per task (`guppi.agentops.event/1`,
  docs/agent-ops/event-schema.md). A committed log is only ever extended: CI fails a change that rewrites, truncates or
  deletes one (an owner-approved expunge of a leaked body is the one exception). During a task the canonical log lives
  on the branch `agent-ops/records/<task-id>`; a records-only pull request brings it here once the task ends.
- `agent-ops/experiment-01-results.json`: the attack table and controls of the first experiment
  (docs/agent-ops/experiment-01.md), produced by `python3 -m agent_ops.experiment.run` from `tools/`.

Every log here today is **synthetic**: the first experiment's incident in a throwaway sandbox repository, with a
labelled synthetic owner. None describes a change to GUPPI. Read one with `python3 tools/agentops.py --store
local:dev-records/agent-ops status --task <task-id>`, or replay them all with `validate`.
