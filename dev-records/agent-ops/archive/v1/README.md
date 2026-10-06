# Archive: rules v1

`T-20261005-11e0a1.jsonl` is the live seven-role run of experiment 01 (docs/agent-ops/experiment-01.md): Claude
subagents played every worker role through `tools/agentops.py` on a throwaway sandbox repository, with a labelled
synthetic owner. It was recorded under **rules v1**, which the final simplification round replaced with **rules v2**
(docs/agent-ops/architecture.md section 17). Three things in it are no longer accepted:

- **Checkout evidence.** The reproduction, the implementer's claim support and the post-merge regression check are runs
  in a worker's own checkout. Under v2 only an export the controller builds from git objects in a fresh clone counts
  as evidence; a checkout run is a diagnostic.
- **A transcribed merge.** The synthetic owner's merge was recorded as a `merge` owner decision. Under v2 no agent
  records a merge: MERGED rests on a `merge.observed` event, which the release guardian (in a real task, the GitHub
  verifier principal) writes from what it observes.
- **Output tails.** Its runs keep the last part of each command's output: pytest output from the sandbox, scanned
  clean. Under v2 a run keeps only the output's size, line count and sha256.

So the log is kept as history, unchanged: it is not regenerated and not edited. `tools/agent_ops/policy.py` pins it by
sha256 (the archive accepts nothing else). CI checks its hash chain and scans every event for secrets and personal
data. It never replays it under v2 and fails any change that edits or deletes
it. Its outcome under v1 (CLOSED, every role acting through the CLI) is reported in experiment-01.md.
