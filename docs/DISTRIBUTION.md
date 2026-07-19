# Distribution

Agent Kanban is designed to be installed as a `uv` tool.

## Local installation

From a checked-out copy:

```bash
uv tool install .
boardctl --help
```

From a Git repository:

```bash
uv tool install git+https://github.com/<owner>/agent-kanban
```

From PyPI, after publication:

```bash
uv tool install agent-kanban
```

## Development installation

```bash
uv sync
uv run boardctl --help
uv run pytest -q
```

## Build check

```bash
uv build
```

The project includes `pyproject.toml`, `uv.lock`, an MIT licence, contribution guidance, and a GitHub Actions workflow.
