# GitHub integration

`agent-kanban` v0.9 adds an optional GitHub layer on top of the local Markdown board. The board remains the source of truth for agent coordination; GitHub is used for visibility, review and collaboration with humans.

The integration uses the GitHub CLI (`gh`) and does not require a server component.

## Principles

1. Do not make GitHub the lock manager. Reservation, leases and dependencies stay in `.agent-board/`.
2. Treat GitHub issues as public-facing mirrors of task cards.
3. Treat pull requests as implementation artefacts linked back to task cards.
4. Never require GitHub for local simulations or offline work.
5. Store GitHub references under the task card `github` metadata field.

Example metadata:

```yaml
github:
  issue:
    number: 123
    url: https://github.com/org/repo/issues/123
    linked_at: 2026-07-18T18:00:00Z
  pull_request:
    number: 456
    url: https://github.com/org/repo/pull/456
    linked_at: 2026-07-18T19:00:00Z
```

## Commands

### Preview an issue

```bash
boardctl github-issue-preview TASK-001
```

This prints the title, labels and body that would be sent to GitHub.

### Create an issue

```bash
boardctl github-issue-create TASK-001
```

Use `--dry-run` to inspect the payload without calling `gh`:

```bash
boardctl github-issue-create TASK-001 --dry-run
```

Generated labels include:

- `agent-kanban`;
- `priority:<priority>`;
- `capability:<capability>` for each required capability.

You can override labels:

```bash
boardctl github-issue-create TASK-001 --label bug --label security
```

### Link an existing issue

```bash
boardctl github-issue-link TASK-001 123
boardctl github-issue-link TASK-001 https://github.com/org/repo/issues/123
```

### Import an issue as a task

```bash
boardctl github-issue-import 123 --id TASK-123 --priority high
```

Use `--dry-run` before creating the local card:

```bash
boardctl github-issue-import 123 --dry-run
```

### Preview a PR

```bash
boardctl github-pr-preview TASK-001
```

The PR body includes the task id, branch, linked issue and verification evidence recorded in the card.

### Create a PR

```bash
boardctl github-pr-create TASK-001 --draft
```

This uses the branch stored by `boardctl git-start`.

### Link an existing PR

```bash
boardctl github-pr-link TASK-001 456
boardctl github-pr-link TASK-001 https://github.com/org/repo/pull/456
```

### Show recorded GitHub state

```bash
boardctl github-status TASK-001
```

To fetch the current remote issue/PR status with `gh`:

```bash
boardctl github-status TASK-001 --fetch
```

## Recommended workflow

```bash
boardctl create-from-template TASK-001 "Fix token rotation" --template bugfix \
  --affected-area src/auth/ \
  --affected-area tests/auth/ \
  --verification 'uv run pytest tests/auth'

boardctl github-issue-create TASK-001 --dry-run
boardctl github-issue-create TASK-001

boardctl claim-next --agent agent-01 --capability backend
boardctl git-start TASK-001 --agent agent-01

# implement in .worktrees/TASK-001

boardctl verify TASK-001 --agent agent-01
boardctl git-guard TASK-001
boardctl git-commit TASK-001 --agent agent-01
boardctl github-pr-create TASK-001 --draft
boardctl submit TASK-001 --agent agent-01
```

## Failure modes

If `gh` is not installed or authenticated, GitHub commands fail with an actionable error. The local board is still usable.

If an issue or PR already exists, prefer `github-issue-link` or `github-pr-link` instead of creating duplicates.

If the PR was created manually, run:

```bash
boardctl github-pr-link TASK-001 <pr-number-or-url>
```

## What this version does not do yet

- It does not sync issue comments into review comments.
- It does not close issues automatically on `done`.
- It does not inspect GitHub checks as verification evidence.
- It does not assign GitHub users from agent names.

Those are candidates for v1.0.
