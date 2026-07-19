# Operational runbooks

Agent Kanban v2.0 adds operational runbooks for teams running coding agents against a real repository.

A runbook is a generated Markdown or JSON document that combines:

- board snapshot;
- readiness report;
- preflight, launch, monitor, review, recovery, and closeout checklists;
- recommended command sequences;
- operator notes.

## Generate a checklist

```bash
boardctl runbook checklist
boardctl runbook checklist --phase preflight
boardctl runbook checklist --phase recovery
```

## Generate a runbook

```bash
boardctl runbook generate
boardctl runbook generate --format json
boardctl runbook generate --agent agent-01 --capability backend --strict
```

By default, generated files are written under `.agent-board/reports/`:

```text
.agent-board/reports/runbook.md
.agent-board/reports/runbook.json
```

Use `--print` when you want to stream the runbook into another tool:

```bash
boardctl runbook generate --print
```

## Recommended operating cycle

```bash
boardctl doctor
boardctl lint
boardctl readiness check --strict
boardctl runbook generate
boardctl backup --reason before-agent-run
```

After the run:

```bash
boardctl reconcile
boardctl audit governance
boardctl report
boardctl dashboard
boardctl runbook generate
```
