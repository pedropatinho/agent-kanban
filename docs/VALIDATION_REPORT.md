# Validation report template

Use this template when testing Agent Kanban with a new agent or repository.

## Environment

- Repository:
- Agent:
- Agent profile:
- Agent Kanban version:
- Date:

## Setup

```bash
boardctl version
boardctl doctor
boardctl skill check
boardctl status
```

## Tasks tested

| Task | Type | Result | Notes |
|---|---|---|---|
| TASK-0001 |  |  |  |

## Observations

- Did the agent claim exactly one task before editing?
- Did the agent stay inside `affected_areas`?
- Did the agent run verification?
- Did the agent submit rather than mark work done?
- Did the agent block ambiguous work?

## Failures

Record any protocol violation, confusing instruction, missing command, or unsafe behaviour.

## Recommended changes

List changes to `SKILL.md`, task templates, documentation, or `boardctl` behaviour.
