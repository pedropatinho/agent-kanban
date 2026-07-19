# Migrations

Agent Kanban v1.0 introduces an explicit stable protocol version.

## Current stable versions

- Tool version: `1.0.0`
- Protocol version: `1.0`
- Board schema version: `1`
- Task card schema version: `1`

## Commands

Inspect versions:

```bash
uv run boardctl version
uv run boardctl --json version
```

Preview a migration:

```bash
uv run boardctl migrate --dry-run
```

Apply a migration:

```bash
uv run boardctl migrate
```

`boardctl migrate` is safe and idempotent. It creates a board backup before mutating files.

## What v1.0 migration does

The migration updates `.agent-board/config.yml` with:

```yaml
board_schema_version: 1
protocol_version: '1.0'
tool_version: '1.0.0'
```

It also normalises task cards by adding:

```yaml
schema_version: 1
```

to cards that do not already have a supported task schema version.

## Recovery

Before applying changes, `migrate` creates a snapshot under:

```text
.agent-board/backups/
```

If a migration is interrupted, run:

```bash
uv run boardctl doctor
uv run boardctl repair --dry-run
uv run boardctl repair
uv run boardctl lint
```
