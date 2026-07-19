# CLI help and discovery

Agent Kanban has a large command surface. `boardctl` includes discovery-oriented help so agents and humans do not need to memorise every command.

## Top-level help

```bash
boardctl --help
```

The top-level help now includes common workflows and points users towards discovery commands.

## Grouped command catalogue

```bash
boardctl commands
```

This prints commands grouped by workflow:

- Getting started;
- Task authoring;
- Agent work loop;
- Human review;
- Git and GitHub;
- Health and observability;
- Simulation.

This is the best entry point when an agent needs to decide which command to use.

## Topic help

```bash
boardctl help claim-next
boardctl help depends
boardctl help agent-loop
boardctl help git
boardctl help review
boardctl help observability
```

Topic help focuses on operational examples rather than exhaustive argument lists. For argument details, use the normal argparse help:

```bash
boardctl claim-next --help
boardctl agent-loop --help
```

## Recommended agent discovery sequence

When an agent is unsure what to do, it should use this sequence:

```bash
boardctl commands
boardctl help <topic-or-command>
boardctl <command> --help
```

The agent should not infer command syntax from memory when `boardctl` can provide the current syntax directly.

## Examples

### Install and prepare a repository

```bash
boardctl init --with-skill
boardctl skill check
boardctl agent-instructions --agent agent-01 --profile codex --capability backend --with-git
```

### Claim and work on a task

```bash
boardctl claim-next --agent agent-01 --capability backend
boardctl context TASK-0001
boardctl verify TASK-0001 --agent agent-01
boardctl submit TASK-0001 --agent agent-01
```

### Run health checks and reports

```bash
boardctl reconcile
boardctl doctor
boardctl report
boardctl dashboard
```


## Coordination help

```bash
boardctl help coordination
boardctl coordination status --help
```


## Orchestration help

```bash
boardctl help orchestration
boardctl orchestrate --help
boardctl orchestrate plan --help
boardctl orchestrate start --help
```


## Audit help

```bash
boardctl help audit
boardctl audit governance --help
boardctl audit task --help
boardctl audit export --help
```

Audit commands are grouped separately in `boardctl commands`. They produce JSON or Markdown evidence from task cards, event logs, policy gates, verification records, Git metadata, and review comments.


## Readiness and adoption

Use `boardctl readiness check --strict` before launching agents on a real repository. Use `boardctl adoption-kit` to generate a small onboarding bundle for maintainers. See `docs/READINESS.md` and `docs/ADOPTION_KIT.md`.


### Manage dependencies

```bash
boardctl help depends
boardctl depends TASK-0003 --depends-on TASK-0001
boardctl depends TASK-0003 --remove TASK-0001
boardctl depends TASK-0003 --clear
```

`boardctl depends` validates missing dependency tasks and dependency cycles before writing the task card.
