# Multi-agent simulation

`boardctl` includes a deterministic local simulator for validating a board before
running real coding agents. The simulator uses the same public board operations
as workers and reviewers: `claim-next`, verification, `submit`, review approval,
dependency unblocking and WIP limits.

## Create a demo scenario

```bash
boardctl init
boardctl sim-init --tasks 12
```

This creates synthetic `SIM-*` tasks with capabilities, dependencies,
`affected_areas` and verification commands.

## Run simulated agents

```bash
boardctl simulate --agents 4 --steps 80 --seed 7
```

Useful options:

- `--agents N`: number of simulated workers;
- `--steps N`: maximum number of simulation ticks;
- `--seed N`: deterministic random seed;
- `--failure-rate 0.15`: occasionally release WIP to model failed attempts;
- `--no-auto-review`: leave tasks in `review` instead of approving them.

## Metrics

```bash
boardctl metrics
boardctl metrics --json
boardctl events --limit 50
```

The metrics command reports counts by state, eligible tasks, verification status,
event counts and lint errors. The events command prints the append-only board log.

## What to look for

A healthy simulation should show:

- tasks moving from `todo` to `wip`, `review` and `done`;
- no duplicate ownership;
- dependencies eventually unblocked;
- lint staying clean;
- no unexpected `failed` or permanently blocked tasks.

If the simulator stalls while tasks remain in `todo`, inspect capability and
dependency constraints:

```bash
boardctl list --eligible
boardctl graph
boardctl doctor
```
