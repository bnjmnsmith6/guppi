# O-10: the withheld cases

Fifteen cases (W01 to W15) written by a **separate author agent** that was given only the approved design (`docs/everyday/EVERYDAY-0.1-DESIGN.md`),
the Home Assistant fidelity notes, and the case format in `AUTHOR-BRIEF.md`. It was not given the source or the tests and could not run
anything. The cases are committed byte-for-byte as delivered (`cases.json`, sha256 in `cases.sha256`), in commit `d438661`, **before any
execution**; the runner (`../withheld_runner.py`) was committed before the cases existed.

**Deviation from the design's intent (7.1):** the design asked for the set to be hashed before the build. These were authored after the
implementation existed (O-10 had not been carried out; the release gate found that). The author never saw the implementation, but the
set is weaker evidence than a pre-build one, and the report says so.

| File | What it is |
|---|---|
| `cases.json`, `cases.sha256` | the frozen cases and their hash (a test fails if either changes) |
| `first_run.json` | the **first** execution, 13 of 15 met (W08, W12 not met), recorded before anything was changed |
| `results.json` | the execution after one recorded simulator fix, 14 of 15 met (W12 not met) |
| `AUTHOR-BRIEF.md` | the brief the author was given |

**Dispositions (no expectation was changed):**
* **W08 (TV input select, probe-only)**: not met on the first run. A defect in *my simulator*, not in the case or the core: a resource with no hub
  *source* (`none`) had no Home Assistant entity at all, so the command was a silent no-op and the TV never changed. In Home Assistant the entity exists
  whether or not GUPPI ingests it. Fixed in the simulator on its merits (`kernel_world.build` always creates the entity; the `none` profile just emits nothing),
  all other tests unchanged and green, then the frozen cases were run again. Met on the second run.
* **W12 (renamed entity, expected `conflicting`)**: not met on either run; the expectation stays as written. The implementation returns `unchanged`.
  The author's derivation assumes the device "obeys anyway" after the rename, but the fidelity notes it was given (a call to a renamed or missing
  entity is a silent no-op, 200 with nothing dispatched) mean the lamp never turns on, the probe reads `off`, and `unchanged` is the correct verdict.
  I judge this an error in the case, not a defect in the implementation. It is recorded as a miss rather than corrected, and the owner may judge otherwise.
