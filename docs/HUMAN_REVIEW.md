# Human Review Mode

Human Review Mode turns the `review/` column into an explicit decision stage rather than a passive waiting area.
It is intended for human supervisors, senior agents, or independent reviewer agents.

## Goals

- Keep implementation and acceptance separate.
- Make reviewer decisions auditable.
- Preserve change requests as structured metadata and Markdown notes.
- Prevent accidental approval when blocking review comments exist.
- Give reviewers a repeatable checklist.

## Review lifecycle

```text
wip --submit--> review --review-start--> review --review-approve--> done
                         \
                          --review-request-changes--> wip
```

A worker submits a task with:

```bash
boardctl submit TASK-001 --agent agent-01
```

A reviewer then lists the queue:

```bash
boardctl review-queue
boardctl review-queue --reviewer pedro
```

The reviewer starts the review:

```bash
boardctl review-start TASK-001 --reviewer pedro
```

This records:

- `reviewer`;
- `review_status: in_review`;
- `review_started_at`;
- an event in `events.ndjson`.

## Checklist

Generate a task-specific review checklist:

```bash
boardctl review-checklist TASK-001
```

The checklist covers:

- scope against the task card;
- acceptance criteria;
- verification evidence;
- Git diff boundaries;
- documentation and tests;
- existing review comments;
- branch and commit metadata, when present.

The checklist is intentionally not stored as mutable state. It is generated from the card each time.

## Comments

Add structured comments:

```bash
boardctl review-comment TASK-001 \
  --reviewer pedro \
  --severity suggestion \
  --path src/auth/tokens.py \
  --text "Consider extracting this condition into a named predicate."
```

Supported severities:

- `info`;
- `suggestion`;
- `change`;
- `blocker`.

Comments are stored in `review_comments` and appended to the Markdown body for auditability.

## Requesting changes

Use a structured change request instead of plain `reject`:

```bash
boardctl review-request-changes TASK-001 \
  --reviewer pedro \
  --reason "Add regression coverage for expired refresh tokens."
```

This adds a `change` review comment, sets rejection metadata, and moves the card back to `wip/`.

## Approval

Approve with:

```bash
boardctl review-approve TASK-001 --reviewer pedro
```

This records `review_status: approved`, sets the reviewer metadata, and moves the card to `done/`.

By default, approval is blocked if there are unresolved `change` or `blocker` comments:

```bash
boardctl review-approve TASK-001 --reviewer pedro
# fails if blocking comments exist
```

A reviewer can override this explicitly:

```bash
boardctl review-approve TASK-001 --reviewer pedro --allow-blocking-comments
```

Use the override only when the blocking comments are known to be obsolete or intentionally accepted.

## Recommended human review routine

```bash
boardctl doctor
boardctl review-queue
boardctl review-start TASK-001 --reviewer pedro
boardctl review-checklist TASK-001
boardctl git-status TASK-001
boardctl show TASK-001
boardctl review-comment TASK-001 --reviewer pedro --severity info --text "Reviewed scope and tests."
boardctl review-approve TASK-001 --reviewer pedro
```

## Recommended reviewer-agent routine

A reviewer agent should:

1. claim no implementation task while reviewing;
2. read the task context;
3. inspect verification evidence;
4. inspect Git diff if available;
5. add precise comments with paths where possible;
6. use `review-request-changes` for actionable defects;
7. use `review-approve` only when acceptance criteria are satisfied.

Reviewer agents must not edit implementation files as part of review. If the change is small, they should still request changes unless they are explicitly acting as an integrator.
