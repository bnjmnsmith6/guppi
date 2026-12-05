# Safe operating procedures

Each procedure the owner asked for, and what enforces it. Four kinds of enforcement, from strongest to weakest:

- **refused**: the recorder or the state machine refuses the event, and records the refusal;
- **CI**: `agentops ci-check` (including, for a real task's log, the replay of acceptance and the recomputations from
  git) or the pytest gate fails the pull request or push;
- **flagged**: a detector raises a finding that blocks acceptance or approval until someone allowed disposes of it;
- **owner only**: only a GitHub setting or the owner's review can enforce it. The tooling says so where it matters.

| Procedure | Enforcement |
|---|---|
| Agents work only on branches or worktrees | refused: a candidate on `main`, by name or because its head is already on main (computed by the recorder from git; `main_branch`); owner only: a ruleset that stops anyone pushing to `main` |
| Agents never commit directly to `main` | owner only (a ruleset); this repository has none today |
| Agents never merge without the owner's approval | no agent merges or records a merge: v1 has no merge action, no `merge` record, and merge observation is disabled (`merge_disabled`), so its control plane ends at APPROVED. The owner merges on GitHub and watches `main` outside it; owner only: merge rights |
| No secrets in prompts, logs, artifacts or commits | records: structured and secret-minimized by construction (no command output, command-line argument or environment value is stored; a test id is kept only in a plain shape that cannot hold an assignment); then refused (a secret and personal-data scan of the whole event before it is sealed and on export; a refusal never echoes what it refused); CI rescans every file and event under `dev-records/` at the commit that adds it. Commits, diffs, commit messages and prompts: not scanned by this tooling; owner only (GitHub secret scanning and push protection). Detection is defense in depth, best effort (below) |
| Least privilege for repository and tool access | flagged: commands outside the work order's allowed tools (TOOL), files outside its scope (SCOPE); owner only: token scopes |
| No destructive repository operation without approval | owner only (rulesets); a records branch whose log no longer extends what a reader saw, or that holds a merge commit, is refused by that reader; push CI refuses a push that does not extend the previous tip (a branch deleted and created again is caught only by readers that saw it); otherwise a manual check by the Release Guardian (below), not built |
| No rewriting test expectations to make a failing change pass | refused: acceptance judges the candidate with the base's tests and configuration; flagged: any oracle change (ORACLE, owner-only disposal) |
| A changed acceptance criterion is called out separately | refused: criteria are the owner's, frozen by hash; a change voids every earlier verdict |
| Existing falsifications and failed experiments stay in history | refused: logs are append-only, and only free-text events can be expunged (never a refusal, a verdict or a run); CI: committed logs only grow, commit by commit and against the merge base; the historian's report lists failed attempts and refusals |
| A reviewer can tell code changes from test-oracle changes | computed: every changed file's class (control plane, oracle, records, code), from git, reported by CI |
| Skipped tests are visible and justified | CI: any skipped, xfailed, xpassed or deselected test fails the job; refused: a skipped or missing criterion test is never acceptance evidence |
| A CI failure cannot be overridden silently | flagged: a recorded failed attempt of a CI run on the candidate (CI_FAILED), even if a re-run passed; refused in a real task: APPROVED needs a verified CI run of the candidate head with every attempt successful; owner only: required checks |
| Rollback instructions when persistent state is affected | refused: a patch touching a persistent-state path without them (`rollback_required`) |
| A failed verification returns to investigation, never an automatic second patch | refused: REJECTED leads only to a hypothesis or to triage; a rejected candidate is never accepted |
| No silent jump from IMPLEMENTED to ACCEPTED | refused: `invalid_transition`; acceptance needs an independent verifier's evidence |
| No role silently grants itself acceptance | refused: roles come only from the owner, transcribed by a principal that holds no role; authors and implementers cannot verify, dispose of findings, assess the cause or move the task through release; refusals are recorded |

## The owner's GitHub settings (what only the owner can do)

The checks above stop a worker that uses the tooling. Only GitHub can stop a worker that does not. **Today:** agent
sessions here act under the owner's login with admin rights; `main` has no protection or ruleset; pull requests #1 to #5
were opened and merged under that login, and #5 has no review. Owner approval is therefore a convention here, not a
control, and a real task cannot pass APPROVED (`approval_unverified`, `owner_review_not_enforced`).

To make approval a control, in order of value:

1. **A separate identity for agents.** A GitHub App or a machine user, with contents and pull-request write on this
   repository only; no administration, workflows, secrets or environments permission; no review or merge rights. Stop
   giving agent sessions the owner's token.
2. **A ruleset on `main`:** pull request required; one approval from a code owner; dismiss stale approvals; require
   approval of the most recent push; required check `test` (the job of the `tests` workflow; pinned to GitHub Actions); block force pushes and deletion;
   no bypass for agents; merge commits or squash only.
3. **CODEOWNERS** naming only the owner for `.github/`, `tools/agent_ops/`, `tools/agentops.py`, `tools/mutation_check.py`,
   `tests/`, `pyproject.toml`, `dev-records/` and `docs/experiments/`, so a pull request that edits the workflow or this
   tooling cannot pass without the owner's review (the tooling can only show such an edit).
4. **Rulesets on `agent/**` and `agent-ops/records/**`:** no force push, no deletion; tags created by the owner only;
   auto-merge off.
5. **An agent permission deny list** for the owner to adopt in agent sessions: merging a pull request, enabling auto-merge,
   approving reviews, pushing to `main`, deleting Actions runs. No agent may apply this to itself.
6. **Optionally, GitHub verification in CI.** CI runs offline and does not repeat the release guardian's GitHub check.
   A CI job with a read-only token (`pull-requests: read`) running `agentops verify-github` for the real-task logs a
   pull request adds would close that. It is the owner's call: the job would see a token in a run that also executes the
   pull request's code.

**Owner decision, 2026-11-14: write access on `agent/**` branches, not a fork.** The agent identity is the machine user
`guppi-grokbot`, a collaborator with the **Write** role (not admin) on this repository. It pushes to `agent/**` branches
here and opens pull requests from them, instead of working from a read-only fork. Enforcement is GitHub's: the `Main`
ruleset (pull request required, one code-owner approval, dismiss stale approvals, approval of the most recent push,
required check `test`, no deletion or force push, empty bypass list); CODEOWNERS naming only the owner; and the
`agent-branches` ruleset (no deletion or force push on `agent/**`, `agent-ops/records/**` and `claude/**`). As
configured on 2026-11-14, the required check is not pinned to an app and the `Main` ruleset also allows rebase merges.

**How a merge is recorded.** In v1, it is not: merge observation is disabled (architecture.md section 17), so a task's
record ends at APPROVED. The owner merges the pull request on GitHub, and nothing else merges; watching `main` after
it is the owner's, outside the control plane. With the dormant implementation on (an owner decision, after its open
findings are fixed), the release guardian (in a real task, the verifier principal) would run
`agentops observe-merge --pr N --repo <a clone holding the merge>`:
it reads the pull request through the GitHub API (read-only; `GITHUB_TOKEN` only if the repository is private), checks
in a fresh controller clone that the merged tree is exactly the approved change, and records `merge.observed`. If
GitHub cannot be read or answers with something that is not a pull request, nothing is recorded. A wrong observation
(the merge not yet done, another head, a problem) is refused at MERGED with `merge_not_effective` and never blocks
the next one: run `observe-merge` again once the merge is right.

**How the owner records a decision.** In an issue or pull-request comment that names the task and carries the
decision's line, `Agent-Decision: <kind> <sha256>`, where the hash is of the transcribed decision without its reason
(`github.decision_line`). The transcriber prints the line to paste; the guardian's verification fails if the comment
does not carry it, so one comment cannot verify a different decision.

## Stacked pull requests

A stacked pull request is one whose base is another pull request's branch, not `main`. Agent branches cannot be deleted
(the `agent-branches` ruleset), so GitHub never retargets a stacked pull request when its base merges: merged afterwards,
it lands on the dead base branch, not on `main`. This happened on 2026-11-24 (7:50 PM CT): #38 (base `agent/di2-spec`)
merged 24 seconds after its base #36 merged into `main`, and the DI-2 code stayed off `main` until #39 carried it over.

**Rule.** Before the base pull request merges, the worker retargets every pull request stacked on it to `main` (changing
a pull request's base is allowed for the agent identity; it rewrites nothing). Only then is the base handed to the owner
to merge, and the merge list sent to the owner names the order. A pull request whose base is not `main` is never put on
the owner's merge list. If a stacked pull request does merge into its base after the base landed, the fix is a new pull
request from that base branch to `main`, never a force push or a rebase.

**Check.** `python3 tools/stacked_pr_check.py plan --prs <file>` reads a saved
`gh pr list --state open --json number,headRefName,baseRefName,isDraft` and lists every retarget still needed (exit 1 if
any). `tools/stacked_pr_check.py ci --base <base>` warns on a pull request whose base is not `main` and fails once that
base is already in `main`; wiring it into CI is a `.github/workflows` change, so it is the owner's (code-owner review).
Neither replaces the rule: a check runs at the last push, not at the moment of the merge.

## Destructive operations

Any non-fast-forward push, ref or tag deletion or move, history rewrite (rebase, amend or reset of pushed commits,
filter-repo), deletion or edit under `dev-records/` or `docs/experiments/`, closing or merging a pull request, or changing a
setting or workflow is destructive. **Procedure:** the worker asks; the owner approves in a comment that names the exact
operation and the task; the worker records the operation. Until rulesets block force pushes and deletions, the Release
Guardian checks the repository's activity for force pushes and deletions on the task's branches before each release
check: a manual step in this foundation, not a tool. A request and approval event (`destructive.requested`, `destructive.approved`, `destructive.executed`) is specified
here and not built in this foundation.

**Records branches.** Merge a records pull request as it is. After a merge commit the branch may stay; after a squash
or a rebase, delete the branch. Recorders follow the log onto main either way, but a kept branch no longer descends from
main's copy, so the next records pull request would conflict, and resolving that adds a merge commit. Never update a records branch from main ("Update branch"): a merge
commit on a records branch is refused by every reader and by CI. Do not require records branches to be up to date
with main in a ruleset. A squash merge of a *code* pull request leaves the approved head reachable only from
`refs/pull/N/head`, which CI fetches on a best-effort basis to re-derive a real task's log.

## What the scans can and cannot see

Secret and personal-data detection is best effort. The known-value check finds the values of the writer's own
credential variables, raw or encoded (a variable is a credential variable when a word of its name is, or ends in, a
credential word: `DB_PASSWORD`, `PGPASSWORD`, `NGROK_AUTHTOKEN`; never `PWD`, an id, a URL, a path or a socket). The
patterns find token prefixes, private keys, authorization headers, URL credentials and `name=value` pairs: any value
when the name ends in a credential word, a credential-shaped value when the word is inside a longer name. A quoted
value is taken as it stands only when it holds no quote character and no backslash; anything else after an opening
quote is ambiguous and is redacted to the end of the line (over-redaction, never a guess). None of this is the
boundary: command output, command-line arguments and environment values, the free text a tool produces or is
given, are never recorded at all. Personal data
means e-mail addresses, private and link-local addresses and MAC addresses. A credential with no recognisable shape
held in no variable, a password written in prose with no name before it, a name, a street address or a phone number
pass. Keep work synthetic, and treat a record as
something that will be read by others.

## If a secret leaks

1. Rotate the credential first, and assume it was used once pushed.
2. If the event is free text (an observation, a question, or a gap, history or instrumentation report), the
   owner approves an expunge in a comment naming the event; the transcriber records `owner.decision` `expunge` with the
   event id, and that line's body is replaced by `{"expunged": true}`. The ids and the chain still verify, the log still
   replays, and CI accepts exactly that change (`records.append_only_with_expunges`); a marker without a later decision
   naming it is invalid, and in a real task the decision must be verified on GitHub (once verified, a later failed check
   of that comment does not take the approval back: the body cannot come back). Nobody can write the marker as a
   body of their own (`reserved_body`). A refusal, a verdict, a run, or any event whose body the state machine reads cannot be
   expunged (`not_expungeable`): for those, rewriting history is the owner's destructive decision.
3. The value remains in git history. Removing it from history is a destructive operation for the owner to decide.

## Running agents in this foundation

- Synthetic work only (`data_class` `synthetic`), in a throwaway sandbox repository with no remote other than a local bare
  one.
- Before and after an agent run, record the state of the GUPPI clone (refs, status) and of GitHub (open pull requests,
  branches, tags); any change in that window is reported.
- Agent sessions here hold the owner's GitHub credential and network access. The tooling cannot take them away; the report
  of any run says so.
