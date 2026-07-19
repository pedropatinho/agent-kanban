# Git workflow

The board can be used without Git. When the repository is a Git repository, version 0.4 adds commands for branch/worktree isolation and changed-file guards.

## Start a task workspace

A task must first be claimed:

```bash
boardctl claim TASK-0001 --agent agent-01
boardctl git-start TASK-0001 --agent agent-01
```

By default this creates or reuses:

- branch: `agent/<agent>/<task>`;
- worktree: `.worktrees/<task>`;
- base revision: the current `HEAD` when `git-start` is first called.

The workspace is recorded in the task card:

```yaml
workspace:
  branch: agent/agent-01/TASK-0001
  worktree: .worktrees/TASK-0001
  base_revision: <sha>
```

Use `--no-worktree` to work in the current checkout instead:

```bash
boardctl git-start TASK-0001 --agent agent-01 --no-worktree
```

## Inspect status

```bash
boardctl git-status TASK-0001
boardctl --json git-status TASK-0001
```

The status includes the branch, worktree, base revision, changed files and guard report.

## Guard changed files

Each task should declare `affected_areas`:

```yaml
affected_areas:
  - src/auth/
  - tests/auth/
```

Then run:

```bash
boardctl git-guard TASK-0001
```

The command exits with `0` when all changed files are inside the declared areas and with `1` when the diff escapes the task scope. `.agent-board/` and `.worktrees/` are ignored by default.

If a task legitimately needs to touch another area, update the card and explain the decision with:

```bash
boardctl note TASK-0001 --actor agent-01 --text "Expanded affected_areas to include src/config/."
```

## Commit task changes

```bash
boardctl git-commit TASK-0001 --agent agent-01
```

This runs the guard first. To override the guard explicitly:

```bash
boardctl git-commit TASK-0001 --agent agent-01 --no-guard
```

The resulting commit revision is stored under `workspace.last_commit` and appended to `workspace.commits`.

## Agent loop with Git

```bash
boardctl agent-loop   --agent agent-01   --git-start   --git-guard   --git-commit   --command './examples/workflows/run-one-task.sh {task} {task_file}'   --verify   --submit
```

The external command is executed in the task worktree when `--git-start` is enabled.
