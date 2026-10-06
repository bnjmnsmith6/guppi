# Agent-ops foundation: hand-off

This file lets anyone, a person or another agent, continue this work from the repository alone. It is the state of
draft pull request [bnjmnsmith6/guppi#6](https://github.com/bnjmnsmith6/guppi/pull/6), branch
`claude/determined-pasteur-60c4fd`. The PR body gives the summary; this file gives the working detail. Update both
together.

## The owner's binding instructions

The owner's last instructions, quoted:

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

The draft PR was opened before those checks finished. It stays marked "not ready for review" in its status note until
the gate below holds. After the fourth verification round, the owner chose one bounded **structural** fix round,
followed by a fifth verification round and the full mutation run, then a stop and a report whatever the result. That
point has been reached: **the work is stopped for the owner's decision**, with 4 major findings open (below).

Standing rules for this branch:
- Never merge; never push to `main`; never force-push.
- Add no credentials, no deployment, no autonomous agents, and no change under `src/`.
- Grokbot is a proposal only (`grokbot-proposal.md`). Nothing is wired up.

## The gate, at the time of writing

| Condition | State |
|---|---|
| Final mutation catalogue fully accounted for | yes: 126 mutants, 124 killed, 2 declared equivalent (AO01, AO02), 0 unexpected (experiment-01.md, "Mutation testing") |
| Independent review leaves no blocker or major unresolved | **not met**: the fifth verification round confirmed 4 majors (open, below) |
| Regenerated experiment records committed | yes; the attack table is unchanged |
| Full repository suite and CI pass | yes: CI is green on every pushed head, the latest [run 37445316894](https://github.com/bnjmnsmith6/guppi/actions/runs/37445316894) on 4e51b73; on 5461588 it passed 1720 tests and `agentops ci-check` (28 commits, kernel diff none) |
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
| Verification round 5 | 4 majors (`Z-AUTH-01`, `Z-INT-1`, `Z-SEC-1`, and X-SEC-2's remainder) | **open**: stopped as the owner directed; suggested fixes in section 16 |

Round 4's findings fell in three areas that kept producing variants:
- a merge citation that verifies on GitHub but can never take effect, wedging a real task in APPROVED;
- worker-controlled git index state making a modified checkout read as clean;
- credential values cut short by quoting dialects.

The structural round closes each area as a whole:
- a merge whose tree check does not match never uses up its pull request, and the merge need only follow the
  acceptance;
- the checkout is compared with HEAD through a private index;
- a credential value's extent no longer depends on quoting.

Y-INT-3 was rejected as a finding. A worker's own run can execute any command, so it is never acceptance evidence;
section 12 states that.

### What is open, and what to do next

The fifth round confirmed the structural round closed what it targeted: every honest flow merges and closes, and no
copy or replay takes effect. It also confirmed 4 majors, three of them introduced by that round. Each is reproduced by
a skeptic; the probes are described in section 16, and each has a suggested fix that was **not applied**:

1. **Z-AUTH-01:** `approved_head in heads` (in `machine.py`, the MERGED gate and `Task.merge_in_effect`) raises
   TypeError for a list or object head, so one forged merge event holds a real task in APPROVED. Fix:
   - refuse a merge or approval at append unless its commit ids are 40-hex strings;
   - compare heads type-safely.

   Add a test with a forged list or dict head that still reaches MERGED and CLOSED.
2. **Z-INT-1:** `ident` or a clean filter in the worker's `.git/info/attributes` converts files before the private
   index compares them, so a modified file reads as clean. Fix: in `capture.git_state`, record `clean` as unknown
   when a worker-local `info/attributes` (git dir or common dir) is non-empty, or a path selects a filter driver.
   Add tests for `ident` and for a filter.
3. **Z-SEC-1 and X-SEC-2's remainder:** an escaped quote followed by `,` `;` `)` `]` `}` or whitespace closes a quoted
   credential early (JSON `\"`, repr `\'`, bash `'\''`). Fix: add the escape-aware entry given in section 16 before the
   dialect-free one in `redact.PATTERNS`. Add the round's cases to `test_explicit_credential_assignments_are_found`.

These need the owner's decision. The owner directed a stop after the fifth round, so do not start a sixth fix round
without it. Whoever continues should follow each fix with its own verification round. That matters most because each
of the last two fix rounds introduced new majors.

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
- a run recorded "clean" really ran the committed code;
- an honest real task always reaches MERGED and CLOSED once the owner acts.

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

# mutation testing: every agent-ops mutant against tests/agent_ops (about 1 to 2 hours with 4 jobs)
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
# T-20261005-11e0a1.jsonl is the live seven-role run: never regenerated, never edited
```

The mutation catalogue declares AO01 and AO02 equivalent, with the reasons, in `EQUIVALENT` in
`tools/mutation_check.py`. Any other survivor needs either a test that kills it or a stated reason.

## Where things are

| Path | What |
|---|---|
| `tools/agent_ops/` | the tooling: `machine.py` (state machine and gates), `audit.py` (detectors), `capture.py` (recorded runs, clean checkout), `redact.py` (secrets), `github.py` and `verify.py` (owner-decision verification), `ci.py` (CI's record check), `recorder.py`, `records.py`, `cli.py` |
| `tools/agent_ops/experiment/` | the synthetic experiment: `world.py`, `scenarios.py`, `run.py` |
| `tools/mutation_check.py` | the mutation catalogue (AO01 to AO126 for agent-ops) |
| `tests/agent_ops/` | the tests; `test_fixcheck.py` holds each review finding as a test |
| `docs/agent-ops/` | architecture (section 12 limits, section 16 findings), state machine, procedures, roles, event schema, experiment 01, gap report, OpenTelemetry, Grokbot proposal, this file |
| `dev-records/agent-ops/` | the committed synthetic logs and the experiment's attack table |
| `.github/workflows/tests.yml` | CI: the full suite, then `agentops ci-check` |

## Known residual limits

These are not defects to fix in this slice:
- **S7, full actor impersonation.** Closing it needs authenticated principals.
- **R2, a local log rewritten before it is pushed.** Closing it needs an external, durable integrity anchor.
- **Real tasks stop at ACCEPTED** against this repository's GitHub settings today. That is the intended result until
  the owner applies the settings in `procedures.md`.

The other stated limits are in architecture.md section 12.
