# Readiness Checks

`boardctl readiness` answers a practical question: is this board safe enough to hand to coding agents?

It combines several existing signals into one report:

- board schema and protocol version;
- `boardctl lint` results;
- `boardctl doctor` health checks;
- installed skill presence;
- policy gate configuration;
- active task quality scores;
- declared `affected_areas` coverage;
- declared verification commands;
- eligible work for a given agent/capability set.

## Check readiness

```bash
boardctl readiness check
```

Strict mode treats warnings as not ready:

```bash
boardctl readiness check --strict
```

Check work availability for a specific agent profile:

```bash
boardctl readiness check \
  --agent agent-01 \
  --capability backend
```

## Export reports

```bash
boardctl readiness export
boardctl readiness export --format md
```

Default outputs:

```text
.agent-board/reports/readiness.json
.agent-board/reports/readiness.md
```

## Recommended pre-run sequence

```bash
boardctl doctor
boardctl lint
boardctl readiness check --strict
boardctl backup --reason before-agent-run
```

If readiness fails, follow the printed recommendations before launching multiple agents.
