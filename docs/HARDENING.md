# Hardening and recovery

Version 0.5 focuses on making the board safer to use in real repositories and with several agents.

## Health checks

Run:

```bash
boardctl doctor
```

`doctor` reports:

- lint/schema errors;
- stale lock files;
- WIP tasks whose leases have expired;
- suggested recovery actions.

For machine-readable output:

```bash
boardctl --json doctor
```

## Schema validation

Validate one card:

```bash
boardctl validate-card TASK-0001
```

This checks required fields, list-valued fields, priority values, timestamp formats, owner/lease consistency and done-task verification evidence.

For the whole board, use:

```bash
boardctl lint
```

## Backups

Create a manual board snapshot:

```bash
boardctl backup --reason before-large-refactor
```

Backups are stored under `.agent-board/backups/`. State-changing operations also create per-card backups before moving cards between states.

## Dry-run mode

Use dry-run before risky transitions:

```bash
boardctl claim TASK-0001 --agent agent-01 --dry-run
boardctl claim-next --agent agent-01 --capability backend --dry-run
boardctl submit TASK-0001 --agent agent-01 --dry-run
boardctl release TASK-0001 --agent agent-01 --dry-run
boardctl block TASK-0001 --reason "Need decision" --dry-run
boardctl fail TASK-0001 --reason "Obsolete" --dry-run
boardctl repair --dry-run
```

Dry-run commands check the action and print the intended result without changing task files.

## Repair

Run a conservative repair:

```bash
boardctl repair
```

Repair creates a backup first, then:

- removes stale lock files;
- reconciles expired leases;
- returns waiting parents to `todo` when all children are `done`;
- regenerates `.agent-board/board.md`.

To also rename card files to match their `id` fields:

```bash
boardctl repair --rename-cards
```

Always inspect `boardctl doctor` and `boardctl repair --dry-run` before applying repair on an important repository.

## Recovery playbook

1. Stop all agents.
2. Run `boardctl doctor`.
3. Run `boardctl backup --reason incident`.
4. Run `boardctl repair --dry-run`.
5. If the dry run is reasonable, run `boardctl repair`.
6. Run `boardctl lint`.
7. Restart agents only after the board is healthy.

If the board still has lint errors, fix the reported cards manually and run `boardctl lint` again.
