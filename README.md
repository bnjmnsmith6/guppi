# guppi
A local-first, evidence-driven personal AI orchestrator for household intelligence, automation, anomaly detection, and agent coordination.

## Status: Experiment 01 - the evidence contract

The architecture in `docs/research/` is treated as a hypothesis. The first experiment tests only the
evidence contract (raw ledger, provenance, state projection, quarantine) against synthetic sources.
Nothing here talks to a real device and nothing depends on an LLM.

```
python3 -m pip install pytest      # the only dependency (dev only)
python3 -m pytest -q               # deterministic: fake clock, fixed fixtures, seeded randomness
python3 tools/mutation_check.py    # optional, ~8 min on 4 CPUs: breaks the code on purpose and checks the tests notice
```

Protocol, results and failed assumptions: `docs/experiments/01-evidence-contract.md`.
