# boardctl command reference

## Discovering commands

```bash
boardctl --help
boardctl commands
boardctl help claim-next
boardctl help git
boardctl <command> --help
```

Use `boardctl commands` for a grouped catalogue and `boardctl help <topic>` for example-driven guidance. See `docs/CLI_HELP.md` for details.

## Initialisation

```bash
boardctl init
```

Creates `.agent-board`, state directories, `config.yml`, and `events.ndjson`.

## Creating tasks

```bash
boardctl create TASK-0001 "Implement rate limiting" \
  --priority high \
  --affected-area src/auth/ \
  --required-capability backend \
  --verification 'uv run pytest tests/auth/test_rate_limit.py'
```

## Finding and claiming work

```bash
boardctl next --agent agent-01 --capability backend
boardctl claim TASK-0001 --agent agent-01 --capability backend
boardctl claim-next --agent agent-01 --capability backend
```

`claim-next` is the preferred command for autonomous agents because it handles the common race where another agent claims the selected task first.

## Keeping a lease alive

```bash
boardctl heartbeat TASK-0001 --agent agent-01
```

## Managing dependencies

Use `boardctl depends` instead of editing `depends_on` directly in Markdown. The command validates that referenced tasks exist and rejects dependency cycles.

```bash
boardctl depends TASK-0003
boardctl depends TASK-0003 --depends-on TASK-0001
boardctl depends TASK-0003 --depends-on TASK-0001 --depends-on TASK-0002
boardctl depends TASK-0003 --remove TASK-0001
boardctl depends TASK-0003 --set TASK-0001 --set TASK-0002
boardctl depends TASK-0003 --clear
boardctl depends TASK-0003 --depends-on TASK-0001 --dry-run
```

## Adding notes

```bash
boardctl note TASK-0001 --actor agent-01 --text "Chose token bucket over fixed window."
```

## Verification

```bash
boardctl verify TASK-0001 --agent agent-01
boardctl verify TASK-0001 --agent agent-01 --cmd 'uv run pytest tests/auth'
```

## Review

```bash
boardctl submit TASK-0001 --agent agent-01
boardctl accept TASK-0001 --reviewer reviewer-01
boardctl reject TASK-0001 --reviewer reviewer-01 --reason "Missing concurrency test"
```

## Blocking and failure

```bash
boardctl block TASK-0001 --agent agent-01 --reason "API contract undecided"
boardctl unblock TASK-0001 --actor human
boardctl fail TASK-0001 --actor human --reason "No longer needed"
```

## Splitting tasks

```bash
boardctl split TASK-0001 --agent agent-01 --file examples/split.yml
```

The parent moves to `waiting`; children are created in `todo`.

## Context bundle

```bash
boardctl context TASK-0001
```

Prints the task card plus dependency and child summaries. This is useful for injecting task context into an agent prompt.

## Agent loop

```bash
boardctl agent-loop \
  --agent agent-01 \
  --capability backend \
  --command './run-agent.sh {task} {task_file}' \
  --verify \
  --submit
```

Placeholders available in `--command`:

- `{task}`: task id;
- `{task_file}`: path to the claimed task Markdown file;
- `{agent}`: agent name;
- `{root}`: repository root.

The command claims one task, runs the external command, records stdout/stderr as an auditable note, optionally verifies, and optionally submits.

## Maintenance and hardening

```bash
boardctl reconcile
boardctl lint
boardctl render
boardctl graph
boardctl status
boardctl list --eligible
boardctl doctor
boardctl validate-card TASK-0001
boardctl backup --reason before-risky-change
boardctl repair --dry-run
boardctl repair
```

### `boardctl doctor`

Diagnoses board health. It reports lint/schema errors, stale lock files, expired WIP leases and recommended recovery actions. Use `--json` for machine-readable output.

### `boardctl validate-card TASK`

Validates one card schema: required fields, list-valued fields, timestamp formats, priority values, WIP lease fields and done-task verification evidence.

### `boardctl backup --reason TEXT`

Creates a timestamped snapshot under `.agent-board/backups/`.

### `boardctl repair`

Creates a backup, removes stale locks, reconciles expired leases, unblocks waiting parents when possible and regenerates `board.md`.

Options:

- `--dry-run`: print planned repair actions without mutating the board.
- `--rename-cards`: rename Markdown files to match task ids.
- `--stale-lock-minutes N`: choose the stale-lock threshold.

## Dry-run transitions

```bash
boardctl claim TASK-0001 --agent agent-01 --dry-run
boardctl claim-next --agent agent-01 --capability backend --dry-run
boardctl submit TASK-0001 --agent agent-01 --dry-run
boardctl release TASK-0001 --agent agent-01 --dry-run
boardctl block TASK-0001 --reason "Need decision" --dry-run
boardctl fail TASK-0001 --reason "Obsolete" --dry-run
```

Dry-run commands check whether the transition would be accepted but leave the board unchanged.


## Git commands

### `boardctl git-start TASK --agent AGENT`

Creates or reuses a task branch and, by default, a worktree under `.worktrees/TASK`.

Options:

- `--base REF`: choose the base ref; defaults to current `HEAD`.
- `--no-worktree`: checkout/use the branch in the current worktree instead of creating a separate worktree.

### `boardctl git-status TASK`

Shows the branch, worktree, base revision, changed files and guard result for a task.

### `boardctl git-guard TASK`

Checks that changed files are within `affected_areas`. Exits with status `1` if there are violations.

### `boardctl git-commit TASK --agent AGENT`

Runs `git-guard`, stages changes in the task workspace and commits them. Stores the commit SHA in the task metadata.

Options:

- `--message TEXT`: custom commit message.
- `--no-guard`: skip affected-area validation.

### `boardctl agent-loop` Git flags

- `--git-start`: create/reuse task Git workspace before running the command.
- `--git-no-worktree`: use current worktree with `--git-start`.
- `--git-guard`: validate changed files after the command.
- `--git-commit`: commit task changes before optional submission.

## Schema e templates

### `boardctl templates [NAME]`

List available templates or show metadata for a template.

```bash
boardctl templates
boardctl templates bugfix
```

### `boardctl create-from-template`

Create a task from a template.

```bash
boardctl create-from-template TASK-0100 "Add installation guide" \
  --template docs \
  --var 'context=New users need installation instructions.' \
  --affected-area README.md
```

### `boardctl schema`

Export the JSON Schema for task cards.

```bash
boardctl schema > task-card.schema.json
```

### `boardctl quality TASK-ID`

Run a heuristic quality analysis for a task card.

```bash
boardctl quality TASK-0100
```

## Human review commands

### `boardctl review-queue [--reviewer NAME]`

Lists cards in `review/`. When a reviewer is provided, cards already assigned to that reviewer and unassigned cards are prioritised.

### `boardctl review-start TASK-ID --reviewer NAME`

Assigns a reviewer and records `review_status: in_review`.

### `boardctl review-checklist TASK-ID`

Prints a generated checklist for the current card, including verification and review-comment signals.

### `boardctl review-comment TASK-ID --reviewer NAME --severity LEVEL --text TEXT [--path PATH]`

Adds a structured review comment. `LEVEL` is one of `info`, `suggestion`, `change`, or `blocker`.

### `boardctl review-request-changes TASK-ID --reviewer NAME --reason TEXT`

Adds a `change` comment and moves the task back to `wip/`.

### `boardctl review-approve TASK-ID --reviewer NAME [--note TEXT] [--allow-blocking-comments]`

Approves the review and moves the task to `done/`. Approval is refused while `change` or `blocker` comments exist unless explicitly overridden.

## Simulation and metrics

```bash
boardctl sim-init --tasks 12
boardctl simulate --agents 4 --steps 80 --seed 7
boardctl metrics
boardctl events --limit 50
```

- `sim-init` creates a deterministic synthetic workload.
- `simulate` runs local agents using normal board transitions.
- `metrics` summarises current board health and event counts.
- `events` prints the append-only event log.

## GitHub commands

These commands are optional and use the GitHub CLI (`gh`) when network access is needed.

### `boardctl github-issue-preview TASK-ID`

Shows the GitHub issue title, labels and body that would be generated from a task card.

### `boardctl github-issue-create TASK-ID [--label LABEL] [--dry-run]`

Creates a GitHub issue for a task. With `--dry-run`, prints the payload without calling `gh`.

### `boardctl github-issue-link TASK-ID ISSUE`

Links an existing GitHub issue number, `#number`, or issue URL to a task card.

### `boardctl github-issue-import ISSUE [--id TASK-ID] [--priority LEVEL] [--dry-run]`

Imports a GitHub issue into a new local task card.

### `boardctl github-pr-preview TASK-ID [--title TEXT] [--draft]`

Shows the PR title/body that would be generated from a task card.

### `boardctl github-pr-create TASK-ID [--title TEXT] [--draft] [--dry-run]`

Creates a GitHub PR for the task branch recorded by `git-start`.

### `boardctl github-pr-link TASK-ID PR`

Links an existing GitHub PR number, `#number`, or PR URL to a task card.

### `boardctl github-status TASK-ID [--fetch]`

Shows GitHub references recorded in the card. With `--fetch`, also retrieves current issue/PR state using `gh`.

## Stable protocol commands

### `boardctl version`

Print the installed tool version and the board protocol metadata.

```bash
boardctl version
boardctl --json version
```

### `boardctl migrate`

Bring an existing board up to the stable v1.0 protocol.

```bash
boardctl migrate --dry-run
boardctl migrate
```

The command is idempotent and creates a backup before applying changes.


## Skill installation

```bash
boardctl skill install [--target .agents/skills/agent-kanban/SKILL.md] [--force]
boardctl skill check [--target .agents/skills/agent-kanban/SKILL.md]
boardctl skill print
boardctl agent-instructions --agent agent-01 --capability backend
```

`skill install` copies the packaged `SKILL.md` into the target repository. `skill check` verifies whether the installed copy matches the packaged version. `agent-instructions` prints a ready-to-paste instruction block for a coding agent.

## v1.2 agent integration commands

### `boardctl init --with-skill`

Initialises `.agent-board/` and installs the packaged Agent Kanban skill into `.agents/skills/agent-kanban/SKILL.md`.

```bash
boardctl init --with-skill
```

Use `--force-skill` to overwrite an existing different skill file.

### `boardctl agent-instructions --profile ...`

Prints ready-to-paste instructions for a specific coding-agent environment while preserving the stable Agent Kanban protocol.

Supported profiles:

- `generic`
- `codex`
- `claude-code`
- `cursor`
- `aider`
- `github-copilot`

```bash
boardctl agent-instructions --agent agent-01 --capability backend --profile codex --with-git
```

### `boardctl demo-init`

Creates a small demo scaffold and an Agent Kanban board with sample tasks. This is intended for validating agent behaviour before using the tool in a real repository.

```bash
boardctl demo-init
boardctl agent-instructions --agent agent-01 --profile codex
```


## Observability and export commands

### `boardctl report [--json] [--output PATH]`

Builds an observability report from current cards and the append-only event log.
Without `--json`, the report is written to `.agent-board/reports/observability.json` unless `--output` is provided.

### `boardctl dashboard [--output PATH]`

Writes a static HTML dashboard. The default output path is `.agent-board/reports/dashboard.html`.

### `boardctl export tasks [--output PATH]`

Exports task cards as CSV. The default output path is `.agent-board/reports/tasks.csv`.

### `boardctl export events [--output PATH]`

Exports the append-only event log as CSV. The default output path is `.agent-board/reports/events.csv`.


## Shared coordination commands

```bash
boardctl coordination init
boardctl coordination status
boardctl coordination cleanup --stale-lock-minutes 30
```

Use these commands when multiple agents run against the same board. The backend is optional and keeps Markdown as the source of truth while SQLite handles stronger locks and mirrored events.


## Local orchestration

```bash
boardctl orchestrate plan --agents 3 --command './run-agent.sh {task} {task_file}'
boardctl orchestrate start --agents 3 --iterations 2 --command './run-agent.sh {task} {task_file}' --verify --submit
boardctl orchestrate status
boardctl orchestrate stop <RUN-ID>
boardctl orchestrate resume <RUN-ID>
```

See [ORCHESTRATION.md](ORCHESTRATION.md).


## Policy gates

```bash
boardctl policy show
boardctl policy check TASK-0001 --action submit
boardctl policy check TASK-0001 --action approve --json
```

Policy gates are configured in `.agent-board/config.yml` and can block submit/approve when required evidence or scope is missing.


## Audit and governance

```bash
boardctl audit governance
boardctl audit governance --json
boardctl audit task TASK-0001
boardctl audit task TASK-0001 --format md
boardctl audit export TASK-0001 --format json
boardctl audit export TASK-0001 --format md
```

Use these commands to produce release evidence, review handoff notes, and board-level governance reports.


## Readiness and adoption

Use `boardctl readiness check --strict` before launching agents on a real repository. Use `boardctl adoption-kit` to generate a small onboarding bundle for maintainers. See `docs/READINESS.md` and `docs/ADOPTION_KIT.md`.

## Runbooks

```bash
boardctl runbook checklist
boardctl runbook checklist --phase preflight
boardctl runbook generate
boardctl runbook generate --format json
boardctl runbook generate --print
```

Runbooks are written to `.agent-board/reports/runbook.md` or `.agent-board/reports/runbook.json` by default.
