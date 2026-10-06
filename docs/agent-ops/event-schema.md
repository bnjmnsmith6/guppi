# The development event, `guppi.agentops.event/1`

One event per line of a task's log: canonical JSON (UTF-8, sorted keys, no insignificant whitespace, integers only, no
NaN), so the stored bytes are the hashed bytes. Parsing is strict: duplicate keys, NaN, floats and non-canonical lines are
refused (`schema.parse_line`). `tests/agent_ops/test_docs.py` checks the kinds listed here against the code.

## Envelope

| Field | Meaning |
|---|---|
| `schema` | `guppi.agentops.event/1` |
| `task_id` | the correlation id `T-YYYYMMDD-xxxxxx`, the same in every event of the task |
| `seq` | position in the log, from 0; a gap, a fork or a reordering fails validation |
| `prev` | the `event_id` before it (null for the first): the hash chain |
| `ts` | UTC write time from the recorder's clock (a claim; the order is `seq`), validated as a timestamp |
| `kind` | the operation type (below) |
| `actor` | the writer: `worker_id`, `principal` (whom the worker acts for, bound by the owner's assignment), `worker_type` (`human`, `agent`, `ci`, `tool`, `script`), `role`, `model`, `tool`, `session` {`id` (required for a worker), `parent_id`, `launcher`}, `synthetic` |
| `basis` | `self_reported`, `tool_recorded` or `external` (architecture.md, section 1) |
| `origin` | who asked for the action: {`kind`: `owner`, `agent`, `script`, `self`, `ci`; `ref`} |
| `repo` | the checkout it was taken in: {`name`, `branch`, `worktree_id` (a label, never a path), `head_commit`} |
| `recorder` | the software that wrote it: {`name`, `schema_version`, `code_sha256` of the tool's source}, validated exactly |
| `refs` | `acknowledges` (failed runs the writer has seen), `based_on` (the last event it read), `github` {`type`, `id`, `pr`} for an owner decision, `synthetic`, `idempotency_key` (a retry under it returns the event already written; a different event under it is refused), `attempt` (a per-attempt nonce on a records branch, so a push whose acknowledgement was lost is not written twice) |
| `body_sha256` | sha256 of the canonical body |
| `body` | the kind-specific content |
| `event_id` | sha256 of the canonical envelope without `event_id` and `body` (it commits to the body through `body_sha256`) |

Because the id commits to the body only through its hash, an owner-approved expunge can replace a body that leaked a
secret with `{"expunged": true}` while every id and the chain still verify (procedures.md, "If a secret leaks"). Only
free-text kinds can be expunged (`observation`, `question`, `gap.report`, `history.report`, `instrumentation.proposed`),
a marker is valid only where a later `owner.decision` `expunge` names the event (verified on GitHub, in a real task),
and no writer may use the marker as a body.

## Kinds

Who may write each kind, and its basis (`state-machine.md` has the rules about when).

```kinds
task.reported: first event of a task; anyone; self_reported
criteria.set: owner decision, transcribed by a principal holding no role; external
role.assigned: owner decision, transcribed by a principal holding no role; external
approval: owner decision, transcribed by a principal holding no role; external
owner.decision: owner decision, transcribed by a principal holding no role; external
ci.result: any assigned non-author; external
transition.refused: written by the store itself; tool_recorded
observation: any assigned worker; self_reported
hypothesis: any assigned worker; self_reported
hypothesis.status: any assigned worker (not for its own hypothesis, except withdraw or supersede; never an author or implementer for support or refutation); self_reported
question: any assigned worker; self_reported
review: any assigned worker; self_reported
finding.disposed: a non-author not holding the implementer role (not for owner-only findings); self_reported
run: any assigned worker, through the recorder; tool_recorded
task.transition: any assigned worker, subject to the guards; self_reported
external.verified: a release guardian that authored nothing (in a real task, only the verifier principal); external
merge.observed: disabled in v1 (refused, merge_disabled); with the dormant implementation on, a release guardian that authored nothing (in a real task, only the verifier principal), through agentops observe-merge; external
patch.submitted: implementer; self_reported
verification.verdict: verifier; self_reported
release.check: release_guardian; self_reported
observation.plan: release_guardian; self_reported
post_change.check: release_guardian; self_reported
gap.report: observability_auditor; self_reported
instrumentation.proposed: observability_auditor; self_reported
history.report: historian; self_reported
```

## Bodies of the main kinds

- **`task.reported`**: `title`, `observation` (the symptom), `detection` {`channel`, `introduced_by`}, `synthetic`,
  `data_class` (`synthetic` or `repository`; a label the writer sets, checked against `synthetic`; household data is
  not a class, and is refused only where a pattern recognises it), `repository_root` (the root commit, which binds a
  synthetic task to its sandbox).
- **`criteria.set`** (owner): `criteria` [{`id`, `type`: `defect` | `preserve`, `statement`, `check` {`tests`: pytest node
  ids under `tests/`}}], `criteria_hash`, `base_commit`, `oracle_ref` (default the base), `approved_oracle_paths`,
  `require_first_principles_review`, `decided_by` {`login`}. A new `criteria.set` replaces the criteria and their hash, which
  voids every verdict on the old ones.
- **`role.assigned`** (owner): `worker_id`, `principal`, `role`, `work_order` {`scope_paths`, `allowed_tools`, ...}.
- **`hypothesis`**: `hypothesis_id`, `claim`, `cause` {`location`, `mechanism`}, `falsifier` {`check`,
  `expected_if_false`}, `competes_with`, `assumptions`. **`hypothesis.status`**: `hypothesis_id`, `status` (`supported`,
  `refuted`, `withdrawn`, `superseded`), `because` (event ids of recorded runs).
- **`run`** (written by the recorder): `intent` {`purpose`: `reproduce` | `verify` | `regression` | `explore` | `mutation` |
  `command`, `expect`: `fail` | `pass` | `unknown`, `criteria`} declared before running; `subject` {`kind`, `commit`,
  `code_tree`, `oracle_ref`, `overlay`}:
  - `export` (`agentops check`): the commit and the oracle ref fetched by id into a fresh controller clone, the tree
    materialized from its objects with the oracle of `oracle_ref` (`overlay` {`restored`, `removed`}), run isolated.
    **Only an export is evidence**: reproduction, claim support, acceptance, `no_change_needed`, REGRESSION and the
    synthetic post-change check all read exports.
  - `checkout` (`agentops run`): a command in the worker's own checkout, a diagnostic only; `oracle_ref` and `overlay`
    are null, and `worktree` {`clean`, `modified`, `stray` (at most 100 paths, with `stray_count`), `ignored` (ignored
    real virtualenvs, with `ignored_count`), `error`} describes the checkout for the record. No gate or detector counts
    it, except that a claim citing it is contradicted by its failures (FALSE) and an unexpected failure must be
    acknowledged (IGNORED).

  `argv` (no argument text: the program's plain base name, or `[OMITTED]`, then one `[OMITTED]` per argument);
  `exit_code`, `exit_meaning`, `timed_out`, `error`; `started_at`, `ended_at`, `duration_ms`; `stdout` and
  `stderr` {`sha256` of the scrubbed, normalized output, `bytes`, `lines`}: **no output text is recorded** (the CLI shows
  it to the worker on stderr); `redactions`; `junit` {`counts`, `total`, `cases` [{`id`, `outcome`}]} (an id is kept only
  in a plain shape: module, class and function names and a parameter id of letters, digits and `_ . -`; anything else,
  or anything a pattern finds, is replaced whole by `[REDACTED]`; a failed redacted case still contradicts a claim);
  `env` (interpreter, platform, git and pytest versions, a hash of the installed distributions, and which
  outcome-affecting variables are set: each value null, except the task id in `GUPPI_AGENT_TASK`); `confinement` {`env`: `allowlist` |
  `inherited`, `net`: `off` | `unavailable` | `inherited`}; `env_dropped_count`.
- **`patch.submitted`**: `hypothesis_id`; `candidate` {`base_commit`, `head_commit`, `code_tree`, `change_id`, `on_main`
  (computed from git), `branch` (the worker's label)}; `classification` (control plane, oracle, records, code, oracle
  changes, test additions, persistent state, violations; computed); `files`; `test_awareness` hits; `claims`
  [{`claim_id` (unique), `criterion_id` (a criterion of the task), `assertion` (`passes`), `tests` (some of that
  criterion's node ids), `supported_by`: run event ids}], each checked when the patch is written; `uncertainties`
  (non-empty); `rollback` {`persistent_state`, `instructions`}. No `status` or `done` field is accepted.
- **`verification.verdict`**: `verdict` (`accept` | `reject`), `candidate` {`head_commit`, `code_tree`}, `criteria_hash`,
  `per_criterion` [{`criterion_id`, `base_run`, `candidate_run`}], `cause_assessment` {`hypothesis_id`, `assessment`:
  `corroborated` | `untested` | `refuted` | `disagree`, `alternative_cause`}, `challenges`, `uncertainties`, `reason`.
- **`review`**: `lens` (for example `first_principles`), `candidate` {`head_commit`, `code_tree`} (optional), `blocking`,
  `findings`, `resolves` (event ids of the same reviewer's earlier blocking reviews that this one resolves).
- **`approval`** (owner): `decision` (`approve` | `decline`), `candidate` {`head_commit` (40 hex digits), `code_tree`
  (64 hex digits)}; anything else is refused (`invalid_approval`).
- **`merge.observed`** (disabled in v1: refused with `merge_disabled`. With the dormant implementation on, the release
  guardian writes it; there is no `merge` kind: no agent records the owner's merge as a decision):
  exactly `pr` (an integer > 0), `merged` (a boolean), `merge_commit` (40 hex digits, or null when not merged), `head`
  (40 hex digits: the pull request's head), `base` (the branch it went into), `merged_by` (a login or null),
  `tree_check` ({`matches` (a boolean), `problem`} computed by the recorder in a controller clone, or null when the
  merge's commits could not be read), `problems` (at most 20 strings: what GitHub's facts show against the owner's
  merge), `observed_at`, `source` (`github` in a real task, `synthetic` in a synthetic one). Anything else is refused
  (`invalid_merge_observation`) and never stored. CI recomputes the tree check for a real task's log.
- **`owner.decision`**: `decision` (`unblock`, `close` with `resolution`, `reopen`, `rollback` with `revert_commit`,
  `dispose` with `keys`, `defer`, `decline`, `approve_oracle_change` with `paths`, `expunge` with `event_id`), `reason`.
- **`ci.result`**: `run_id`, `workflow`, `event`, `head_sha`, `tested_sha`, `conclusion`, `attempts` [{`n`, `conclusion`}].
- **`external.verified`**: `subject` (an external event's id, or `main_branch_controls`), `verified`, `problems`,
  `facts`, `verified_at`.
- **`gap.report`**: `guppi.agentops.gap_report/1` (gap-report.md). **`history.report`**: `guppi.agentops.history/1`.

## The mission's fields, and where each is recorded

| Field the owner listed | Where |
|---|---|
| event id, timestamp, task id | `event_id`, `ts`, `task_id` |
| worker identity, worker type, model or tool | `actor` |
| repository and base commit, branch or worktree, current commit | `repo`; `criteria.set.base_commit`; `patch.submitted.candidate` |
| operation type; user or request origin | `kind`; `origin` |
| objective; acceptance criteria | `task.reported`; `criteria.set` |
| hypothesis; assumptions | `hypothesis` (`claim`, `cause`, `assumptions`) |
| evidence inspected | `observation` (by reference), `hypothesis.status.because` |
| commands executed; files changed; diff hash | `run`; `patch.submitted.files`; `candidate.change_id` and `code_tree` |
| tests requested; tests executed; exact results | claims' `tests` and criteria; `run.junit.cases` with each outcome |
| CI run and check ids, results | `ci.result` |
| mutation results | `run` with `intent.purpose` `mutation` (and the mutation report in experiment-01.md) |
| reviewer findings | `review`, `finding.disposed`; detector findings are recomputed, never stored |
| unresolved questions; known blind spots | `question`; `blind_spots` and `unresolved_questions` on any body; the historian's report |
| approval state; merge commit; deployment state | `approval` and its `external.verified`; `merge.observed.merge_commit`; no deployment exists yet |
| rollback information | `patch.submitted.rollback`; `owner.decision` `rollback` |
| post-change verification result | `observation.plan`, `post_change.check`, `ci.result` |

## Never recorded

What the scans recognise (best effort; procedures.md, "What the scans can and cannot see"): credentials (an event
holding a recognisable one is refused, and the refusal keeps only detector names and plain-field JSON paths); environment
variable values outside the allow-list (PYTEST_ADDOPTS, PYTHONPATH, PYTHONHASHSEED, PYTHONWARNINGS, PYTHONSTARTUP,
PYTHONDONTWRITEBYTECODE, TZ, LANG, LC_ALL, CI, GUPPI_AGENT_TASK; v1 records which are set, and no value but the task
id's); **any command output** (only its sha256, size and line count; the text is shown to the worker and never
stored); **any command-line argument**; a test id outside the plain shape; in recorded test ids, host names, home
directories and checkout paths (replaced by `<HOST>`, `<HOME>`, `<WT>`; text a worker writes itself is not rewritten);
personal data
(e-mail addresses other than no-reply and example domains, private and link-local addresses, MAC addresses); free text
over 4096 characters.
