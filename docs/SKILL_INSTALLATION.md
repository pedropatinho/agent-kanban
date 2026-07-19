# Skill Installation

A coding agent needs two things:

1. `boardctl` available in its environment.
2. The packaged `SKILL.md` installed or injected into the agent context.

## Install the CLI

```bash
uv tool install agent-kanban
```

For a local checkout:

```bash
uv tool install /path/to/agent-kanban
```

## Install the skill into a target repository

```bash
cd /path/to/target-repo
boardctl skill install
```

This writes:

```text
.agents/skills/agent-kanban/SKILL.md
```

Check the installed copy:

```bash
boardctl skill check
```

Print the packaged skill without installing it:

```bash
boardctl skill print
```

Overwrite an older local copy:

```bash
boardctl skill install --force
```

## Generate ready-to-paste agent instructions

```bash
boardctl agent-instructions --agent agent-01 --capability backend
```

Paste the output into the coding agent's system or project instructions.
