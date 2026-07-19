# Agent operating guide

This guide is intended to be embedded in a coding-agent skill.

## Worker loop

1. Run `boardctl claim-next --agent <name> --capability <capability>`.
2. Read the claimed task with `boardctl context <task>`.
3. Check whether the task is small enough to implement safely.
4. If it is too large, split it and stop working on the parent.
5. Implement only the requested scope.
6. Add notes for non-obvious decisions.
7. Run `boardctl verify <task> --agent <name>`.
8. Run `boardctl submit <task> --agent <name>` when implementation is complete.
9. Never move a task directly to `done` as a worker.

## Reviewer loop

1. Inspect tasks in `review`.
2. Re-run or extend verification.
3. Accept only when criteria are met and evidence is present.
4. Reject with a concrete reason when more work is needed.

## Split rules

Split a task when it has multiple independent implementation concerns, requires broad file changes, or the acceptance criteria cannot be completed in one coherent patch.

A good subtask has:

- a single purpose;
- observable acceptance criteria;
- minimal overlap with sibling tasks;
- explicit dependencies;
- its own verification commands when possible.

## Safety rules

- Do not edit `.agent-board/board.md` directly.
- Do not edit task state by moving files manually unless recovering from tool failure.
- Do not claim more tasks than the configured WIP limit.
- Do not submit work with failed verification unless the task explicitly documents why that is acceptable.
- Do not change acceptance criteria silently; add a note explaining the change.


## Recommended Git-backed worker cycle

1. `boardctl claim-next --agent <id> --capability <capability>`
2. `boardctl git-start <task> --agent <id>`
3. Work inside `.worktrees/<task>`.
4. `boardctl git-guard <task>`
5. `boardctl verify <task> --agent <id>`
6. `boardctl git-commit <task> --agent <id>`
7. `boardctl submit <task> --agent <id>`

Do not bypass `git-guard` unless the task card has been updated with the expanded scope and a note explaining why.

## Before starting work on a v1.0 board

Run:

```bash
boardctl version
boardctl doctor
boardctl lint
```

If the board is not migrated to protocol `1.0`, ask the supervising process to run:

```bash
boardctl migrate --dry-run
boardctl migrate
```

Do not manually add schema fields to cards.
