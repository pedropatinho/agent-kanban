# Release Policy

Agent Kanban follows semantic versioning from v1.0 onwards.

## Patch releases

Patch releases may:

- fix bugs;
- improve documentation;
- add non-breaking validation;
- improve diagnostics.

Patch releases must not change stable protocol semantics.

## Minor releases

Minor releases may add optional fields, commands, or integrations.

A minor release must remain backwards compatible with v1.0 boards or provide an automatic migration.

## Major releases

Major releases may change protocol semantics, task schemas, or command behaviour.

Major releases require:

- migration documentation;
- `boardctl migrate` support;
- changelog entries;
- explicit compatibility notes.


## Release checklist

```bash
uv lock
uv run pytest -q
uv build
```

For tool installation checks:

```bash
uv tool install . --force
boardctl version
boardctl skill check || true
```
