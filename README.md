# guppi

GUPPI is a local-first, evidence-driven household AI. It is built to keep apart what was **observed**, what is only
**inferred**, and what was **commanded** versus what physically happened.

**Today it is offline and simulated only.** Nothing in this repository connects to Home Assistant, holds credentials,
scans a network, pairs with or controls a device, or sends household information anywhere. All data is synthetic.
No merge or passing test authorizes live use.

## What is on `main` (`2154d80`, 2026-12-16)

`docs/STATUS.md` is the single source of truth for status, open owner decisions and recorded limitations.

| Milestone | What it does | Status |
|---|---|---|
| Experiment 01: evidence kernel | raw ledger, provenance, state projection, quarantine | merged (PR #1); synthetic research prototype |
| Experiment 02: expectation contract and eligibility gate | declared expectations find silent changes of meaning; a read-only gate flags answers that rest on contradicted or unchecked interpretations | merged (PR #2, #4); B-F2-3 corroboration merged (PR #5), Headline 2 falsified as registered |
| Agent-ops foundation v1 | development controls for coding workers; ends at owner approval | complete (PR #6, #7) |
| Everyday 0.1 | simulated TV, lamp, door-lock read-state and lookup | complete, simulation only (PR #9, #10); AC1 release exception and W12 recorded |
| DI-0: offline Device Intelligence | device inventory from synthetic snapshots | merged (PR #15); DI-AC5 formally unmet; R3, R4, R7 limitations |
| DI-1 / M1: offline awareness | recognize devices, replay snapshots, timelines, template-checked explanations | closed (PR #20 to #26); W08 withheld miss stands |
| DI-2: offline household awareness | rooms and devices, staleness, conflicts, "is it on?", "what changed?" | on `main` (PR #36, #45, #44, #50, #51) |
| DI-3: offline observation tracking | silence across snapshots, command follow-ups (always "Outcome unverified"), power basis | on `main` (PR #42, #43, #50) |
| R0: TV read-only status, first slice | HA sender and signing, receiver, adapter, gate-exception checker, runbook | on `main` (PR #27 to #45; PR #34), offline and fixture-only; no gate entry, no connection |
| Adversarial suite and refused-step fix | 57 trick cases for DI-2 and DI-3; a refused snapshot is no longer listed as a reported change | merged (PR #50, #51) |

Example of the core rule: a TCL Google TV Cast session reporting `playing` is not independent proof that the TV is on.
M1 leaves TV power unknown, and "probably on" appears only as a labeled inference.

## Tests

```bash
python3 -m pip install pytest      # the only dependency (dev only)
python3 -m pytest -q -p no:cacheprovider   # deterministic: fake clock, fixed fixtures, seeded randomness
```

On `main` at `26f7461` (2026-12-27) the full suite is **7,697 tests, all passing on Python 3.11**. CI runs pytest and pyflakes.

## Limits

- Synthetic data only; nothing has been tried on a real home or a real Home Assistant export.
- Recorded exceptions and limitations (Everyday 0.1 AC1/AC3/W12, DI-0 DI-AC5 and R3/R4/R7, M1 W08, R0 C28/K-R0-10,
  DI-3 section 7) are kept as recorded in `docs/STATUS.md`.
- The evidence kernel is frozen. Live integration and live actions are not started and need the owner's explicit approval.

## License

GUPPI is licensed under the Apache License 2.0. See `LICENSE` and `NOTICE`. Copies taken before this change were under the MIT License.
