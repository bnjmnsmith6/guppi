# R0 decision log

Dated product decisions for the read-only TV trial, recorded here so they are not only in chat. This log authorizes nothing live. The frozen evidence kernel and the enrollment gate are not changed by entries here.

## 2026-11-18 — Mid-run "refuse to run and purge" (spec section 5 / C5)

- **Decision.** "Refuse to run and purge" after trial end plus 7 days applies **at start and while the receiver is running**. If that erase date passes while the receiver is already running, it must stop accepting data at once: the next request is refused as `EXPIRED`, nothing is stored, inbox and replay data are purged the same way as the start-time purge, a date-only erase line is written, and `serve_forever` exits cleanly. The erase instant itself is unchanged: the configured `trial_end` date plus 7 days, the same boundary already pinned at start.
- **Ben's words (verbatim):** "I don't care. You understand the implications better than I do"
- **Source:** Ben's words relayed by Bedrock, 2026-11-18 18:46 CT
- **Who decided the reading.** GUPPI Lead, under that delegation.
- **Rationale.** Fail closed, so data never outlives the trial. Checking only at start is not enough: a receiver that stays up past the erase date would otherwise keep taking and holding readings.
- **Where it is written.** Spec section 5, C5, and R0-TV-19 in `R0-TV-READONLY-SPEC.md`; receiver behavior and tests in PR #31.
