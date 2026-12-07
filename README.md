# guppi

GUPPI is a local-first, evidence-driven personal AI orchestrator for household intelligence, automation, anomaly detection, and agent coordination. It is written in Python and is meant to run on hardware the household controls. This repository is a synthetic-data research prototype, not a production-ready or authenticated evidence system. Current work is Experiment 02 (the expectation contract). Experiment 01 and the agent-ops foundation v1 are already merged.

## Status: Experiment 02 - the expectation contract (Milestone B; B-F2-5 complete)

Experiment 02 adds, outside the kernel, a declared and versioned expectation ("real power cannot exceed V x I + 25 W"). Its
typed assessments are CONSISTENT, CONTRADICTED or UNEVALUABLE, and they find a silent change of meaning that no single
observation reveals. Report: `docs/experiments/02-expectation-contract.md` (first slice, merged).

B-F2-5 adds an eligibility gate, also outside the kernel: a pure, read-only, monotonic research signal that reports when an
answer the kernel serves as actionable rests on a contradicted, unchecked or uncorroborated interpretation. It can never make
anything actionable, and nothing consumes it. Report: `docs/experiments/02-eligibility-gate.md` (complete as a synthetic research slice; merged in PR #4). The B-F2-3
proposal (`docs/experiments/02-proposal-b-f2-3.md`) is a proposal only. Reproduce every number with
`python3 tools/exp02_report.py`.

## Agent-ops foundation v1 (complete, merged in PR #6)

A development-control layer under `tools/agent_ops/` for untrusted coding workers: a task is complete only with
independent acceptance evidence against explicit criteria plus the owner's verified decision. It runs nothing on its
own, grants no agent merge authority, imports nothing from `guppi`, and v1 ends at APPROVED (the owner merges in
GitHub). It is complete; no further hardening round is planned. Start with `docs/agent-ops/handoff.md`, which also
lists the repository controls the owner requires before any Grokbot phase 1.

## Experiment 01 - the evidence contract (Milestone A, merged)

The architecture in `docs/research/` is treated as a hypothesis. The first experiment tests only the
evidence contract (raw ledger, provenance, state projection, quarantine) against synthetic sources.
Nothing here talks to a real device and nothing depends on an LLM.

**This is a synthetic-data research prototype, not a production-ready or authenticated evidence system.** Its ledger is not
authenticated, its adapters are not deployed immutably, its mapping-validity bounds may rest on operator assertions, and its
`actionable` flag is a research signal that nothing consumes. The requirements for any live consequential use are listed in
the report's "Milestone A close-out" section.

```
python3 -m pip install pytest      # the only dependency (dev only)
python3 -m pytest -q               # deterministic: fake clock, fixed fixtures, seeded randomness
python3 tools/mutation_check.py    # optional, ~30 min on 4 CPUs: breaks the code on purpose and checks the tests notice
```

Protocol, results and failed assumptions: `docs/experiments/01-evidence-contract.md` (Milestone A) and
`docs/experiments/02-expectation-contract.md` (Milestone B).
