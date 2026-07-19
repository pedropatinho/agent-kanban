# Adoption Guide

This guide describes how to introduce Agent Kanban into an existing repository.

## 1. Install the tool

From the extracted project directory:

```bash
uv tool install .
```

Verify:

```bash
boardctl version
```

## 2. Copy the skill into the target repository

```bash
mkdir -p .agents/skills/agent-kanban
cp /path/to/agent-kanban/SKILL.md .agents/skills/agent-kanban/SKILL.md
```

Tell agents to read that file before making code changes.

## 3. Initialise the board

```bash
boardctl init
boardctl version
boardctl lint
```

## 4. Add a small first batch of tasks

Start with low-risk tasks:

- tests;
- documentation;
- isolated bug fixes;
- small refactors.

Example:

```bash
boardctl create-from-template TASK-0001 "Add authentication regression tests" \
  --template test \
  --affected-area tests/auth/ \
  --verification "pytest tests/auth"
```

## 5. Validate task quality

```bash
boardctl quality TASK-0001
boardctl context TASK-0001
```

A task is suitable for autonomous execution only when it has clear context, acceptance criteria, affected areas, and verification.

## 6. Run one agent first

```bash
boardctl claim-next --agent agent-01 --capability backend
boardctl context TASK-0001
```

Do not launch multiple agents until the single-agent workflow is stable.

## 7. Enable Git isolation

For coding tasks, prefer:

```bash
boardctl git-start TASK-0001 --agent agent-01
boardctl git-guard TASK-0001
boardctl git-commit TASK-0001 --agent agent-01
```

## 8. Add human review

Agents should submit tasks to review, not mark them done:

```bash
boardctl submit TASK-0001 --agent agent-01
boardctl review-start TASK-0001 --reviewer pedro
boardctl review-approve TASK-0001 --reviewer pedro
```


## Install the agent skill

After installing `boardctl`, place the packaged skill in the repository that agents will modify:

```bash
boardctl skill install
boardctl skill check
```

Then generate an instruction block for the agent:

```bash
boardctl agent-instructions --agent agent-01 --capability backend
```

Paste the generated text into the agent's project or system instructions.
