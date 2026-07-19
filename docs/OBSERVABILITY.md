# Observability and reporting

Agent Kanban keeps task cards and an append-only event log. Version 1.3 adds
commands that turn that local data into reports that are easy to inspect during
or after agent runs.

## JSON report

```bash
boardctl report
boardctl report --json
boardctl report --output reports/agent-kanban-report.json
```

By default, the report is written to:

```text
.agent-board/reports/observability.json
```

The report includes:

- board summary;
- tasks by state;
- priorities;
- owners;
- verification counts;
- event counts;
- actor counts;
- review queue;
- blocked tasks;
- stale WIP tasks;
- lint errors;
- approximate cycle-time samples from claim to acceptance events.

## HTML dashboard

```bash
boardctl dashboard
boardctl dashboard --output reports/dashboard.html
```

The dashboard is a static HTML file. It does not require a server and can be
opened directly in a browser. By default it is written to:

```text
.agent-board/reports/dashboard.html
```

Use it after a simulation or after a real agent run:

```bash
boardctl doctor
boardctl metrics
boardctl dashboard
```

## CSV exports

```bash
boardctl export tasks
boardctl export events
boardctl export tasks --output reports/tasks.csv
boardctl export events --output reports/events.csv
```

Task exports include id, title, state, priority, owner, reviewer,
verification status, attempts, dependencies, affected areas and timestamps.

Event exports include timestamp, event, task, actor and the raw event payload.

## Recommended runbook

Before launching several agents:

```bash
boardctl doctor
boardctl backup --reason before-agent-run
boardctl dashboard
```

After the run:

```bash
boardctl reconcile
boardctl doctor
boardctl report
boardctl export tasks
boardctl export events
boardctl dashboard
```

Attach the JSON report, CSV exports and dashboard to validation notes or release
records when evaluating an agent workflow.


## Related audit reports

Observability reports describe board health and throughput. Governance reports add compliance-style findings and per-task evidence bundles:

```bash
boardctl audit governance
boardctl audit export TASK-0001 --format md
```

See `docs/AUDIT_GOVERNANCE.md`.
