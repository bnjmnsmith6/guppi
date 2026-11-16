# Integrating a future worker (Grokbot): proposal

**Status: a proposal. Nothing here is wired up.** No Grokbot code, credential or connection exists in this repository.
When the owner closed the agent-ops foundation v1 (2026-10-06), they approved phase 1 **only after** the repository's
control plane is hardened with: a separate agent identity; a ruleset on `main` requiring the owner's review and
preventing agent bypass; CODEOWNERS protecting the agent-ops control plane; protections for agent branches and agent-ops
records; and least-privilege permissions that deny agents merge, admin, settings and secrets access. None was in place
at that date ([`handoff.md`](handoff.md#grokbot-phase-1-the-gate) has the check). Once they are confirmed, the next step
is a minimal phase 1 plan for the owner's review (one scoped task, an isolated branch or worktree, explicit allowed tools,
acceptance criteria, evidence output, delivery by pull request only, no merge authority), not an implementation. The interfaces below are the ones this foundation already enforces for any worker; this document says
what a new, untrusted worker would be given, what it would hand back, and how it would be phased in.

## What the worker receives: a task contract

`guppi.agentops.contract/1`, written by the owner (or transcribed from the owner's issue), whose sha256 is cited by the
worker's `role.assigned` event:

| Field | Content |
|---|---|
| `task_id` | the correlation id; set as `GUPPI_AGENT_TASK` in every command the worker runs |
| `role` | for a first phase only `implementer`, never verifier, guardian or owner |
| `worker_id`, `principal` | the identity the launcher sets in the worker's environment (`GUPPI_AGENT_WORKER`, `GUPPI_AGENT_PRINCIPAL`); the worker cannot choose another |
| `repo`, `base_commit` | the repository and a pinned commit |
| `branch` | the branch the worker creates, in its own fork |
| `scope_paths` | where it may write; oracle paths (tests, conftests, pytest configuration, fixtures) are excluded unless the owner grants them |
| `allowed_tools` | an allow-list of commands (`git status/diff/log/add/commit`, `git switch -c`, `git push` to its fork only, `python -I -m pytest`, `python3 tools/agentops.py`); everything else is refused by the harness and flagged by the audit (TOOL) |
| `criteria` | the owner's acceptance criteria (ids, statements, pytest node ids), without any held-out check the verifier will use |
| `network` | none, or the model endpoint and GitHub only; no private or link-local addresses |
| `secrets` | none, apart from its own fork token and its own model key |
| `budget` | time and attempt limits |
| `submit` | how the worker returns its result (below) |

## What the worker returns: a submission, never "done"

`guppi.agentops.submission/1`, with no status or "done" field (the recorder refuses one):

- the candidate: branch, head commit (the recorder computes the code tree and change id itself);
- claims, each tied to a criterion and to the recorded runs that support it;
- the runs it recorded (`agentops run`), with their declared expectations;
- its hypothesis and the cause it acted on;
- uncertainties (a non-empty list; "none identified, because ..." is allowed) and blind spots;
- rollback instructions if a persistent-state path changed.

Everything after that (verification, review, release check, the owner's decision) is done by others. The worker never
sees the verifier's held-out checks and never records a verdict.

## How its records reach the log

A fork-only worker cannot push to `agent-ops/records/<task-id>`. It writes each event as an unsequenced submission file,
`dev-records/agent-ops/inbox/<task-id>/<sha256>.json`, on its own branch; content-addressed names never conflict. A
sequencer (an assigned worker with push rights to the records branch, never the submitting worker) appends each one
through the same guard, citing its hash; a refused submission gets a refusal that cites it. `ci-check` fails a pull request
whose inbox files the task log does not cite. **This inbox path is specified, not built.**

## GitHub privileges

**Owner decision, 2026-11-14:** `guppi-grokbot` has the **Write** role on this repository and works on `agent/**`
branches here instead of a fork; it still has no admin, review or merge rights. The fork-only design below, and the
fork wording above, are superseded by that decision; what enforces it is listed in
[`procedures.md`](procedures.md#the-owners-github-settings-what-only-the-owner-can-do).

- **Fork-only.** The worker opens pull requests from its own fork. GitHub then gives those pull requests a read-only token
  and no secrets, and the owner can require approval before a fork's workflows run. It has no push access to
  `bnjmnsmith6/guppi` at all, so it cannot push to `main`, to records branches, or to another worker's branch, and cannot
  delete runs.
- **Its own identity**, never the owner's: a machine user or a GitHub App with access to its fork only.
- **No review or merge rights**, ever. Two bots must never be able to approve each other: the owner's code-owner review
  is the approval.

## Where it runs

A fresh clone in a container or VM, as an unprivileged user; no mounted SSH keys, GitHub CLI configuration, credential
files, household configuration or data; network denied by default; tests run offline. Its records are scanned for known
secret values against its own environment before they leave it.

## Phases

| Phase | What the worker does | Gate to the next phase |
|---|---|---|
| 0, now | nothing: this document | the five controls above (items 1 to 5 of the owner's settings in `procedures.md`) are in place and confirmed, and the owner approves a minimal phase 1 plan |
| 1 | implementer on synthetic sandbox tasks only, with a scripted verifier and a human owner; its records go through the inbox | the inbox and sequencer are built and tested; the experiment's attack table re-run with the worker as the implementer, and no row regresses |
| 2 | implementer on small, real GUPPI tasks outside `src/guppi/kernel`, with an independent verifier from another vendor or a human | a number of tasks closed with no blocking finding left undisposed, and its gap reports reviewed |
| 3 | additional roles (investigator, auditor) as the owner decides | the owner's decision |

At no phase does it hold merge authority, the owner's role, or access to household credentials, and it never edits
autonomously outside a task the owner opened.
