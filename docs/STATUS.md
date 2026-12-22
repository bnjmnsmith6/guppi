# GUPPI current status

The single record of what exists today. It is updated in the pull request that changes status, and each row cites its
own pull request. Historical reports keep their original status text and conclusions and are never rewritten. Where git
and a document disagree about what is merged, git is right.

**Status: proposed, 2026-10-09.** Facts below are as of `main` at `2154d80` (merge of PR #51), 2026-12-16; no pull request is open at that commit. Rows not touched since then keep the date they cite: the DI-0 re-verification is as of `c21bf9c` (PR #15), 2026-11-14; the DI-1 / M1 rows as of `9dc17a8` (PR #26), 2026-11-18. Section 7 was re-observed on GitHub on 2026-12-19.

**Adoption.** This record and `docs/VISION.md` become **Adopted** automatically upon the owner's explicit approval and
merge of PR #8. Before those conditions are met, they remain proposed. No follow-up status edit is required to
establish adoption.

## 1. Work

| Work | Status | Merge | Record |
|---|---|---|---|
| Experiment 01, the evidence contract (Milestone A) | closed as a synthetic research prototype; the requirements for live consequential use are all unmet | PR #1 (`14955bf`) | `docs/experiments/01-evidence-contract.md` |
| Milestone A follow-up FW-1 to FW-9 | decided or approved, not implemented (section 3) | — | `01-evidence-contract.md`, "Scoped future work" |
| CI | in place: pytest and pyflakes (PR #3); agent-ops record check (PR #6) | PR #3 (`8ed4b46`), PR #6 (`d0937bf`) | `.github/workflows/tests.yml` |
| Experiment 02, B-F2-1 and B-F2-2 (Milestone B, first slice) | merged | PR #2 (`49342f0`) | `docs/experiments/02-expectation-contract.md` |
| Experiment 02, B-F2-5, the eligibility gate | complete as a synthetic research slice (owner close-out, 2026-10-04); nothing consumes the gate | PR #4 (`21d815b`); close-out record in PR #6 (`d0937bf`) | `docs/experiments/02-eligibility-gate.md` |
| Experiment 02, B-F2-3 v1, independent corroboration (Part A) | merged. **Headline 2 falsified as registered.** Two flagged queries await the owner. No owner close-out is recorded. See section 2. | PR #5 (`0296ad9`) | `docs/experiments/02-independent-corroboration.md` |
| B-F2-3 Part B, the authorization boundary | proposal only, deferred to authority work | — | `docs/experiments/02-proposal-b-f2-3.md` |
| B-F2-4 and the broader Milestone B contract | proposed, not started | — | `02-expectation-contract.md` |
| Investigation contract (DR Milestone C) | research only, not started | — | `docs/research/` |
| Agent-ops foundation v1 | complete (owner close-out, 2026-10-06); ends at APPROVED; merge observation disabled | PR #6 (`d0937bf`), PR #7 (`ee32537`) | `docs/agent-ops/handoff.md` |
| Grokbot phase 1 | the repository controls are in place (observed 2026-12-19, section 7): a separate Write account (`guppi-grokbot`, no admin), an active `Main` ruleset (owner/code-owner review, `test` check, no bypass), CODEOWNERS on `main`, and an active `agent-branches` ruleset blocking deletion and force pushes on `agent/**`, `agent-ops/records/**` and `claude/**`. No tag ruleset exists. A synthetic practice task merged as PR #19 (`70ecdd0`), and since then agent work has been delivered only as pull requests that the owner approves. Approving a pull request authorizes nothing live. | PR #16 (`42ec07b`), PR #18 (`2aca3ee`), PR #19 (`70ecdd0`) | `docs/agent-ops/handoff.md`; this record, section 7 |
| Canonical vision | proposed (draft 5). Becomes adopted automatically upon the owner's explicit approval and merge of PR #8; before then it remains proposed. No follow-up status edit is required. | — | `docs/VISION.md` (PR #8) |
| GUPPI Everyday 0.1 | **complete, for simulation only** (owner close-out after the merge of PR #10). Scope as given by the owner (2026-10-08): a simulated Home Assistant adapter, living-room TV power and input, living-room lamp on/off, front-door lock read-state only, and a typed current-information lookup seam with no live call. Design P2 and the simulation-only decisions O-1 to O-13 are adopted. **No live device, credential, network operation or door-lock command exists, there are no automatic retries, the evidence kernel is unchanged, and nothing here grants real-device authority.** **Recorded exceptions, unchanged:** AC1 is met for the 84 registered cases but not fully if the independent withheld set is included (13/15, then 14/15 after a simulator repair): an **accepted release exception**, not a passing result. The one remaining miss, W12, is accepted by the owner as a test-author oracle error (its frozen expectation stands). AC3 was falsified on an earlier head, corrected before merge, and is recorded as such. Details: `docs/everyday/EVERYDAY-0.1-ACCEPTANCE.md`, sections 3a to 3c. **Every decision about live use stays open** (section 6, decisions 1 to 5 and 8). | design: PR #9 (`0d012c2`); implementation: PR #10 (`1238eb4`) | `docs/everyday/EVERYDAY-0.1-DESIGN.md`, `docs/everyday/EVERYDAY-0.1-ACCEPTANCE.md` |
| R0, first read-only Home Assistant decision package | merged as a proposal only (2026-10-13). It decides nothing; every owner decision in it stays Open. Nothing in it implements an integration, acquires a credential, or connects a device. Section 12 (2026-11-18) records what M1 changes for R0 and is still a proposal. | PR #12 (`a2bdc54`); later updates in PR #13 (`3dcce53`), PR #14 (`fa7ccae`) and the M1 wrap-up PR | `docs/integration/R0-READ-ONLY-HA-DECISION-PACKAGE.md` |
| Device Intelligence proposal and adversarial test plan | merged as a proposal only (2026-10-13). Nothing in it is adopted. | PR #13 (`3dcce53`), PR #14 (`fa7ccae`) | `docs/integration/DEVICE-INTELLIGENCE-PROPOSAL.md`, `docs/integration/DEVICE-INTELLIGENCE-ADVERSARIAL-TEST-PLAN.md` |
| DI-0, offline Device Intelligence | merged, offline and simulated only. Independently re-verified on current `main` at `c21bf9c` (2026-11-14, network off): 2,654 repo tests passed, 462 Device Intelligence tests passed, 169 of 171 mutants killed, 2 equivalent (M38, M76). **DI-AC5 stays formally unmet as originally written.** R3 stays the flagged, conservative behavior. R4 and R7 remain deferred limitations and must be fixed before any real data is ingested. Passing DI-0 grants nothing live. | PR #15 (`c21bf9c`) | `docs/integration/DI-0-SPEC.md`, `docs/integration/DI-0-RESULTS.md` |
| DI-1 / M1 (offline awareness) | **complete, offline and simulated only** (all four PRs merged by the owner). Synthetic snapshots and a simulated owner only: no Home Assistant, network, devices or household data. Cast "playing" leaves TV power `unknown`; "probably on" appears only as a labeled inference. Withheld set: 17 of 18 (W08 miss stands). Single-root answers are never actionable in M1. Bedrock's red-team of #23 found 8 must-fixes; the fixes merged in PR #24 (`2fb785f`); the wrap-up in PR #25 (`dfbf86c`); Bedrock's re-check fixes in PR #26 (`9dc17a8`). **M1 is closed.** Open items are in section 3. **Grants nothing live.** | PR #20 (`04e2cea`), PR #21 (`8935235`), PR #22 (`690c80e`), PR #23 (`760ac7a`); fixes PR #24 (`2fb785f`), PR #25 (`dfbf86c`), PR #26 (`9dc17a8`) | `docs/integration/M1-AWARENESS-SPEC.md`, `docs/integration/DI-1-M1-RESULTS.md` |
| R0 TV read-only status (first R0 slice) | **on `main`; code offline and fixture-only.** The receiver (R0-PR2, PR #31) and the adapter (R0-PR3, PR #33; R0-PR3b, PR #35) landed through the HH-44 owner-decision PR #40, carried to `main` by PR #45 (`f316337`, 2026-12-07) together with its follow-ups (lock through the held folder, check-home, adapter pins). The R0-PR1 follow-up landed as PR #34 (`30cef41`, 2026-12-05). Already on `main`: the build spec (PR #27), the owner runbook and go-live checklist (PR #28), the HA sender and signing (R0-PR1, PR #29), the gate-exception checker (PR #30) and its single-source `owner_words_source` follow-up (PR #37), and the Path A owner decision (PR #32). On 2026-11-18, relayed: the owner said the recommended defaults are OK for setup choices C1 to C14 — source, verbatim: "Ben's words relayed by Grok Bot, Nov 18 2026 1:45 PM CT (relayed, not seen directly by GUPPI Lead)". **No gate entry exists** (`docs/integration/di-enrollment-gate.json` is `open` with no owner entry). No live connection, credential or household data. Named limitation C28 (K-R0-10) stands (section 3). **Authorizes nothing live**; going live is a separate owner sign-off (runbook). | PR #27 (`4b39b35`), PR #28 (`122deee`), PR #29 (`af93d98`), PR #30 (`c35d2dd`), PR #32 (`4b4e61e`), PR #37 (`2588fba`), PR #34 (`30cef41`), PR #45 (`f316337`, carrying #40, #31, #33, #35) | `docs/integration/R0-TV-READONLY-SPEC.md`, `docs/integration/R0-TV-OWNER-RUNBOOK.md`, `docs/integration/R0-DECISION-LOG.md` |
| DI-2 (offline household awareness) | **on `main`, offline and synthetic only.** Spec and adversarial test plan: PR #36 (`03f7000`). The implementation (PR #38) first merged into its stacked base (`990ebc8`); PR #39 was closed and its commits reached `main` through PR #40, landed by PR #45 (`f316337`). Follow-up fix (spec 4.3/4.4 match the code, mutation gaps closed): PR #44 (`3584037`). Adversarial suite (tests only, 57 cases): PR #50 (`84fcf59`). Refused-step fix (a refused snapshot is no longer listed as a reported change): PR #51 (`2154d80`), `answers.py` only; M1's `timeline.py` and `explain.py` unchanged. Known tradeoff from #51: if a reading first goes stale on a refused step, "became too old" is not listed there, nor re-listed at a later accepted step while it stays stale. Withheld set 10/10, same author (a drift check only). **Grants nothing live.** | PR #36 (`03f7000`), PR #38 (`990ebc8`), PR #45 (`f316337`, carrying #40), PR #44 (`3584037`), PR #50 (`84fcf59`), PR #51 (`2154d80`) | `docs/integration/DI-2-SPEC.md`, `docs/integration/DI-2-ADVERSARIAL-TEST-PLAN.md`, `docs/integration/DI-2-RESULTS.md` |
| DI-3 (offline observation tracking: silence, command follow-ups, power basis) | **on `main`, offline and synthetic only.** Spec, plan and held-back cases (PR #42) and `tracking.py` (PR #43) merged at `7991547`. Command follow-ups are always "Outcome unverified"; a Cast "playing" session is never separate evidence that the TV is on. Held-back cases 10/10, same author. Adversarial suite: PR #50 (`84fcf59`). Known limitations (DI-3 results, section 7) in section 3. **Grants nothing live.** | PR #42, PR #43 (`7991547`), PR #50 (`84fcf59`) | `docs/integration/DI-3-SPEC.md`, `docs/integration/DI-3-ADVERSARIAL-TEST-PLAN.md`, `docs/integration/DI-3-RESULTS.md` |
| License | Apache-2.0, with `NOTICE` ("Copyright 2026 Ben Smith", kept as is by the owner). Replaced MIT (PR #48); copies taken during the MIT window stay MIT. | PR #48 (`d800f7e`), PR #49 (`d8b18f8`) | `LICENSE`, `NOTICE` |
| Read-only live integration (D1 step 3) | not started | — | `docs/VISION.md`, section 14 |
| Tightly scoped low-risk live actions (D1 step 4) | not started | — | `docs/VISION.md`, section 14 |
| Parts of the vision with no place in the order yet | unplaced | — | `docs/VISION.md`, section 14 |

## 2. B-F2-3 v1: results that matter

B-F2-3 v1 (independent corroboration) is merged but not closed by the owner. Its report records:

- **Headline 2 is falsified as registered.** WC-12, an exact echo of the CW-3 lagged by 10 samples, was
  **corroborated** in 2 queries (WC-12/0 and WC-12/1). R-5's registered hypotheses cover lags 1 to 9 only. This limit
  was recorded as PR-2 before the run, and the blind author predicted exactly this outcome. Version 1 is not changed.
- **Headline 1 holds:** no wrong meaning was corroborated outside a declared mode.
- **Integrity holds:** evaluation wrote nothing, every assessment id reproduced on a fresh replay, and no inadmissible
  reference changed a Standing.
- **Withheld run:** all 150 queries produced exactly the outcome the blind author pre-registered (150 of 150).
- **The two flagged queries (await the owner's judgement):**
  - **WC-30/0:** a 2 s dip to 80 % exactly at the sample instant, with correct meanings. It is CONTRADICTED, a false
    contradiction.
  - **WC-29/1:** the same dip with the plan's NP wrong by 25 %. The dip cancels the error, so the cross assessment
    corroborates, while B-F2-1 makes the sample's Standing CONTRADICTED.
  - The runner flagged both as "known violations". Both were mapped before the run to the declared mode
    `undetected_level_change`, so the results follow the registered text. If the owner reads "known violation" as any
    violation in the truth, these two also falsify as registered.
- **Nothing the authorization protects changed:** B-F2-5, B-F2-1/B-F2-2 and Milestone A are unchanged, the central
  kernel diff is empty, and an independent meter never makes a denied projection eligible.

## 3. Unfinished follow-up work

**B-F2-3**
- **Owner close-out:** not recorded. It includes the judgement on WC-29/1 and WC-30/0.
- **PR-2 (lag-10 echo):** open. The owner chooses between extending R-5's sample and rank lags beyond 9, which needs a
  new simulation of the genuine false-refusal rate, or declaring long-lag exact echoes an accepted mode. Not done.
- **PR-3:** the LIMIT probe expects `target_shared`, while E-1's order gives `input_missing`. Fix the probe's expected
  code, or check I-4 before step 1. Not done.
- **Cost:** restrict `standing_at`'s B-F2-1 evaluation to the subject's own sample. This needs an expectations-API
  change. Not done.
- **Version 2:** all of the above is proposed, not authorized.
- **Part B, the authorization boundary:** proposal only (decision 11 in `02-proposal-b-f2-3.md`).

**Milestone B**
- **B-F2-4** (change-point bracket and an unapplied proposed split) and the broader contract (threshold, deadline,
  conflict, contextual-baseline and change-point engines): proposed, not started, not authorized.

**Milestone A (FW-1 to FW-9)**, all in `01-evidence-contract.md`, "Scoped future work":
- FW-1 numeric invalid-report rule: decided, not implemented.
- FW-2 two calibration points: approved, not implemented.
- FW-3 atomic mapping supersession: approved, not implemented.
- FW-4 resource revisions and FW-5 verified validity bounds: approved, not implemented.
- FW-6 authenticated ingestion, FW-7 immutable adapter deployment, FW-8 scaling: scoped, not implemented.
- FW-9 validate the CW-3 delivery bound: not done.
- The requirements for live consequential use remain all unmet.

**DI-1 / M1 (offline awareness)**, details in `docs/integration/DI-1-M1-RESULTS.md`:
- **W08 withheld miss:** two registry devices sharing a strong identity get DI-0 pair status `SAME_ROOT_ONLY` where the set wants
  `CONFLICT`. M1 quarantines both devices' entities (`IDENTITY_SHARED`), which limits the effect. The miss is not repaired, and DI-0's pair rules are unchanged.
- **Bedrock hole 8:** the harness `build()` accepts any dict and the kernel object is reachable from test and harness code. A source
  registered outside the manifest cannot make an answer actionable (ADV-49), but nothing stops test code calling the kernel directly.
  Also open: no manifest schema or version pin, and no review marker on the manifest.
- **Kernel-roots decision (owner):** the frozen kernel has no device concept. A same-device pair projects `known`, 2 agreeing,
  `actionable=True` (the PR 2 spike, and the shipped lamp_c measured-plus-assumed pair). M1 contains this above the kernel, through one choke point.
  Before DI enrollment or any consumer that acts on DI-registered sources, the owner decides between two options: the kernel learns device roots, or every
  acting consumer goes through the same choke point. The Authority and Everyday paths were not checked for this. PR #24 records this as
  enrollment gate `DI-ENROLL-GATE-1` (`docs/integration/di-enrollment-gate.json`, 4 blockers) with blocking tests: a pinned
  same-device kernel test (fails the day the kernel learns roots), a repo-wide guard on raw kernel reads (today's reads in eligibility, everyday, corroboration and expectations
  allow-listed by count; eligibility reads `projection.actionable` directly), and no DI enrollment in `src/` while the gate is open.
- **M1-AC6 partly met:** PR 4's mutation pass covered `explain.py` and `infer.py` (16 mutations; 12 killed by pre-registered tests,
  4 by tests written afterwards). PR #24's checker added 18 more (16 killed by pre-registered tests, 1 by a test added afterwards, 1
  equivalent). That is 34 in total against DI-0's 171, and the spec's mutation list for the earlier PRs was not re-run as one batch.
- **Bedrock's red-team of PR #23** reported after the merge: the shape is right, with 8 must-fixes. The main ones: "independent" overstated
  what two device ids mean; numbers were rounded; the agreement headline could hide uncertainty; unknown reason codes were dropped; the
  test oracle was built from the renderer's own templates. PR #24 (merged, `2fb785f`) fixes all 8, tightens when "probably" is used
  ("playing" only; "paused" now reads "may be on"), and adds to the results doc the statistical bounds Bedrock computed: 17/18 is
  Clopper-Pearson 95% 0.727 to 0.999; the truly withheld W01..W16 is 15/16; W08's result was known before the scored run.

**Agent-ops**
- No further hardening round (owner, 2026-10-06). S7 (actor impersonation) and R2 (pre-push log rewriting) remain
  residual trust limits.
- The dormant merge-observation findings (V2-MERGE-01 to 03, V2-INTEGRATION-01) and their proposed fixes are kept for
  future work, neither fixed nor re-enabled.

**R0 TV read-only status (first R0 slice)**
- **K-R0-10, named limitation C28:** unlisted media states keep M1's existing frozen wording for the stored value `other`
  (`HA still reports "other" (…)`); never "TV off", no on/off claim, no raw HA value. Expires on Ben's one-line M1 unfreeze or an
  owner-reviewed R0-owned template list (`docs/integration/R0-DECISION-LOG.md`, K-R0-10; spec 1.1).
- No gate entry exists, and nothing in R0 has connected to Home Assistant or used a credential.

**DI-3 (offline observation tracking)**
- Known limitations (`docs/integration/DI-3-RESULTS.md`, section 7; spec section 7 applies in full): "separate device" is the
  registry's word and the owner's routing, all through one simulated hub export; command times are the hub's claims
  (receipt-bounded across snapshots only); silence is not failure; commands carry no requested state, so DI-3 never says whether a
  later report matches what was asked; templates are not user-tested; synthetic registry only; held-back cases by the same author.
  Nothing here is evidence about a real home, a real Home Assistant, Cast device or plug.


## 4. Safety boundaries

Updated in the pull request that changes any row.

| Boundary | Today |
|---|---|
| Action consumer of kernel actionability or the eligibility gate | none (`02-expectation-contract.md`, owner decision 2) |
| Authentication of people | none |
| Authenticated ingestion of evidence | none (FW-6) |
| Live integration or hardware | none |
| Runtime credentials | none |
| Household data sent outside the home | none |
| Agent merge authority | none granted (the owner merges). That is policy, not a GitHub control (spec 4.3): `guppi-grokbot` has Write and could technically press merge after the owner's approval; GUPPI Lead's standing rule is never to merge. As of 2026-11-14: `guppi-grokbot` is a Write collaborator with no admin rights, and an active ruleset on `main` requires a pull request, one approval, code-owner review, dismissal of stale approvals, approval of the latest push, and the status check `test`; deletions and force pushes are blocked, and the bypass list is empty. CODEOWNERS is on `main` since 42ec07b (PR #16 merge, 2026-11-14 12:04 PM CT; see section 7). Agent-branch and tag rulesets are not yet configured (as of 2026-11-14; re-observed 2026-12-19, an active `agent-branches` ruleset now blocks deletion and force pushes on `agent/**`, `agent-ops/records/**` and `claude/**`, and no tag ruleset exists; section 7). See section 7. The v1 close-out (2026-10-06) recorded that these controls were not in place (`procedures.md`, "The owner's GitHub settings"; `handoff.md`, Grokbot gate). |

## 5. Superseded status lines

These lines in other documents are stale or contradict git or a later owner decision. The documents themselves stay as
merged (editing `docs/experiments/` is a destructive operation under `docs/agent-ops/procedures.md`). This record
supersedes them.

| Location | What it says | What git or a recorded owner decision shows |
|---|---|---|
| PR #22 description ("Bedrock red-team follow-up", logged gaps) and `M1-AWARENESS-SPEC.md` section 14 | Calls the "kernel reachable from tests and harness code" exposure "ADV-50" | Mislabel. Bedrock's ADV-50 is a string `requires_corroboration` or a target ttl above the property ttl, refused with codes since PR #21's red-team fixes. The exposure is Bedrock **bypass hole 8**, still open (section 3). Corrected in PR #23's description, `DI-1-M1-RESULTS.md` section 3, and the spec line itself (this PR). |
| `README.md:4` (before the refresh of 2026-12) | "Status: Experiment 02 … (Milestone B; B-F2-5 complete)" | omits B-F2-3, merged in PR #5 (`0296ad9`). Agent-ops v1 is recorded at `README.md:16`. |
| `README.md:12-13` (before the refresh of 2026-12) | the B-F2-3 proposal "is a proposal only" | true of the proposal document; silent that B-F2-3 Part A was implemented and merged (PR #5) |
| `docs/experiments/02-expectation-contract.md:4` | "is **not merged**" | merged in PR #2 (`49342f0`) |
| `docs/experiments/02-expectation-contract.md:641` | B-F2-3: "Not implemented." | implemented in PR #5 |
| `docs/experiments/02-eligibility-gate.md:6` and `:431` | "Nothing in B-F2-3 is implemented"; "B-F2-3 is not started" | implemented in PR #5. Both were true when written: line 6's sentence reached `main` in PR #4 (`21d815b`); line 431 was added in `d4a3a3b` and reached `main` in PR #6, after PR #5. |
| `docs/experiments/02-proposal-b-f2-3.md:1`, `:6`, `:10` | "(not implemented)"; "Nothing is implemented" | Part A implemented in PR #5. Part B remains a proposal. |
| `docs/experiments/02-independent-corroboration.md:3` and `:412` | "draft, for owner review. Not merged." | merged in PR #5. No owner close-out is recorded. |
| `docs/agent-ops/architecture.md:31` | lists "watch for regressions afterwards" | not part of v1, which ends at APPROVED (owner, 2026-10-06) |
| `docs/agent-ops/architecture.md:252`; `docs/agent-ops/roles.md:105-106` | the release guardian observes the merge | dormant in v1: merge observation is disabled (owner, 2026-10-06) |
| `pyproject.toml:8` | "… Experiment 01: the evidence contract." | the project is no longer only Experiment 01. Defer; a change is an oracle change needing the owner's explicit approval. |

Historical statements inside closed reports that stay as written, and are superseded here:
- `docs/experiments/01-evidence-contract.md:116` ("Milestone B has not been started") and its kin at `:130`, `:147`
  and `:170`;
- the agent-ops architecture's status line (`docs/agent-ops/architecture.md:8-9`);
- "Not implemented yet" in `docs/experiments/02-expectation-contract.md:16`, true when the owner decided.

## 6. Open owner decisions

Decided yes (HH-44): whether M1's answer wording gains the four R0 TV lines (`OBS_R0_MEDIA`, `UNK_R0_NO_CURRENT`, `NOTE_R0_CLOCK_GAP`, `NOTE_R0_SECOND_EPOCH`) in `src/guppi/awareness/explain.py`, which M1's freeze otherwise keeps byte-identical. The owner approved #40 and #45 on GitHub on 2026-12-05, and #45 (`f316337`, 2026-12-07) landed #40 with its pin commit `6adbafc`, which moves the `explain.py` pin to R0's `90daedde3738`; that commit is recorded as the owner decision (PR #40). `explain.py` on `main` now holds the four lines. This decides wording only and authorizes nothing live. (Was open as of 2026-11-25.)

On 2026-10-12 the owner approved, and by merging PR #9 adopted, the simulation-only defaults O-1 to O-13 for Everyday 0.1 (`docs/everyday/EVERYDAY-0.1-DESIGN.md`, section 8). They decide nothing about the real world: decisions 1 to 4 below stay open for any live use, and so does everything that needs a credential, a device or a network call.

On 2026-11-18, relayed: the owner said the recommended defaults are OK for the R0 TV setup choices C1 to C14 (`docs/integration/R0-TV-READONLY-SPEC.md`, section 10). Source, verbatim: "Ben's words relayed by Grok Bot, Nov 18 2026 1:45 PM CT (relayed, not seen directly by GUPPI Lead)" That records those choices for this slice only. It is not go-live approval, and the merge of the spec (PR #27) is not approval of the design. Decision 5 is partly recorded for this slice (Option B, plus a scoped gate exception still to be recorded in the owner's own words, dated, as a one-file pull request to the gate file under Path A (PR #32, if the owner approves it): an agent opens it quoting his words verbatim with their cited source (`owner_words_source`), and only the owner approves and merges it). Decisions 6 and 7 have slice defaults (retention C5; host and network C1 and C2) and stay open beyond this trial.

| # | Decision | Needed before | Where it arises in the vision |
|---|---|---|---|
| 1 | **Principals and authentication.** Who the household's principals are, how they are authenticated, who may approve in the owner's place, and whether an unauthenticated request may ever trigger an action inside a standing limit. | Everyday 0.1 design | §6, §8 |
| 2 | **Sensitive and consequential.** The initial classification of household information (sensitive or not, including what combinations reveal) and of household actions (consequential or not). The owner has classified door-lock state and camera data as sensitive (D2); the rest is unclassified. The vision proposes treating unclassified information as sensitive (Terms) and every action above observing and recommending as consequential (§8) until the owner classifies them. | Everyday 0.1 design | §2, §5, §8 |
| 3 | **External-data policy.** Which external services may be called; what a request may carry; whether and when remote access, cloud models, off-site backup and telemetry are allowed; and whether Everyday 0.1 makes any live external call. | Everyday 0.1 design | §4 |
| 4 | **First action consumer.** Whether an action path may consume kernel actionability and the eligibility gate. Proposed in the vision (§8): it must consult both; a denial from either stands (decision 2: the gate can only remove eligibility); authorization never overrides an evidence denial. This includes B-F2-3 Part B, the authorization boundary. | Everyday 0.1 design | §8 |
| 5 | **The entry gate for live read-only integration.** When a runtime credential (such as a Home Assistant token) is first allowed and how it is held; whether the research preconditions apply (DR: synthetic contracts passed; FP-M5: M0-M4 and stakeholder acceptance first, then consent, fault tests and source revocation); and the threat model the running system must withstand. | Read-only live integration | §8, §14 |
| 6 | **Retention, erasure and law.** How forgetting works alongside the evidence memory, and who performs the recording-law review for which jurisdiction. | Read-only live integration, and any data about people or from cameras | §9 |
| 7 | **Hosting and hardware.** The always-on host, the Jetson-based perception devices, and the power and running-cost envelope. | Read-only live integration | §10 |
| 8 | **Authority levels.** What counts as low-risk; what lies between low-risk and security-critical; and whether GUPPI may ever perform a security-critical action, and with what approval. | Live actions | §8 |
| 9 | **Ownership model.** Whether GUPPI is the household's shared intelligence, the owner's personal one, or both, and who holds authority in each case. The vision deliberately leaves this open. | Before principals are defined | §1, §6 |
| 10 | **Sequencing the rest of the vision.** Where conversation and voice, perception, awareness of people, learning, investigation in the running product and other domains enter the order. Also: personality, voice and avatar direction; the maintenance system's autonomy ceiling, hosting and data access; next domains; first success measures. | Later | §7, §11, §12, §14 |
| 11 | **Records housekeeping.** Adopt this status record; leave stale lines in historical reports untouched (preferred) or approve dated notes; and record the B-F2-3 close-out (see the B-F2-3 section above), including the two flagged queries and the PR-2 choice. | Adoption of the vision | — |
| 12 | **Adoption of the vision itself,** and which engineering proposals in it to approve individually. | Everyday 0.1 design | all |

## 7. Grokbot Phase 1 access gate (observed 2026-11-14; re-observed 2026-12-19)

Observed on GitHub the same day, via the `guppi-grokbot` account, for `bnjmnsmith6/guppi`. This is a status record, not an approval of Phase 1 coding work.

| Control | Observed state |
|---|---|
| Agent identity | `guppi-grokbot` is a collaborator with the **Write** role. It has push and pull access, and no admin or maintain rights. |
| Ruleset on `main` | One branch ruleset, named `Main`, is **active** and targets the default branch. It restricts deletions (`deletion`), blocks force pushes (`non_fast_forward`), and requires a pull request with 1 approval, code-owner review, dismissal of stale approvals, and approval of the latest push. The required status check is `test`. The bypass list is empty (`current_user_can_bypass` is `never`). |
| CODEOWNERS | Observed 2026-11-14: pending PR A (`agent/codeowners`). Update from git, 2026-11-18: `.github/CODEOWNERS` is on `main` since 42ec07b (PR #16 merge, 2026-11-14 12:04 PM CT; branch commit `a616d01`), naming only @bnjmnsmith6 for `/.github/` (so the file covers itself), `/tests/`, `/docs/STATUS.md`, `/src/guppi/kernel/` and the agent-ops paths. It did not yet list the R0 gate file, checker, spec or gate-exception guide (PR #32 proposed that). Update from git, 2026-12-19: PR #32 merged (`4b4e61e`), and `.github/CODEOWNERS` now also lists `docs/integration/di-enrollment-gate.json`, `tools/r0_gate_exception.py`, `tests/device_intelligence/test_r0_owner_exceptions.py`, `docs/integration/R0-TV-READONLY-SPEC.md`, `docs/integration/R0-TV-GATE-EXCEPTION.md` and `docs/integration/r0-gate-exception-readonly.workflow.yml`, all naming only @bnjmnsmith6. |
| Agent-branch and tag rulesets | As observed 2026-11-14: not configured. Re-observed 2026-12-19: a second branch ruleset, `agent-branches`, is **active** (created 2026-11-14 12:46 PM CT). It targets `agent/**`, `agent-ops/records/**` and `claude/**` and blocks deletion (`deletion`) and force pushes (`non_fast_forward`); `current_user_can_bypass` is `never`. No tag ruleset exists. |

A Phase 1 plan still needs the owner's approval before coding work begins.

