# Shared Coordination

Agent Kanban is still Markdown-first: task cards and board directories remain the source of truth. The optional SQLite coordination backend adds stronger cross-process locking and a queryable mirror of the event stream for multi-agent runs on the same machine or shared filesystem.

## When to enable it

Enable SQLite coordination when multiple agents may call `boardctl` concurrently in the same repository:

```bash
boardctl coordination init
boardctl coordination status
```

This updates `.agent-board/config.yml`:

```yaml
coordination_backend: sqlite
coordination_db: .agent-board/coordination.sqlite3
```

## What SQLite does

The SQLite backend provides:

- atomic task locks using SQLite transactions;
- automatic cleanup of expired SQLite locks;
- a mirrored `events` table for observability;
- `boardctl doctor` integration for stale coordination locks;
- `boardctl repair` cleanup support.

It does **not** replace Markdown cards. Agents should continue to use `boardctl` for all state transitions.

## Commands

```bash
boardctl coordination init
boardctl coordination status
boardctl coordination cleanup --stale-lock-minutes 30
```

Use JSON for automation:

```bash
boardctl --json coordination status
```

## Recommended multi-agent startup

```bash
boardctl init --with-skill
boardctl coordination init
boardctl doctor
boardctl backup --reason before-multi-agent-run
```

Then start workers:

```bash
boardctl agent-instructions --agent agent-01 --profile codex --with-git
boardctl agent-instructions --agent agent-02 --profile codex --with-git
```

## Recovery

If an agent or process dies while holding a SQLite lock:

```bash
boardctl doctor
boardctl coordination cleanup --stale-lock-minutes 30
boardctl repair
boardctl lint
```

`repair` also removes stale SQLite locks when coordination is enabled.

## Limitations

SQLite coordination is intended for agents sharing one repository checkout or filesystem. It is not a distributed lock service for independent machines with unreliable shared storage. For that, use a server-backed coordination layer in a future Agent Kanban release.
