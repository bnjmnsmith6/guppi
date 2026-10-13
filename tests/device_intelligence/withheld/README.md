# DI-0 withheld cases

Written by a **separate author agent** that was given only `DI-0-SPEC.md`, the Device Intelligence proposal, the adversarial test plan,
and `AUTHOR-BRIEF.md`. It was not given any implementation or test code (none of the implementation existed yet).

* `cases.sha256` was committed **before any DI-0 implementation code was written** and before the implementer read the cases. The cases
  stay outside the repository, unread by the implementer, until they are run once.
* The spec was amended (section 13, A1 and A2) while the author was working. The amendment was sent to the author before the set was
  frozen. The author reports that it changed no case.
* Process note from the author: besides the permitted JSON parse check, the author used one `python3` string replacement to add a line
  to `author_note`. Recorded as a deviation from the brief; it does not affect independence.
* Reported by the author at hand-back: 20 cases, 44,954 bytes, 13 ambiguities (questions the spec did not settle; they are reported with
  the results, not resolved silently).

## The run (DI-AC3)
* Cases copied in and hash-verified after the implementation commit `f83e431`; run **once** against that commit.
* **First run: 20 of 20 met.** Recorded in `first_run.json` (frozen by `first_run.sha256`) before anything else was looked at.
  `results.json` holds the current run; `test_di_withheld.py` fails if the implementation's results ever drift from it.
* The author's 13 ambiguities are listed in `cases.json` and answered (as implemented, for the owner to confirm or change) in
  `docs/integration/DI-0-RESULTS.md`.
