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
| PR 4 | inference, explanations (D3 templates), TCL acceptance, answer-level ADV cases, withheld run, this document | open, owner review |

## 1. Acceptance criteria (spec 8.3), honestly scored

| Criterion | Result | Evidence |
|---|---|---|
| **M1-AC1** TCL-1..9 | **Met.** All nine pass. Cast "playing" leaves power `unknown`; "probably on" appears only as an `INFERRED` line ("That suggests "TV A" is probably on, but nothing has confirmed its power state."), never as an observation. | `test_m1_tcl_acceptance.py` (10 tests) |
| **M1-AC2** ADV-1..22 | **Met** for the cases as written, across PR 3 (observation level) and PR 4 (answer level). ADV-23..40 and Bedrock's ADV-41..55: see section 3. | `test_m1_adversarial_obs.py`, `test_m1_adversarial_explain.py`, `test_m1_explain.py` |
| **M1-AC3** withheld set, run once | **17 of 18 pass, 1 miss (W08).** Section 2. | `/workspace/guppi-m1-withheld/run_pr4.out` (outside the repo) |
| **M1-AC4** offline | **Met.** Whole suite green under `unshare -rn`; the DI conftest's offline guard applies. | CI and local runs |
| **M1-AC5** protected paths | **Met.** `git diff 70ecdd0 -- src/guppi/kernel src/guppi/everyday src/guppi/device_intelligence src/guppi/eligibility src/guppi/expectations src/guppi/domains src/guppi/corroboration tests/` shows only added files under `tests/device_intelligence/`; `src/guppi/sources` gains only `sim_ha_snapshot.py`. | `git diff --name-status` |
| **M1-AC6** mutations | **Partly met.** The PR 4 checker applied 16 mutations to `explain.py` and `infer.py`, including: "independent" without the root check, ages from the wall clock, a dropped quarantine note, a dropped carried uncertainty, "is" for stale, a dropped clock note, a first-line headline, same-device wording off, a dropped instruction flag, `observed=True` and a dropped ADV-52 mark. The pre-registered tests killed 12. Four survived (uncertainty note suppressed, owner-record subject filter removed, old gaps reported, owner text unredacted); all four are killed by tests written afterwards (`test_m1_explain_checker.py`). The spec's AC6 items for earlier PRs (replay registering a source, unavailable as off, an owner record refreshing a reading, duplicate collapse, name-keyed recognition) were not re-run as one batch in PR 4. | PR 4 description |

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
- **"independent"** appears in exactly one template (`OBS_IS`), used only when the root-based flag holds; same-device pairs read
  "reported … by N sources from the same device" (spike shape, lamp pair, ADV-44); a split device id is set aside with a note.
- **ADV-52 (one plug feeds power and draw).** An inference read from the same device as the subject's own supporting reports carries
  `shares_root_with_subject` and says so; inferences never count as support (only `SUGGESTS`/`CONTRADICTS` exist).
- **ADV-50** (string `requires_corroboration`, target ttl above the property ttl) is refused with codes since PR 2's red-team fixes.
  Correction: PR #22's description mislabeled the "kernel reachable from tests/harness" exposure as ADV-50; that exposure is Bedrock
  bypass hole 8, still open (below).
- **DI-AC5** stays formally unmet as originally written (DI-0). **R3** stays the flagged, conservative behavior. **R4** (admission
  groups multiplied by config entries) and **R7** (aliased-list sanitize cost) remain deferred limitations with blockers before any real
  data; M1's snapshot path bounds R7's input (JSON cannot alias; node budget) but does not fix DI-0's loader.

## 4. Deferred and open (not fixed in M1)

- **Bedrock hole 8:** `build()` takes any dict and `world.kernel` is reachable by tests and harness code. The choke point makes a source
  registered outside the manifest non-actionable (ADV-49), but nothing stops test code from calling the kernel directly.
- **Bedrock drift items:** no manifest schema/version pin; no hash or review marker tying the manifest to a review (only the CI
  oracle-change warning).
- **Open item for Ben (Bedrock containment 5):** before DI enrollment (stage 4) or any consumer that acts on DI-registered sources,
  either the kernel learns roots or every acting consumer goes through the same choke point.
- **Authority and Everyday paths** were outside Bedrock's inputs; whether they read kernel `actionable` for DI sources is unchecked.
- `app_name`-style attribute injection is inert (attributes are never displayed) but is not flagged; only device names are flagged.
- Determinism is checked in-process only; re-running under `PYTHONHASHSEED=0,1,2` needs a subprocess, which the offline guard forbids.
- Sizes: PR 4 adds ~460 source lines (`explain.py` 318, `infer.py` 135), above the spec's ~250 estimate; the PR 2 harness is 251 lines
  (278 with the manifest), past its 250-line budget.
