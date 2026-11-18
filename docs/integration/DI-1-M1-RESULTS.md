# DI-1 / M1 (offline awareness): results

**Status:** offline and simulated only. Synthetic snapshots, a simulated owner, no Home Assistant, no network, no devices, no household
data. **Not authorization for any real-world use.** Passing M1 grants nothing live: the R0 decisions, the DI-0 R4/R7 blockers and
STATUS section 6 decision 5 still gate any real data.

Spec: `docs/integration/M1-AWARENESS-SPEC.md` (sections 12 to 15 record every adopted critique and deviation).

| PR | Contents | State |
|---|---|---|
| PR 1 (#20) | snapshot format, recognition, static guard, withheld-set hash | merged (`04e2cea`) |
| PR 2 (#21) | governance manifest, `m1_world.py` harness, adapter, Bedrock red-team fixes | merged (`8935235`) |
| PR 3 (#22) | replay, timeline, D1/D2, W08 follow-up, single projection choke point | merged (`690c80e`) |
| PR 4 (#23) | inference, explanations (D3 templates), TCL acceptance, answer-level ADV cases, withheld run, this document | merged (`760ac7a`) |
| PR 4 fixes (#24) | Bedrock's red-team of #23: 8 must-fixes, the "probably" rule, PR 2 carryover (section 5) | merged (`2fb785f`) |
| Re-check polish | Bedrock's re-check of #24: 4 must-fixes and the cheap extras (section 6); the last M1 polish round | open, owner review |

## 1. Acceptance criteria (spec 8.3)

"Met" below rests on tests written by the same author as the code; no separate party has re-scored it.

| Criterion | Result | Evidence |
|---|---|---|
| **M1-AC1** TCL-1..9 | **Met.** All nine pass. Cast "playing" leaves power `unknown`; "probably on" appears only as an `INFERRED` line (since the PR 4 fixes: "The media app reports "playing"; a playing session usually means the screen is showing something, which suggests "TV A" is probably on, but nothing has confirmed its power state."; "paused" now reads "may be on"), never as an observation. | `test_m1_tcl_acceptance.py` (10 tests) |
| **M1-AC2** ADV-1..22 | **Met** for the cases as written, across PR 3 (observation level) and PR 4 (answer level). ADV-23..40 and Bedrock's ADV-41..55: see section 3. | `test_m1_adversarial_obs.py`, `test_m1_adversarial_explain.py`, `test_m1_explain.py` |
| **M1-AC3** withheld set, run once | **17 of 18 pass, 1 miss (W08).** Section 2. | `/workspace/guppi-m1-withheld/run_pr4.out` (outside the repo) |
| **M1-AC4** offline | **Met.** Whole suite green under `unshare -rn`; the DI conftest's offline guard applies. | CI and local runs |
| **M1-AC5** protected paths | **Met.** `git diff 70ecdd0 -- src/guppi/kernel src/guppi/everyday src/guppi/device_intelligence src/guppi/eligibility src/guppi/expectations src/guppi/domains src/guppi/corroboration tests/` shows only added files under `tests/device_intelligence/`; `src/guppi/sources` gains only `sim_ha_snapshot.py`. | `git diff --name-status` |
| **M1-AC6** mutations | **Partly met.** (16 mutations in PR 4, 18 in the PR 4 fixes and 20 in the re-check polish: 54 against DI-0's 171.) The PR 4 checker applied 16 mutations to `explain.py` and `infer.py`, including: "independent" without the root check, ages from the wall clock, a dropped quarantine note, a dropped carried uncertainty, "is" for stale, a dropped clock note, a first-line headline, same-device wording off, a dropped instruction flag, `observed=True` and a dropped ADV-52 mark. The pre-registered tests killed 12. Four survived (uncertainty note suppressed, owner-record subject filter removed, old gaps reported, owner text unredacted); all four are killed by tests written afterwards (`test_m1_explain_checker.py`). The spec's AC6 items for earlier PRs (replay registering a source, unavailable as off, an owner record refreshing a reading, duplicate collapse, name-keyed recognition) were not re-run as one batch in PR 4. | PR 4 description |

## 2. Withheld set (single scored run, PR 4)

The set (`cases.json`, sha256 `170a2c9e…a190`, hash committed in PR 1) was run once on the PR 4 head. W01..W16 use the PR 1
checks unchanged. W17 and W18 were prose in the set; they were translated into executable checks **after** PR 4's code was written
(disclosed: the translator knew the code).

| Case | Result |
|---|---|
| W01..W07, W09..W16 | PASS |
| **W08** | **MISS**: pair `dev:dq1`,`dev:dq3` = `SAME_ROOT_ONLY`, the set wants `CONFLICT`. DI-0's pair rules are unchanged by M1, so the miss stands. PR 3 mitigates the consequence (both devices' entities are quarantined as `IDENTITY_SHARED` and never feed an answer) but does not repair the miss. |
| W17 (TCL anchor) | PASS |
| W18 (clock ahead of receipt) | PASS: the kernel marks `timestamp_ahead_of_receipt`; the reading is `invalid`, never fresher than receipt; the answer carries `NOTE_CLOCK`. |

**What 17 of 18 supports** (bounds computed by Bedrock in its #23 review):

| Subset | Result | Clopper-Pearson 95% | Wilson 95% |
|---|---|---|---|
| All 18 | 17/18 (0.944) | 0.727 to 0.999 (one-sided lower 0.762) | 0.742 to 0.990 |
| W01..W16, truly withheld | 15/16 | 0.698 to 0.998 | 0.717 to 0.989 |

- W17 and W18 are not withheld: their checks were written after the code by someone who knew it. Only W01..W16 count as blind.
- **W08's result was known before the "run once" scored run**: PR 3 already had a "W08 follow-up". The miss was not a surprise
  of the scored run.
- If the true pass rate were 0.80, 17 or more of 18 would still happen about 1 time in 10 (p = 0.099). The run shows no gross failure
  on 18 hand-written cases; it cannot support any pass rate above about 0.73.
- The run output (`/workspace/guppi-m1-withheld/run_pr4.out`) lives outside the repo, so readers cannot re-check it from the repo.

Limit (spec 12): the withheld set was written by the same agent that implemented PR 1, from the spec and before any code, not by a
separate author.

## 3. Findings and limitations

- **Kernel same-device spike (PR 2).** The kernel has no device concept. Two unmarked sources on one device, both fresh `on`, project
  `known`, 2 agreeing sources, `actionable=True`. Kernel unchanged.
- **lamp_c pair (Bedrock fix 5).** The shipped measured + assumed pair from one entity projects, verbatim:
  `status=KNOWN, estimate=True, agreeing_sources=2, supporting=(1, 2), uncertainties=(), actionable=True`. The kernel alone would act on it.
- **Containment (PR 3).** `timeline.observe` is the single M1 caller of `kernel.project`. It recomputes actionable as kernel actionable
  AND at least 2 distinct recognition-verified device roots; an unknown root is not actionable. An AST guard enforces it (ADV-51).
  PR 4's `explain.py` reads projections only through `observe` and the flag only through `timeline.may_act`; the guard still passes.
- **Behavior change (PR 3): a single-root answer is never actionable in M1**, even a fresh measured one. M1 never acts, so this costs
  nothing offline; any future consumer must know.
- **Agreement wording.** In PR 4 "independent" appeared in one template (`OBS_IS`). It was wrong: it only meant two different
  device ids, all read through one Home Assistant export. Since the PR 4 fixes the line reads "reported X by N sources on M different
  devices", always followed by a note that all readings arrive through one hub export, so different devices are not different
  origins. It means only that N reports from M recognized devices said the same thing, not that they are independent or true. It
  appears only with the root-based flag, M >= 2, N >= M, and no uncertainties or unrecognized reasons. Same-device pairs read
  "reported … by N sources from the same device" (spike shape, lamp pair, ADV-44); a split device id is set aside with a note.
- **"probably" is uncalibrated.** It is a fixed wording rule (spec 16), not a measured probability.
- **ADV-52 (one plug feeds power and draw).** An inference read from the same device as the subject's own supporting reports carries
  `shares_root_with_subject` and says so; inferences never count as support (only `SUGGESTS`/`CONTRADICTS` exist).
- **ADV-50** (string `requires_corroboration`, target ttl above the property ttl) is refused with codes since PR 2's red-team fixes.
  Correction: PR #22's description mislabeled the "kernel reachable from tests/harness" exposure as ADV-50; that exposure is Bedrock
  bypass hole 8, still open (below).
- **DI-AC5** stays formally unmet as originally written (DI-0). **R3** stays the flagged, conservative behavior. **R4** (admission
  groups multiplied by config entries) and **R7** (aliased-list sanitize cost) remain deferred limitations with blockers before any real
  data; M1's snapshot path bounds R7's input (JSON cannot alias; node budget) but does not fix DI-0's loader.

## 4. Deferred and open (not fixed in M1)

**Open enrollment gate.** `docs/integration/di-enrollment-gate.json` (`DI-ENROLL-GATE-1`, status open) records the blockers before
DI enrollment (stage 4) or any consumer that acts on DI-registered sources. `tests/device_intelligence/test_m1_blockers.py` enforces it:

1. Kernel-roots decision (owner): the kernel learns device roots, or every acting consumer reads only through `timeline.observe` /
   `may_act`. A pinned test asserts the lamp pair is still actionable in the raw kernel; it fails the day this is fixed (a pin rather than Bedrock's strict xfail, because CI fails any xfailed test). Since the re-check polish the pin also requires the gate record to say "open" while it holds.
2. Bedrock hole 8: `m1_world.build()` takes unreviewed manifests and `world.kernel` is reachable (below).
3. The not-enrolled note stays derived from source provenance once enrollment work starts (derived since the PR 4 fixes).
4. Existing raw readers of kernel `actionable` / `kernel_actionable` / `project` / `project_all` outside M1 are reviewed for
   DI-registered sources. Since the re-check polish, the gate record itself (`raw_read_allow`) lists every read by exact fingerprint,
   none owner-approved: `eligibility/core.py` 4 (`kernel.project`, `kernel.project_all`, and two direct `projection.actionable` reads),
   `eligibility/contract.py` 2 (`self.kernel_actionable`, found only by the widened guard), `everyday/engine.py` 2,
   `everyday/kernel_reader.py` 1, `everyday/verify.py` 3, `corroboration/evidence.py` 1, `expectations/evidence.py` 1. A new or
   swapped read fails the test, and so does a listed read that disappears. The guard also counts `getattr` / `attrgetter` / `hasattr`
   with those names and aliased references. None of these paths sees DI sources today; whether they would treat a same-device pair as
   actionable is the open question.

While the gate is open, a test fails if `src/` (outside the kernel) registers a source (`register_source` or `register_sources`,
called or referenced) or marks anything DI-enrolled (dict key, keyword, attribute or subscript write, or `setattr`). The gate may be
set to "closed" only when `gate_may_close` passes: an owner decision recorded in the gate file, the same-device pin no longer holding,
and every listed raw read owner-approved or removed.

- **Bedrock hole 8:** `build()` takes any dict and `world.kernel` is reachable by tests and harness code. The choke point makes a source
  registered outside the manifest non-actionable (ADV-49), but nothing stops test code from calling the kernel directly.
- **Bedrock drift items:** no manifest schema/version pin; no hash or review marker tying the manifest to a review (only the CI
  oracle-change warning).
- **Open item for Ben (Bedrock containment 5):** before DI enrollment (stage 4) or any consumer that acts on DI-registered sources,
  either the kernel learns roots or every acting consumer goes through the same choke point.
- **Authority and Everyday paths** were outside Bedrock's inputs. The raw reads are now counted and frozen (gate blocker 4) but not
  reviewed.
- `app_name`-style attribute injection is inert (attributes are never displayed) but is not flagged; only device names are flagged.
- Determinism is checked in-process only; re-running under `PYTHONHASHSEED=0,1,2` needs a subprocess, which the offline guard forbids.
- Sizes: PR 4 adds ~460 source lines (`explain.py` 318, `infer.py` 135), above the spec's ~250 estimate; the PR 2 harness is 251 lines
  (278 with the manifest), past its 250-line budget.

## 5. PR 4 fixes (Bedrock red-team of #23)

Bedrock's review of #23 listed 8 must-fixes; all are covered by red-first tests (spec section 16 has the details):

1. "independent" dropped; agreement reads "N sources on M different devices" plus the one-export note.
2. Exact draw and threshold values (no `%g` rounding); a negative draw and a threshold of zero or below are refused.
3. The agreement headline needs zero uncertainties; uncertainty notes sit beside the headline.
4. Unknown reason codes fail closed (noted, block agreement, carried into inferences).
5. On/off labels are checked against the property type; an agreeing draw gives no conflict.
6. The oracle reads a hand-frozen, hashed `TEMPLATES.json` and checks values; the overstated spec claim is corrected.
7. This document: bounds, the 15/16 blind subset, W08 known before scoring, the agreement wording's meaning.
8. The deferral record and its three blocking tests (section 4).

Also: the "probably" rule is tightened (only "playing" with nothing carried, or a draw at least twice / at most half the threshold),
the not-enrolled note is derived from provenance (C4), and the `kernel.explain` / `kernel.events` reads go through `timeline.py`
under an extended guard. Bedrock's ADV-56..70 are reproduced as tests where they apply. The checker pass applied 18 mutations to
`explain.py` and `infer.py`: 16 killed by the pre-registered tests, 1 killed by a test added afterwards (unknown reason carried into an
inference), and 1 equivalent (`draw > threshold` in place of `draw >= 2 x threshold` after the unclear band is removed).

## 6. Re-check of #24 and the final polish

Bedrock re-checked #24 ("MET AFTER FIXES": 7 of 8 closed, must-fix 8 partial, a new draw overclaim). The polish PR, the last M1
round, fixes:

1. **A draw that carries anything says "may be".** An uncertainty, a same-device source or an unrecognized reason now gives
   `R-DRAW-POWER-WEAK` / `R-DRAW-LOW-WEAK` ("may be on/off"), never "probably" (ADV-73, ADV-73b as tests).
2. **Wider raw-read guard.** It catches `kernel_actionable`, `getattr`-style reads, `project_all` and an aliased `project`, with exact
   fingerprints kept in the gate record. The `kernel_actionable` field stays public; the guard and the choke-point guard cover it.
3. **The pin is tied to the gate** (it must say "open" while the pin holds), the entry criteria are code (`gate_may_close`, with
   self-tests), and the enrollment scan covers attribute, subscript and `setattr` writes and `register_sources`.
4. **The oracle checks structure.** The hub-export note must follow every agreement line and appear nowhere else; a "probably" line
   never carries anything; a "may be" draw line, or "may be on" from "playing", always does. The `TEMPLATES.json` note now matches its
   history, and its sha256 is pinned in `m1_answers.py`, not in a file beside it.

Cheap extras: a 1 W threshold floor and an exact-decimal check when a link is built (ADV-72, ADV-74); a note instead of silence when
a draw is estimated, stale, disputed or not exact (ADV-75); oracle value checks for a dispute of fewer than 2 reports and "may be on"
from "playing" with nothing carried (ADV-80); and a user-visible note, once per answer with any suggestion, that "probably" and "may
be" come from a fixed, uncalibrated rule of thumb.

**ADV-84 against the real kernel.** In six real-kernel scenarios (clean, clock ahead, missing time, naive time, backwards, repeated)
no per-observation reason sat on an agreement without the agreement already falling back, so the stub finding did not reproduce.
It is closed by construction anyway: the agreement line now also needs zero per-observation reasons on every observation the
answer considered.

**PR 2 carryover, basis and malformed attributes.** Both refusals already had tests: `test_m1_governance_redteam.py` (Bedrock fix 1,
ADV-42, basis required) and `test_m1_adapter_redteam.py` (ADV-43, malformed attributes). A test in `test_m1_pr4_recheck.py` points to
both.

**Checker pass.** 20 mutations to `infer.py`, `explain.py`, the blocking tests and the oracle: 18 killed by the pre-registered tests,
2 by tests added afterwards (the open-gate assertion was vacuous while the gate is open; the oracle's threshold floor had no case).

**Disclosed test edits.** `test_m1_pr4_fixes.py` (hash pinned in code; two draw fixtures given separate roots so they carry nothing;
the same-plug answer now expects "may be"), `test_m1_adv52.py` (the shared-root draw is the weak rule),
`test_m1_adversarial_explain.py` (ADV-33 expects "may be"), `test_m1_choke_point_v2.py` (catches `getattr`-style kernel reads), and
`test_m1_blockers.py` (rewritten as above). `m1_answers.py` gained the structure checks. The red tests were committed before the code.

### Known limits (M1 ends here)

- **The hub-export note is a constant.** It is true for M1's single simulated exporter, but it is not derived from routes. It lives in
  `headline_notes`, not in the headline text, so a consumer that shows only the headline drops it (ADV-76). Nothing forces
  consumers to render `headline_notes`.
- **The "not enrolled" check is a substring.** C4 matches a phrase in a free-text ledger description; a structured
  `di_enrolled: false` field would be stronger.
- **The rules are uncalibrated.** The 2x and 1/2 factors and the 1 W floor are fixed choices, not measurements.
- **Some draws stay silent.** An unknown, unavailable or invalid draw gives no draw note (its own observation line already says so).
- **Code review can still bypass the guards.** They are AST scans: computed attribute names, `exec`, and imports from outside
  `src/guppi` are not caught. Owner review stays the backstop.
- **Still open from earlier rounds:** the W08 miss; Bedrock hole 8 and the missing manifest pin and review marker; the kernel-roots
  decision (gate `DI-ENROLL-GATE-1`, open); review of the raw readers listed in section 4; AC6 only partly met (54 vs 171); in-process
  determinism only.

