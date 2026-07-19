# Agent Kanban Skill

Use this skill when implementing code in a repository that contains an `.agent-board/` directory managed by `boardctl`.

The board is a machine-readable coordination layer for coding agents. It is not merely a checklist. The task files, leases, dependencies, review state, and event log are the source of truth for safe multi-agent work.

## Core principles

1. One task is one Markdown file.
2. The task state is the directory containing the file.
3. Agents claim tasks through `boardctl`; they do not move files manually.
4. `done` means accepted and verification-satisfying, not merely implemented.
5. Long-running work needs heartbeats.
6. Decomposition is explicit: parent tasks wait for children.
7. All non-obvious decisions must be recorded as notes.
8. `board.md` is generated and must not be edited directly.
9. When command syntax or workflow choice is unclear, run `boardctl commands`, `boardctl help <topic-or-command>`, and then `boardctl <command> --help`.

## Expected board layout

```text
.agent-board/
├── config.yml
├── events.ndjson
├── board.md
├── locks/
├── todo/
├── wip/
├── waiting/
├── blocked/
├── review/
├── done/
└── failed/
```

## Worker protocol

When acting as a worker agent:

1. Claim work:

   ```bash
   boardctl claim-next --agent "$AGENT_NAME" --capability backend
   ```

2. Read context:

   ```bash
   boardctl context TASK-0001
   ```

3. Decide whether the task is small enough.

   If the task is too broad, split it:

   ```bash
   boardctl split TASK-0001 --agent "$AGENT_NAME" --file subtasks.yml
   ```

4. Implement only the scope described by the task.

5. Record important decisions:

   ```bash
   boardctl note TASK-0001 --actor "$AGENT_NAME" --text "Decision and rationale."
   ```

6. Run verification:

   ```bash
   boardctl verify TASK-0001 --agent "$AGENT_NAME"
   ```

7. Submit for review:

   ```bash
   boardctl submit TASK-0001 --agent "$AGENT_NAME"
   ```

Do not call `accept` for your own work unless the project explicitly permits self-review.

## Reviewer protocol

When acting as a reviewer:

1. List review tasks:

   ```bash
   boardctl list --state review
   ```

2. Inspect the task and its evidence:

   ```bash
   boardctl show TASK-0001
   ```

3. Re-run or extend verification if needed:

   ```bash
   boardctl verify TASK-0001 --agent reviewer-01 --cmd 'uv run pytest'
   ```

4. Accept or reject:

   ```bash
   boardctl accept TASK-0001 --reviewer reviewer-01
   boardctl reject TASK-0001 --reviewer reviewer-01 --reason "Specific reason."
   ```

## Autonomous loop

For simple one-task automation, use:

```bash
boardctl agent-loop \
  --agent agent-01 \
  --capability backend \
  --command './run-agent.sh {task} {task_file}' \
  --verify \
  --submit
```

The external command receives the claimed task id and task file path through placeholders.

Available placeholders:

- `{task}`: task id;
- `{task_file}`: Markdown card path;
- `{agent}`: agent name;
- `{root}`: repository root.

## Task card schema

A task file starts with YAML frontmatter, followed by Markdown.

```yaml
id: TASK-0001
title: Implement rate limiting
type: task
priority: high
parent: null
depends_on: []
conflicts_with: []
required_capabilities:
  - backend
owner: null
lease_expires: null
attempt: 0
created_at: 2026-07-18T10:00:00Z
updated_at: 2026-07-18T10:00:00Z
affected_areas:
  - src/auth/
verification:
  - uv run pytest tests/auth
verification_status: null
```

Recommended Markdown body:

```markdown
## Context

## Specification

## Acceptance criteria

- [ ] ...

## Out of scope

## Implementation notes
```

## Decomposition rules

Split a task when it has independent parts, broad file impact, uncertain acceptance criteria, or a high risk of merge conflicts.

A subtask should have:

- a single purpose;
- explicit acceptance criteria;
- explicit dependencies;
- minimal file overlap with siblings;
- verification commands when possible.

After a split, the parent moves to `waiting`. When all children are `done`, `boardctl reconcile` or acceptance of the last child returns the parent to `todo` for integration.

## Maintenance commands

```bash
boardctl reconcile   # recover expired leases and release waiting parents
boardctl lint        # check invariants
boardctl render      # regenerate .agent-board/board.md
boardctl graph       # print Mermaid dependency graph
boardctl status      # print board summary
```

## Failure handling

If implementation fails because the task is unclear, use `block` with a concrete reason.

```bash
boardctl block TASK-0001 --agent agent-01 --reason "Need API decision."
```

If implementation fails because the task is not viable, use `fail`.

```bash
boardctl fail TASK-0001 --actor agent-01 --reason "Obsolete after redesign."
```

If an agent crashes, another process should run:

```bash
boardctl reconcile
```

Expired WIP tasks are returned to `todo`, unless they have reached `max_attempts`, in which case they move to `failed`.


## Git-backed execution

When the repository uses Git, prefer a branch/worktree per task:

```bash
boardctl claim-next --agent "$AGENT_ID" --capability backend
boardctl git-start "$TASK_ID" --agent "$AGENT_ID"
boardctl context "$TASK_ID"
# implement inside .worktrees/$TASK_ID
boardctl git-guard "$TASK_ID"
boardctl verify "$TASK_ID" --agent "$AGENT_ID"
boardctl git-commit "$TASK_ID" --agent "$AGENT_ID"
boardctl submit "$TASK_ID" --agent "$AGENT_ID"
```

Rules:

- keep edits inside the task `affected_areas`;
- update the card and add a note before expanding scope;
- never mark a task as done directly from WIP;
- use `review` and `accept` for validation.

## Hardening protocol

Before starting a long autonomous run, check the board:

```bash
boardctl doctor
boardctl lint
```

If the board is unhealthy:

1. stop autonomous workers;
2. run `boardctl backup --reason incident`;
3. run `boardctl repair --dry-run`;
4. run `boardctl repair` only if the proposed actions are safe;
5. run `boardctl lint` again.

Use dry-run for risky transitions when unsure:

```bash
boardctl claim-next --agent "$AGENT_ID" --capability backend --dry-run
boardctl submit "$TASK_ID" --agent "$AGENT_ID" --dry-run
```

Agents must not delete files from `.agent-board/backups/`. These backups are part of the audit and recovery trail.

## Task authoring protocol

When creating new tasks, prefer `boardctl create-from-template` over `boardctl create` whenever the task fits one of the available templates.

Planner agent rules:

1. Choose the most specific template: `bugfix`, `feature`, `test`, `docs`, `refactor` ou `research`.
2. Fill template variables with concrete information; do not leave placeholders.
3. Define `affected_areas` de forma conservadora, mas suficiente.
4. Define `verification` whenever an automatable command exists.
5. Run `boardctl quality TASK-ID` and improve low-scoring cards before leaving them in `todo`.
6. Export `boardctl schema` for external validation when integrating the protocol with editors or CI.
## Human review protocol

When acting as a reviewer, do not implement code changes. Use `boardctl review-start`, inspect `boardctl review-checklist`, add structured comments with `boardctl review-comment`, then either `boardctl review-request-changes` or `boardctl review-approve`. Never approve a task with unresolved `change` or `blocker` comments unless explicitly overriding with a documented reason.

## Simulation protocol

Before launching several autonomous agents on a new repository, run a simulation
scenario or a dry board rehearsal. Use `boardctl simulate` to validate WIP limits,
dependency unblocking, review flow and event logging. Treat simulator stalls as a
signal that task cards may be too constrained, too vague or missing required
capabilities.

## GitHub integration rules

When GitHub integration is available, agents may mirror task cards into GitHub issues and implementation branches into pull requests, but the Markdown board remains authoritative for coordination.

Rules:

1. Use `boardctl github-issue-preview` before creating issues automatically.
2. Prefer `github-issue-link` when an issue already exists.
3. Create PRs only after `git-start`, verification and `git-guard` have succeeded.
4. Link manually created PRs with `github-pr-link`.
5. Do not use GitHub issue assignment as a replacement for `claim` or leases.
6. Do not move a task to `done` merely because a PR was merged; use the board review flow.

Recommended flow:

```bash
boardctl github-issue-create TASK-001 --dry-run
boardctl github-issue-create TASK-001
boardctl claim-next --agent agent-01 --capability backend
boardctl git-start TASK-001 --agent agent-01
boardctl verify TASK-001 --agent agent-01
boardctl git-guard TASK-001
boardctl git-commit TASK-001 --agent agent-01
boardctl github-pr-create TASK-001 --draft
boardctl submit TASK-001 --agent agent-01
```

## Stable protocol requirements

This repository uses the Agent Kanban stable v1.0 protocol when `boardctl version` reports protocol `1.0` and board schema `1`.

Before starting substantial work, run:

```bash
boardctl version
boardctl doctor
boardctl lint
```

If the board reports missing or old schema metadata, do not edit task cards manually. Use:

```bash
boardctl migrate --dry-run
boardctl migrate
```

After migration, run:

```bash
boardctl lint
```

Agents must treat the following as stable protocol rules:

1. Never edit `.agent-board/board.md` directly.
2. Never move task files manually between state directories.
3. Never mark your own implementation `done`; submit it for review.
4. Never bypass `git-guard` without an explicit note explaining why.
5. Never alter the task schema manually to hide validation errors.


## Observability

After a non-trivial agent run, produce operational evidence with `boardctl report`, `boardctl export tasks`, `boardctl export events`, and `boardctl dashboard`. Use these artefacts to review throughput, blocked work, stale WIP, verification status and board health.


## Shared coordination

If `.agent-board/config.yml` sets `coordination_backend: sqlite`, agents must still use only `boardctl` commands. Do not open or modify the SQLite database directly. Markdown task cards remain the source of truth; the database is only used for stronger locks and event mirroring.


## Local orchestration

When asked to run multiple local workers, use `boardctl orchestrate` rather than inventing an ad-hoc loop. Always inspect the plan before a real run when possible:

```bash
boardctl orchestrate plan --agents 3 --command './run-agent.sh {task} {task_file}'
boardctl orchestrate start --agents 3 --iterations 1 --command './run-agent.sh {task} {task_file}' --verify --submit
boardctl orchestrate status
```

A worker launched by orchestration still obeys all normal rules: claim one eligible task, respect `affected_areas`, verify, submit for review, and never mark work directly as done.


## Policy gates

Before submitting work, run `boardctl policy check <TASK-ID> --action submit` when policy gates are configured or when working in a strict repository. If the check is blocked, resolve the failing gate instead of bypassing it. Reviewers should use `boardctl policy check <TASK-ID> --action approve` before approval.


## Audit evidence

When asked to summarise or hand off completed agent work, prefer board evidence over memory. Use:

```bash
boardctl audit governance
boardctl audit task TASK-ID
boardctl audit export TASK-ID --format md
```

Do not claim that a task is compliant, verified, or approved unless the task card, policy report, review metadata, or event log supports that claim.


## Readiness and adoption

Use `boardctl readiness check --strict` before launching agents on a real repository. Use `boardctl adoption-kit` to generate a small onboarding bundle for maintainers. See `docs/READINESS.md` and `docs/ADOPTION_KIT.md`.

## Operational runbooks

Before a planned multi-agent run, operators should generate a runbook:

```bash
boardctl readiness check --strict
boardctl runbook generate
boardctl backup --reason before-agent-run
```

Agents do not need to read the full runbook during normal task execution. They should continue to follow the task protocol through `boardctl`. Human operators use runbooks for launch, monitoring, review, recovery, and closeout.
