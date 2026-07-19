# Troubleshooting

## Board not initialised

Run:

```bash
boardctl init
```

## No eligible task

Check:

```bash
boardctl list
boardctl status
boardctl graph
```

Common causes:

- dependencies are not done;
- WIP limits have been reached;
- affected areas overlap with active tasks;
- the agent lacks required capabilities;
- the task has reached `max_attempts`.

## Task stuck in WIP

Run:

```bash
boardctl doctor
boardctl reconcile
```

If the lease has expired, the task is returned to `todo` or moved to `failed` if the maximum attempt count was reached.

## Lock file blocks a task

Inspect:

```bash
boardctl doctor
```

Repair stale locks:

```bash
boardctl repair --dry-run
boardctl repair
```

## Git guard fails

`git-guard` rejects changed files outside `affected_areas`.

Options:

1. revert the out-of-scope files;
2. split the task;
3. update the task card deliberately with a note explaining the scope change;
4. create a separate task for the extra files.

## Migration problems

Preview first:

```bash
boardctl migrate --dry-run
```

Apply:

```bash
boardctl migrate
```

Then validate:

```bash
boardctl lint
boardctl doctor
```
