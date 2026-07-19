# Agent Kanban

Markdown Kanban task board protocol for coding agents.

This package provides `boardctl`, a small local coordination tool for one or more coding agents. Tasks are stored as Markdown cards with YAML frontmatter under `.agent-board/`, and state transitions are performed by CLI commands rather than by free-form file editing.

## CLI discovery

Agent Kanban has a broad command surface. Start with:

```bash
boardctl commands
boardctl help claim-next
boardctl help git
boardctl <command> --help
```

See `docs/CLI_HELP.md` for the full help/discovery workflow.

## Install

For development from a checkout:

```bash
uv sync
uv run boardctl --help
```

For agent use as a standalone tool:

```bash
uv tool install .
boardctl --help
```

Install the packaged coding-agent skill into a target repository:

```bash
cd /path/to/target-repo
boardctl skill install
boardctl skill check
boardctl agent-instructions --agent agent-01 --capability backend
```

## Quick start

```bash
boardctl init
boardctl create TASK-0001 "Implement rate limiting" \
  --priority high \
  --affected-area src/auth/ \
  --verification 'uv run pytest tests/auth'

boardctl claim-next --agent agent-01 --capability backend
boardctl context TASK-0001
boardctl verify TASK-0001 --agent agent-01
boardctl submit TASK-0001 --agent agent-01
boardctl accept TASK-0001 --reviewer reviewer-01
boardctl render
```

## v0.5 hardening

Version 0.5 adds reliability and recovery commands for real repositories:

```bash
boardctl doctor
boardctl validate-card TASK-0001
boardctl backup --reason before-risky-change
boardctl repair --dry-run
boardctl repair
```

Dry-run is available for risky transitions:

```bash
boardctl claim TASK-0001 --agent agent-01 --dry-run
boardctl claim-next --agent agent-01 --capability backend --dry-run
boardctl submit TASK-0001 --agent agent-01 --dry-run
boardctl release TASK-0001 --agent agent-01 --dry-run
boardctl block TASK-0001 --reason "Need decision" --dry-run
boardctl fail TASK-0001 --reason "Obsolete" --dry-run
```

Backups are stored under `.agent-board/backups/`. Card moves create per-card backups automatically.

## Git workflow

Git integration is optional:

```bash
boardctl git-start TASK-0001 --agent agent-01
# edit files in .worktrees/TASK-0001
boardctl git-status TASK-0001
boardctl git-guard TASK-0001
boardctl git-commit TASK-0001 --agent agent-01
```

`git-guard` compares the changed files against the task's `affected_areas`. Board metadata changes under `.agent-board/` are ignored by default.

## Autonomous one-task loop

```bash
boardctl agent-loop \
  --agent agent-01 \
  --capability backend \
  --git-start \
  --git-guard \
  --git-commit \
  --command './examples/workflows/run-one-task.sh {task} {task_file}' \
  --verify \
  --submit
```

Placeholders available in `--command`:

- `{task}`: task id;
- `{task_file}`: Markdown card path in the board;
- `{agent}`: agent id;
- `{root}`: command working root;
- `{worktree}`: same as `{root}` when a Git worktree is used.

## Observability and reporting

Agent Kanban 1.3 adds local reporting commands for real and simulated agent runs:

```bash
boardctl report
boardctl report --json
boardctl dashboard
boardctl export tasks
boardctl export events
```

Reports are written under `.agent-board/reports/` by default and include board health, state counts, verification counts, review queues, stale WIP, event counts and approximate cycle-time samples. See `docs/OBSERVABILITY.md`.


## Audit and governance

After agent runs, generate governance and per-task audit evidence:

```bash
boardctl audit governance
boardctl audit task TASK-0001
boardctl audit export TASK-0001 --format md
```

Governance reports are written under `.agent-board/reports/` and task audit bundles under `.agent-board/reports/audits/`. See `docs/AUDIT_GOVERNANCE.md`.

## Documentation

See:

- `SKILL.md` — coding-agent skill instructions;
- `docs/PROTOCOL.md` — board model, states and invariants;
- `docs/COMMANDS.md` — command reference;
- `docs/AGENT_GUIDE.md` — practical guide for agents;
- `docs/GIT_WORKFLOW.md` — Git branches, worktrees and diff guards;
- `docs/HARDENING.md` — health checks, backups, dry-runs and repair;
- `docs/UV_WORKFLOW.md` — installation, locking and test execution with uv;
- `docs/SKILL_INSTALLATION.md` — installing `SKILL.md` into a repository;
- `docs/DISTRIBUTION.md` — packaging, local installation and release workflow;
- `docs/OBSERVABILITY.md` — reports, dashboard and CSV exports;
- `docs/CLI_HELP.md` — CLI discovery, topic help and examples.

## v0.6 — schema and templates

v0.6 adds assisted card creation and formal validation:

```bash
boardctl templates
boardctl templates bugfix
boardctl create-from-template TASK-0100 "Fix authentication bug" --template bugfix
boardctl schema > task-card.schema.json
boardctl quality TASK-0100
```

Additional documentation: `docs/TASK_AUTHORING.md`.
## v0.7 Human Review Mode

This version adds explicit human/peer review commands: `review-queue`, `review-start`, `review-checklist`, `review-comment`, `review-request-changes`, and `review-approve`. See `docs/HUMAN_REVIEW.md`.

## v0.8: multi-agent simulator

The package includes a local simulator for exercising the workflow before using
real coding agents:

```bash
boardctl init
boardctl sim-init --tasks 12
boardctl simulate --agents 4 --steps 80
boardctl metrics
```

See `docs/MULTI_AGENT_SIMULATION.md` for details.

## v0.9: GitHub integration

Version 0.9 adds optional GitHub issue and PR commands powered by the GitHub CLI (`gh`). The local Markdown board remains the source of truth for coordination.

```bash
boardctl github-issue-preview TASK-0001
boardctl github-issue-create TASK-0001 --dry-run
boardctl github-issue-create TASK-0001
boardctl github-issue-link TASK-0001 123
boardctl github-issue-import 123 --id TASK-0123

boardctl github-pr-preview TASK-0001
boardctl github-pr-create TASK-0001 --draft
boardctl github-pr-link TASK-0001 456
boardctl github-status TASK-0001
```

See `docs/GITHUB_INTEGRATION.md` for the full workflow.


## v0.9.1: uv workflow

The project now uses `uv` instead of `pip` for local setup, dependency locking and test execution. Use `uv sync` to create the environment and `uv run ...` for commands. See `docs/UV_WORKFLOW.md`.

## v1.0 stable protocol

Version 1.0 freezes the first stable board protocol and task-card schema.

```bash
uv run boardctl version
uv run boardctl migrate --dry-run
uv run boardctl migrate
uv run boardctl lint
```

Stable versions:

- tool: `1.0.0`
- protocol: `1.0`
- board schema: `1`
- task-card schema: `1`

New adoption and operations guides are available in:

- `docs/ADOPTION_GUIDE.md`
- `docs/MIGRATIONS.md`
- `docs/TROUBLESHOOTING.md`
- `docs/RELEASE_POLICY.md`

## Agent integrations

Agent Kanban 1.2 adds profile-aware instructions and a demo scaffold:

```bash
boardctl init --with-skill
boardctl agent-instructions --agent agent-01 --profile codex --capability backend --with-git
boardctl demo-init
```

See `docs/AGENT_INTEGRATIONS.md` and `docs/VALIDATION_REPORT.md`.


## Shared coordination

For concurrent local agents, enable SQLite-backed coordination:

```bash
boardctl coordination init
boardctl coordination status
```

Markdown task cards remain the source of truth; SQLite provides stronger cross-process locks and an event mirror. See `docs/SHARED_COORDINATION.md`.


## Local orchestration

Run several local `agent-loop` workers against the same board:

```bash
boardctl coordination init
boardctl orchestrate plan --agents 3 --command './run-agent.sh {task} {task_file}'
boardctl orchestrate start \
  --agents 3 \
  --concurrency 2 \
  --iterations 2 \
  --command './run-agent.sh {task} {task_file}' \
  --verify \
  --submit
boardctl orchestrate status
```

See `docs/ORCHESTRATION.md` for run IDs, stop/resume, dry-run mode, and Git-enabled worker loops.

## Policy gates

Agent Kanban can enforce local safety gates before autonomous agents submit work:

```bash
boardctl policy show
boardctl policy check TASK-0001 --action submit
```

Useful gates in `.agent-board/config.yml` include `require_verification_on_submit`, `require_affected_areas_on_submit`, `require_git_guard_on_submit`, and `min_quality_score_on_submit`. See `docs/POLICY_GATES.md`.


## Readiness and adoption

Use `boardctl readiness check --strict` before launching agents on a real repository. Use `boardctl adoption-kit` to generate a small onboarding bundle for maintainers. See `docs/READINESS.md` and `docs/ADOPTION_KIT.md`.

## Operational runbooks

Generate a preflight and operations runbook before launching coding agents:

```bash
boardctl runbook checklist --phase preflight
boardctl runbook generate --agent agent-01 --capability backend --strict
```

The default Markdown output is written to `.agent-board/reports/runbook.md`.


## Managing task dependencies

Use `boardctl depends` to update `depends_on` safely without hand-editing task cards:

```bash
boardctl depends TASK-0003 --depends-on TASK-0001
boardctl depends TASK-0003 --remove TASK-0001
boardctl depends TASK-0003 --clear
```

The command validates referenced tasks and rejects dependency cycles.
