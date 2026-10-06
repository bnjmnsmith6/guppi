# Agent-ops foundation: hand-off

This file lets anyone, a person or another agent, continue this work from the repository alone. It records the
agent-ops foundation v1, merged into `main` from pull request
[bnjmnsmith6/guppi#6](https://github.com/bnjmnsmith6/guppi/pull/6) at head `8aadf4d` (merge commit `d0937bf`). The PR
body gives the summary of what was built; this file gives the working detail.

## Status: v1 complete

**The agent-ops foundation v1 is complete.** The owner closed it on 2026-10-06 and approved the merge on conditions;
each condition was checked on `8aadf4d` before the merge (table below). No further agent-ops hardening round is to be
started.

The owner's close-out decision, quoted:

> Owner decision: close agent-ops foundation v1.
>
> Keep merge observation disabled. v1 ends at APPROVED; the owner performs merges directly in GitHub outside the
> agent-ops state machine.
>
> Do not fix or re-enable the dormant merge-observation implementation in this PR. Preserve its findings and residual
> limitations for future work.
>
> S7 and R2 remain explicit residual trust limits.
>
> I approve merging PR #6 provided head 8aadf4d remains unchanged in substance, CI remains green, pyflakes is clean, the
> final mutation result remains 149 killed / 2 equivalent / 0 unexpected, and the runtime-kernel diff remains empty.
>
> After merge, mark the agent-ops foundation v1 complete.
>
> Do not begin another agent-ops hardening round.
>
> Grokbot Phase 1 is approved only after the repository control plane is hardened with:
>
> * a separate agent identity;
> * a main ruleset requiring owner review and preventing agent bypass;
> * CODEOWNERS protecting the agent-ops control plane;
> * protections for agent branches / agent-op records;
> * least-privilege permissions that deny agents merge/admin/settings/secrets access.
>
> Once those controls are confirmed, return with a minimal Grokbot Phase 1 plan: scoped task, isolated branch/worktree,
> explicit allowed tools, acceptance criteria, evidence output, PR-only delivery, and no merge authority.
>
> No credentials, deployment or autonomous agent cluster yet.

What that means for anyone continuing:
- **v1 ends at APPROVED.** Merge observation stays disabled (`policy.MERGE_OBSERVATION_ENABLED = False`). The owner
  merges in GitHub, outside the state machine.
- **The dormant merge-observation implementation is kept, neither fixed nor re-enabled.** Its findings (V2-MERGE-01 to
  03, V2-INTEGRATION-01), their proposed fixes and its residual limits stay in architecture.md section 17 for future
  work.
- **S7 and R2 remain explicit residual trust limits** ("Known residual limits" below).
- **No new agent-ops hardening round.**
- **No credentials, no deployment, no autonomous agent cluster, and no merge authority for any agent.**
- **Grokbot phase 1 waits on five repository controls** (below), then on the owner's review of a minimal plan.

### The owner's merge conditions, as checked before the merge

| Condition | Checked on `8aadf4d` |
|---|---|
| Head `8aadf4d` unchanged in substance | the PR head was exactly `8aadf4d8fb49`; the merge was made with that expected head, and the merge commit `d0937bf` has the same tree as `8aadf4d` |
| CI green | [run 37517672360](https://github.com/bnjmnsmith6/guppi/actions/runs/37517672360): success |
| pyflakes clean | `python3 -m pyflakes src tests tools`: no output |
| Mutation result 149 / 2 / 0 | a complete fresh run of the agent-ops catalogue (`--only AO --jobs 4`) on a clean checkout of `8aadf4d`: 149 killed, 2 declared equivalent (AO01, AO02), 0 unexpected (AO01 to AO134 in one invocation; AO135 to AO151 in a second, after the first reached its time limit) |
| Runtime-kernel diff empty | `git diff --stat 0296ad9 8aadf4d -- src` prints nothing (0296ad9 is the merge base) |

### Grokbot phase 1: the gate

The owner approves phase 1 only once these controls are in place and confirmed:
1. a separate agent identity;
2. a ruleset on `main` requiring the owner's review and preventing agent bypass;
3. CODEOWNERS protecting the agent-ops control plane;
4. protections for agent branches and agent-ops records;
5. least-privilege permissions that deny agents merge, admin, settings and secrets access.

They match items 1 to 5 of [the owner's GitHub settings](procedures.md#the-owners-github-settings-what-only-the-owner-can-do).
Only the owner can apply them, and no agent may apply them to itself.

Their state when v1 closed, checked read-only on 2026-10-06:

| Control | State |
|---|---|
| 1. Separate agent identity | **not in place**: agent sessions still act as `bnjmnsmith6`, the owner's login |
| 2. Ruleset on `main` | **not in place**: no ruleset in the repository, no rule applies to `main`, and the branch is unprotected |
| 3. CODEOWNERS | **not in place**: no CODEOWNERS file on `main` (root, `.github/` or `docs/`) |
| 4. Agent branches and records | **not in place**: no branch is protected and no ruleset exists |
| 5. Least-privilege deny list | **not confirmed**: it depends on 1; an agent session today holds the owner's admin rights |

When the owner reports them in place, an agent confirms each one read-only (through the GitHub API, as above), and only
then returns with a minimal phase 1 plan for the owner's review: one scoped synthetic task, an isolated branch or
worktree, explicit allowed tools, acceptance criteria, the evidence it outputs, delivery by pull request only, and no
merge authority. Nothing is built or connected before the owner approves that plan.
[`grokbot-proposal.md`](grokbot-proposal.md) is the starting point.

## Earlier instructions (history)

The owner's instructions before the final round, quoted:

> Finish the two running checks before opening the PR. Do not add new features or broaden scope.
>
> Preserve b2ca19a as-is; do not force-push solely to replace the unsigned commit. Document why it is unverified.
>
> Treat S7 and R2 as explicit residual trust limits, not defects to hide: full actor impersonation requires
> authenticated principals, and pre-push local-log rewriting requires an external/durable integrity anchor. Neither is
> solved in this slice.
>
> Open the draft PR only if the final mutation catalogue is fully accounted for, the independent review leaves no
> blocker/major unresolved, regenerated experiment records are committed, the full repository suite and CI pass,
> pyflakes is clean, and the runtime-kernel diff remains empty.
>
> Keep the real repository workflow stopping at ACCEPTED. Do not synthesize or infer owner APPROVED.
>
> In the PR body, include: the state-machine guarantees, false-success defenses, S7/R2 residuals, the unsigned-commit
> explanation, live seven-role experiment results, observability-gap findings, test/mutation results, and exact kernel
> diff.
>
> Then stop for owner review. No autonomous cluster, no merge authority, no credentials, no deployment.

After the fifth verification round the owner gave a final decision, quoted:

> Owner decision: one final structural simplification round. Do not merge PR #6 yet.
>
> Do not continue per-variant patching.
>
> Merge handling: remove agent-driven merge execution from the v1 control plane. MERGED is an externally observed
> GitHub state after an owner-controlled merge. A malformed, forged or impossible merge record must produce a typed
> invalid/refused result; it must never crash or wedge a task.
>
> Clean-checkout evidence: stop treating the worker's own checkout as authoritative cleanliness evidence. Perform
> verification in a controller-created fresh clone/worktree at the candidate commit with known Git configuration and
> without worker-local attributes, filters, fsmonitor, sparse-checkout state or caches influencing the result. The
> worker's checkout may be diagnostic evidence, not acceptance evidence.
>
> Credential handling: stop making arbitrary-text secret redaction a security boundary. Durable agent-op records should
> be structured and secret-minimized. Do not persist raw stdout/stderr by default. Record safe structured results,
> hashes and references. Use format-aware redaction only as defense-in-depth; unknown or suspicious credential-bearing
> material should be omitted or fail closed rather than guessed.
>
> Preserve S7 and R2 as stated residual trust limits.
>
> After implementing these changes:
>
> 1. Run a focused independent adversarial verification for each of the three changed boundaries.
> 2. Run one final integration verification of the combined result.
> 3. Run full tests, pyflakes, CI and the complete mutation catalogue.
> 4. Confirm runtime-kernel diff remains empty.
>
> Hard stop: if any blocker/major remains in one of these same three areas, do not begin another patch cycle. Disable
> the affected capability in v1, document the residual limitation, and return for owner review.
>
> Do not merge, connect credentials, grant agent merge authority or start Grokbot phase 1.
>
> Keep PR #6 draft until this bounded round is complete.

The round was completed and the hard stop applied: the verification confirmed majors in merge observation and in what
records kept, so those capabilities were disabled in v1, the residual limits documented, and the work returned for the
owner's review ("The final round" below). The owner then closed v1 ("Status: v1 complete" above).

Standing rules:
- Never push to `main` and never force-push. Nothing is merged without the owner's explicit approval of that pull
  request.
- Add no credentials, no deployment, no autonomous agents, and no change under `src/` from agent-ops work.
- Grokbot is a proposal only (`grokbot-proposal.md`). Nothing is wired up.

## The gate (the earlier instructions), when the PR was opened

| Condition | State |
|---|---|
| Final mutation catalogue fully accounted for | yes: 151 mutants, 149 killed, 2 declared equivalent (AO01, AO02), 0 unexpected (three test gaps found by the run were closed with tests and the three mutants rerun; experiment-01.md, "Mutation testing") |
| Independent review leaves no blocker or major unresolved | the final round's majors are not fixed: their capabilities are disabled in v1 under the hard stop (architecture.md section 17); the owner decides |
| Regenerated experiment records committed | yes, with the v1 defaults (H1 to H3 end at APPROVED) |
| Full repository suite and CI pass | yes: CI green on 56ed53e ([run 37493122386](https://github.com/bnjmnsmith6/guppi/actions/runs/37493122386)), `agentops ci-check` ok; the agent-ops suite passes locally (597 in the mutation baseline) |
| pyflakes clean | yes (`src`, `tests`, `tools`) |
| Runtime-kernel diff empty | yes |

When every row holds:
1. Remove the PR's status note.
2. Fill in the test and mutation results, the CI run and the exact kernel diff for the final head.
3. Stop for the owner's review.

If a row cannot hold, document what is open on the PR and stop. Do not widen the work.

## Verification history

Every round was demonstrated by probes and confirmed by an independent skeptic. Each confirmed finding is mapped to its
fix in [architecture.md section 16](architecture.md#16-what-changed-after-the-check-of-the-re-reviews-fixes) and
tested in `tests/agent_ops/test_fixcheck.py`, which encodes each probe as a regression test.

| Round | Confirmed | Outcome |
|---|---|---|
| Design critique (before code) | 21 must-fix | applied (section 13) |
| Implementation review | 52 | fixed (section 14) |
| Re-review | 34 | fixed (section 15) |
| Check of the re-review's fixes | 25 (`FC-*`) | fixed (section 16) |
| Verification round 1 | 6 majors (`V-*`) | fixed |
| Verification round 2 | 4 majors (`W-*`) | fixed |
| Verification round 3 | 4 majors (`X-*`) | fixed for the cases named |
| Verification round 4 | 6 majors (`Y-*`, plus `X-*` remainders) | closed structurally (owner's decision): see section 16 |
| Verification round 5 | 4 majors (`Z-AUTH-01`, `Z-INT-1`, `Z-SEC-1`, and X-SEC-2's remainder) | superseded: the final round removed the capabilities they live in (section 17) |
| Final round (rules v2) | 7 majors (V2-MERGE-01 to 03, V2-RECORDS-01 and 02, V2-INTEGRATION-01 and 02); old findings closed; evidence boundary clean | hard stop: capabilities disabled in v1, see below |

Round 4's findings fell in three areas that kept producing variants:
- a merge citation that verifies on GitHub but can never take effect, wedging a real task in APPROVED;
- worker-controlled git state making a modified checkout read as clean;
- credential values cut short by quoting dialects.

The structural round closes each area as a whole:
- a merge whose tree check does not match never uses up its pull request, and the merge need only follow the
  acceptance;
- the checkout is compared with HEAD through a private index;
- a credential value's extent no longer depends on quoting.

Y-INT-3 was rejected as a finding. A worker's own run can execute any command, so it is never acceptance evidence;
section 12 states that.

### The final round (rules v2)

The fifth round's 4 majors (Z-AUTH-01, Z-INT-1, Z-SEC-1, X-SEC-2's remainder) were not patched. As the owner directed,
the capabilities they lived in were removed instead (architecture.md section 17):

1. **Merges are observed.** No `merge` kind, no `Recorder.merge`, no `agentops transcribe merge`. The owner merges on
   GitHub; the release guardian (in a real task, only the verifier principal) runs `agentops observe-merge` and
   records a strictly typed `merge.observed`. MERGED needs any observation since the acceptance that stands; a wrong,
   early, malformed or forged one is a typed refusal (`invalid_merge_observation` at append, `merge_not_observed` or
   `merge_not_effective` at the gate) and never blocks the correct one. The gate is total over any body.
2. **Only controller-made exports are evidence.** `agentops check` fetches the commits by id into a fresh bare
   repository the controller creates (`change.controller_clone`), materializes the tree from blobs, and runs isolated.
   Reproduction, claim support, acceptance, `no_change_needed`, REGRESSION and the synthetic post-change check read
   only exports. `agentops run` (the worker's checkout) is diagnostic.
3. **Records keep no command output.** `stdout`/`stderr` are `{sha256, bytes, lines}`; suspicious test ids and argv
   elements are replaced whole; environment values are kept only when short and plain. Free-text scanning remains as
   defense in depth and fails closed on ambiguous quoting.

The live seven-role run (rules v1) is archived unchanged in `dev-records/agent-ops/archive/v1/`, validated and scanned
by CI, never replayed. The synthetic logs are regenerated.

**What the verification found** (on 5fa9387; architecture.md section 17, last part, has the table):
- closed: Z-AUTH-01, Z-INT-1, Z-SEC-1 and X-SEC-2's remainder; **no finding at the evidence boundary**;
- confirmed majors in merge observation: V2-MERGE-01 (a non-object record crashed replay), V2-MERGE-02 and
  V2-INTEGRATION-01 (an honest incomplete observation made CI reject a log for good), V2-MERGE-03 (a rebase merge never
  stood);
- confirmed majors in what records kept: V2-RECORDS-01 (a credential flag's value in the environment fingerprint) and
  V2-RECORDS-02 (credential names the vocabulary missed in arguments and test ids);
- a confirmed major in the new archive: V2-INTEGRATION-02 (CI passed any log placed there).

**The hard stop, applied.** Nothing was patched. Instead, v1:
- disables merge observation (`policy.MERGE_OBSERVATION_ENABLED = False`): every merge record and MERGED are refused
  with `merge_disabled`, and the control plane ends at APPROVED; the dormant implementation and its tests are kept;
- records no command-line argument (the program name and `[OMITTED]` placeholders) and no environment value (only
  which variables are set, and the task id), and keeps a test id only in a plain shape;
- closes the archive to the log `policy.ARCHIVED_LOGS` pins.

Residual limits are stated in architecture.md sections 12 and 17. **The owner decides** whether to fix the merge
findings and turn merge observation on (the fixes are proposed there), and everything below. Do not merge, connect
credentials, grant merge authority or start Grokbot phase 1.

### How a verification round is run

There are three lenses, `authority`, `integrity` and `secrets`. Each works in its own copy of the commit under test
(`git archive <commit> | tar -x -C <dir>`), with no network, no GitHub and no writes to the clone. Each lens:
1. re-runs the previous round's probes against the fix, plus at least two realistic variants of each attack, and says
   per finding whether it is fixed or still reproduces, quoting the decisive output line;
2. reads the fix diff for new **blocker or major** defects only, each demonstrated by a probe it ran. A blocker breaks
   the core invariant; a major is a guard bypassed by a realistic variant, or an honest flow wedged. No minors, nits or
   speculation. S7 and R2 restated are not findings.

A skeptic per lens reproduces each claimed finding on a fresh copy, and confirms it or refutes it (refuted when it
cannot be reproduced).

The core invariant the lenses check: a task completes only with independent acceptance evidence against explicit
criteria, by someone other than the change's author, plus the owner's verified decision. That means:
- no self-approval;
- no worker transcribing the owner;
- no forged or replayed owner authority;
- no secret recorded;
- CI never passes a forged log;
- only an export the controller built from the commit's objects counts as evidence;
- no command output, argument or environment value reaches a record;
- an honest real task always reaches APPROVED once the owner approves (v1's end), and no merge record can crash or
  wedge it.

## How to run each check

From the repository root, with Python 3.11 and `pytest` and `pyflakes` installed:

```
# full suite, with the freeze tag pinned as CI pins it
git tag -f evidence-kernel-freeze 2c65b4661f1b339b04f478037483204f80ce5a43
python3 -m pytest -q -p no:cacheprovider                      # about 20 minutes; CI takes about 8
python3 -m pytest -q -p no:cacheprovider tests/agent_ops      # the agent-ops part, about 7 minutes

python3 -m pyflakes src tests tools

# CI's record check, run the way CI runs it (the PR introduces the validator, so it uses its own copy)
mkdir -p /tmp/validator && git archive HEAD tools/agent_ops tools/agentops.py | tar -x -C /tmp/validator
python3 -I /tmp/validator/tools/agentops.py ci-check --repo . --base "$(git merge-base origin/main HEAD)" --head HEAD

# runtime-kernel diff: must print nothing
git diff --stat "$(git merge-base origin/main HEAD)" -- src

# mutation testing: every agent-ops mutant against tests/agent_ops (about 2 to 3 hours with 4 jobs)
python3 tools/mutation_check.py --only AO --jobs 4
# a subset: --only "AO117 " "AO118 "  (the trailing space keeps AO11 from matching AO117)
# patterns must match the code exactly once; after any code change, check them all:
#   every MUTANTS entry's pattern (third field) occurs exactly once in its file

# regenerate the experiment records (synthetic; deterministic apart from times and code hashes)
mkdir -p /tmp/regen/repo && git -C /tmp/regen/repo init -q
(cd tools && python3 -m agent_ops.experiment.run --out /tmp/regen/out --export /tmp/regen/repo \
    --table /tmp/regen/results.json)
cmp /tmp/regen/results.json dev-records/agent-ops/experiment-01-results.json   # the attack table must not change
cp /tmp/regen/repo/dev-records/agent-ops/tasks/*.jsonl dev-records/agent-ops/tasks/
# the live seven-role run is archived in dev-records/agent-ops/archive/v1/: never regenerated, never edited
```

The mutation catalogue declares AO01 and AO02 equivalent, with the reasons, in `EQUIVALENT` in
`tools/mutation_check.py`. Any other survivor needs either a test that kills it or a stated reason.

## Where things are

| Path | What |
|---|---|
| `tools/agent_ops/` | the tooling: `machine.py` (state machine and gates), `audit.py` (detectors), `change.py` (controller clone, exports, tree check), `capture.py` (recorded runs), `redact.py` (minimizing and secret scans), `github.py` and `verify.py` (owner-decision verification, merge observation), `ci.py` (CI's record check), `recorder.py`, `records.py`, `cli.py` |
| `tools/agent_ops/experiment/` | the synthetic experiment: `world.py`, `scenarios.py`, `run.py` |
| `tools/mutation_check.py` | the mutation catalogue (AO01 to AO151 for agent-ops) |
| `tests/agent_ops/` | the tests; `test_fixcheck.py` holds each review finding as a test |
| `docs/agent-ops/` | architecture (section 12 limits, section 16 findings), state machine, procedures, roles, event schema, experiment 01, gap report, OpenTelemetry, Grokbot proposal, this file |
| `dev-records/agent-ops/` | the committed synthetic logs (rules v2), the archived live run (`archive/v1/`), and the experiment's attack table |
| `.github/workflows/tests.yml` | CI: the full suite, then `agentops ci-check` |

## Known residual limits

These are not defects to fix in v1:
- **S7, full actor impersonation.** Closing it needs authenticated principals.
- **R2, a local log rewritten before it is pushed.** Closing it needs an external, durable integrity anchor.
- **Real tasks stop at ACCEPTED** against this repository's GitHub settings today. That is the intended result until the
  owner applies the settings in `procedures.md`.
- **v1 ends at APPROVED**: merge observation is disabled, and watching `main` after the owner's merge is the owner's.
- **A hand-written log with a non-object event body** makes replay raise rather than refuse; it never passes CI.

The other stated limits are in architecture.md section 12.
