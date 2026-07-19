# Audit and governance

Agent Kanban keeps task cards as the source of truth and records transitions in `.agent-board/events.ndjson`. The audit commands turn that information into reviewable evidence for humans, release managers, and governance checks.

## Commands

```bash
boardctl audit governance
boardctl audit governance --json
boardctl audit task TASK-0001
boardctl audit task TASK-0001 --format md
boardctl audit export TASK-0001 --format json
boardctl audit export TASK-0001 --format md
```

## Governance report

`boardctl audit governance` writes:

```text
.agent-board/reports/governance.json
```

The report includes:

- task counts by state;
- verification coverage;
- actor and event counts;
- configured policy gates;
- lint error counts;
- tasks missing declared scope;
- tasks in review or done without passing verification;
- tasks with failed verification;
- tasks with blocking review comments;
- tasks that currently fail policy checks;
- stale review items older than 24 hours.

Use this after an agent run:

```bash
boardctl reconcile
boardctl doctor
boardctl policy show
boardctl audit governance
boardctl dashboard
```

## Per-task audit bundles

`boardctl audit task TASK-ID` prints a JSON evidence bundle for one task. It includes:

- task metadata;
- declared scope;
- dependencies and conflicts;
- verification commands and results;
- review comments and decision metadata;
- Git workspace metadata;
- submit and approve policy results;
- event history for that task.

To write an artefact:

```bash
boardctl audit export TASK-0001 --format md
```

Default outputs are written to:

```text
.agent-board/reports/audits/TASK-0001.json
.agent-board/reports/audits/TASK-0001.md
```

## Recommended release checklist

Before merging or releasing agent-produced work:

```bash
boardctl lint
boardctl doctor
boardctl audit governance
boardctl report
boardctl export tasks
boardctl export events
```

For high-risk work, export per-task audit bundles for each task in `done` or `review`:

```bash
boardctl audit export TASK-0001 --format md
```

## Interpretation

The governance report does not replace human judgement. A non-zero risk score means the board has findings worth checking; it does not necessarily mean the work is wrong. Typical causes include intentionally documentation-only tasks without tests, research tasks without Git changes, or review comments that have not yet been resolved.

When in doubt, inspect the task audit bundle and the original task card.
