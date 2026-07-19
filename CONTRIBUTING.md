# Contributing

Thank you for improving Agent Kanban.

## Development setup

```bash
uv sync
uv run pytest -q
uv run boardctl --help
```

## Before opening a pull request

Run:

```bash
uv lock
uv run pytest -q
uv run boardctl --root /tmp/agent-kanban-smoke init
uv run boardctl --root /tmp/agent-kanban-smoke doctor
```

## Compatibility expectations

Agent Kanban is a protocol as well as a CLI. Changes that alter task-card fields, state transitions, command semantics, or board invariants must update:

- `SKILL.md`
- `docs/PROTOCOL.md`
- `docs/COMMANDS.md`
- `docs/MIGRATIONS.md`, if migration is required
- `CHANGELOG.md`

Breaking protocol changes must not be introduced in a patch release.
