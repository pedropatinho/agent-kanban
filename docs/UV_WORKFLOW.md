# uv workflow

Agent Kanban uses `uv` for environment management, dependency resolution and test execution.

## Install

From the repository root:

```bash
uv sync
```

This creates `.venv/` and installs the package in editable mode with the default dependencies.

## Run commands

Use `uv run` so commands execute inside the managed environment:

```bash
uv run boardctl --help
uv run boardctl init
uv run boardctl status
```

After `uv sync`, you may also activate the environment manually:

```bash
source .venv/bin/activate
boardctl --help
```

## Development dependencies

Development tools live in the `dev` dependency group in `pyproject.toml`.

```bash
uv sync --dev
uv run pytest
```

## Lock file

`uv.lock` is committed so agents and humans resolve the same dependency set.

When changing dependencies:

```bash
uv add PyYAML
uv add --dev pytest
uv lock
uv sync
uv run pytest
```

## Recommended verification command in task cards

For Python repositories managed by `uv`, prefer verification commands such as:

```yaml
verification:
  - uv run pytest
  - uv run ruff check
```

For repositories that do not use `uv`, the task card may still specify project-specific commands. The board protocol does not require every target repository to use Python or `uv`; this project itself does.
