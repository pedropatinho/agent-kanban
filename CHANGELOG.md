# Changelog

## 2.0.1 — Dependency CLI fix

- Added `boardctl depends` to manage `depends_on` without editing Markdown directly.
- Added dependency add/remove/set/clear operations with `--dry-run` support.
- Added cycle and missing-task validation for dependency changes.
- Added dependency reporting that shows both dependencies and dependents.
- Updated CLI discovery/help and command documentation.

## 1.9.0 — Release readiness and adoption kit

- Added `boardctl readiness check`.
- Added `boardctl readiness export`.
- Added `boardctl adoption-kit`.
- Added readiness scoring across schema, lint, doctor, skill installation, task quality, scope, and verification.
- Added `docs/READINESS.md` and `docs/ADOPTION_KIT.md`.
- Updated CLI command discovery and packaged documentation.

## 1.8.0 — Audit and governance reports

- Adds `agent_board.audit` for governance and per-task audit evidence.
- Adds `boardctl audit governance`.
- Adds `boardctl audit task TASK-ID`.
- Adds `boardctl audit export TASK-ID --format json|md`.
- Adds governance findings for missing scope, missing verification, failed verification, blocking review comments, policy failures, stale review items, and lint errors.
- Adds `docs/AUDIT_GOVERNANCE.md`.
- Updates README, SKILL, command docs, and CLI help docs.

## 1.7.0 - Policy gates and safety controls

- Added `boardctl policy show`.
- Added `boardctl policy check TASK-ID --action submit|approve|all`.
- Added configurable submit gates for verification, affected areas, git guard, and task quality score.
- Added approval gate integration for blocking review comments.
- Added `docs/POLICY_GATES.md`.
- Updated packaged metadata and distribution artifacts.

## 1.6.0 - Orchestration helpers

- Added `boardctl orchestrate plan`.
- Added `boardctl orchestrate start`.
- Added `boardctl orchestrate status`.
- Added `boardctl orchestrate stop`.
- Added `boardctl orchestrate resume`.
- Added named run records under `.agent-board/runs/`.
- Added cooperative stop files for local orchestration runs.
- Added `docs/ORCHESTRATION.md`.
- Updated CLI help and workflow documentation.

## 1.5.0 — Shared coordination

- Added optional SQLite-backed coordination for stronger multi-agent locking.
- Added `boardctl coordination init/status/cleanup`.
- Mirrored board events into SQLite while preserving `events.ndjson` as the authoritative log.
- Integrated stale SQLite locks into `doctor` and `repair`.
- Added `docs/SHARED_COORDINATION.md`.

## 1.4.0 — CLI help and discoverability

- Adds `boardctl commands` to show commands grouped by workflow.
- Adds `boardctl help [topic]` for example-driven command guidance.
- Improves top-level `boardctl --help` with common workflows and discovery hints.
- Adds examples to key command help pages such as `claim-next`, `agent-loop`, `agent-instructions`, `create-from-template`, and `init`.
- Adds `docs/CLI_HELP.md`.

## 1.3.0 — Observability and reporting

- Adds `boardctl report` for JSON observability reports.
- Adds `boardctl dashboard` for a static HTML dashboard.
- Adds `boardctl export tasks` and `boardctl export events` CSV exports.
- Adds `agent_board.reporting` with reusable reporting helpers.
- Adds `docs/OBSERVABILITY.md`.
- Updates command documentation and README.

## 1.2.0 — Agent integrations and real-world validation

- Adds `boardctl init --with-skill`.
- Adds profile-aware `boardctl agent-instructions --profile ...`.
- Adds supported profiles for generic, Codex, Claude Code, Cursor, aider, and GitHub Copilot workflows.
- Adds `boardctl agent-instructions --with-git` for Git branch/worktree instructions.
- Adds `boardctl demo-init` to create a small safe demo board and scaffold.
- Adds `docs/AGENT_INTEGRATIONS.md` and `docs/VALIDATION_REPORT.md`.
- Updates README and command documentation.

## 1.1.0 — Packaging and distribution

- Adds MIT `LICENSE`, `CONTRIBUTING.md`, and `SECURITY.md`.
- Adds GitHub Actions CI for Python 3.10, 3.11, and 3.12.
- Adds package metadata for distribution.
- Adds packaged skill resource and `boardctl skill install`, `boardctl skill check`, and `boardctl skill print`.
- Adds `boardctl agent-instructions` for ready-to-paste coding-agent instructions.
- Adds `docs/SKILL_INSTALLATION.md` and `docs/DISTRIBUTION.md`.

## 1.0.1 — English documentation and templates

- Converts the project documentation, `SKILL.md`, templates, generated card headings, and example cards to English.
- Keeps the CLI and protocol terminology aligned around English task-card headings.
- Updates `uv.lock` for version `1.0.1`.

## 1.0.0 — Stable protocol

- Freezes the first stable Agent Kanban protocol as `1.0`.
- Adds explicit tool, board, protocol, and task schema versions.
- Adds `boardctl version`.
- Adds `boardctl migrate` and `boardctl migrate --dry-run`.
- Adds board-level migration backups.
- Adds task `schema_version` metadata.
- Adds documentation:
  - `docs/ADOPTION_GUIDE.md`
  - `docs/MIGRATIONS.md`
  - `docs/TROUBLESHOOTING.md`
  - `docs/RELEASE_POLICY.md`

## 0.9.1 — uv workflow

- Switched development workflow to `uv`.
- Added `uv.lock`.
- Added `docs/UV_WORKFLOW.md`.

## 0.9.0 — GitHub integration

- Added optional GitHub integration via `gh`.
- Added issue/PR preview, creation, linking, import, and status commands.

## 0.8.0 — Multi-agent simulator

- Added simulator, event inspection, and metrics commands.

## 0.7.0 — Human review mode

- Added structured human review commands.

## 0.6.0 — Schema and templates

- Added task templates, quality scoring, and JSON Schema export.

## 0.5.0 — Hardening

- Added doctor, repair, backup, dry-run, and stronger validation.

## 2.0.0

### Added

- `boardctl runbook checklist` for operator checklists by phase.
- `boardctl runbook generate` for Markdown/JSON operational runbooks.
- `docs/RUNBOOKS.md`.
- Runbook content covering preflight, launch, monitor, review, recovery, and closeout phases.

### Changed

- Version bumped to 2.0.0 to mark the orchestration protocol as a complete operational workflow.
