# Local Orchestration

Agent Kanban remains a board protocol first: each coding agent still claims, verifies, submits, and reviews tasks through `boardctl`. The orchestration helpers in v1.6.0 make it easier to run several local workers against the same board while preserving that protocol.

Use orchestration for local validation, smoke tests, classroom demonstrations, and controlled multi-agent runs on one machine or shared filesystem. For long-running distributed production systems, prefer an external process supervisor and keep using `boardctl agent-loop` as the worker entry point.

## Plan a run

```bash
boardctl orchestrate plan \
  --agents 3 \
  --capability backend \
  --iterations 2 \
  --command './run-agent.sh {task} {task_file}' \
  --verify \
  --submit
```

The plan prints the concrete `boardctl agent-loop` commands that will be executed.

## Start a run

```bash
boardctl orchestrate start \
  --agents 3 \
  --concurrency 2 \
  --iterations 2 \
  --run-id backend-smoke-001 \
  --capability backend \
  --command './run-agent.sh {task} {task_file}' \
  --verify \
  --submit
```

Each worker runs one `agent-loop` iteration per round. The run record is stored under:

```text
.agent-board/runs/<RUN-ID>.json
```

The run record captures workers, command, results, stdout/stderr excerpts, exit codes, and status.

## Use Git inside each worker

```bash
boardctl orchestrate start \
  --agents 2 \
  --iterations 1 \
  --with-git \
  --command './run-agent.sh {task} {task_file}' \
  --verify \
  --submit
```

`--with-git` expands each worker loop with:

```text
--git-start --git-guard --git-commit
```

The task card still controls the allowed `affected_areas`.

## Inspect runs

```bash
boardctl orchestrate status
boardctl orchestrate status backend-smoke-001
boardctl orchestrate status backend-smoke-001 --json
```

## Stop a run

```bash
boardctl orchestrate stop backend-smoke-001
```

Stop requests are cooperative. A running orchestration checks for the stop file between iterations, then exits with status `stopped`.

## Resume a run

```bash
boardctl orchestrate resume backend-smoke-001
```

Resume reuses the stored run configuration and clears any pending stop request.

## Dry-run

```bash
boardctl orchestrate start \
  --agents 4 \
  --run-id planned-run \
  --dry-run \
  --command './run-agent.sh {task} {task_file}'
```

This creates a planned run record without launching workers.

## Recommended pre-flight

```bash
boardctl doctor
boardctl lint
boardctl backup --reason before-orchestration
boardctl coordination init
boardctl orchestrate plan --agents 3 --command './run-agent.sh {task} {task_file}'
```

## Recommended post-run

```bash
boardctl reconcile
boardctl doctor
boardctl report
boardctl dashboard
boardctl orchestrate status
```
