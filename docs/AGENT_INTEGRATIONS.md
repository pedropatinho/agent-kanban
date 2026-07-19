# Agent integrations

Agent Kanban is intentionally agent-agnostic. The protocol lives in `SKILL.md`; `boardctl` enforces the state machine and protects the board from unsafe direct edits.

## Recommended setup

```bash
uv tool install agent-kanban
cd /path/to/repository
boardctl init --with-skill
boardctl doctor
boardctl agent-instructions --agent agent-01 --profile codex --capability backend
```

Copy the output of `boardctl agent-instructions` into the coding agent's instruction field or first prompt.

## Supported profiles

`boardctl agent-instructions --profile <name>` supports:

- `generic` — neutral instructions for any coding agent.
- `codex` — shell-first workflow suitable for Codex-style repository agents.
- `claude-code` — concise board operations and explicit review handoff.
- `cursor` — terminal-based board operations plus scoped editor changes.
- `aider` — task context before file selection and strict affected-area boundaries.
- `github-copilot` — branch/PR-oriented workflow for GitHub-hosted work.

Profiles do not change the protocol. They only adapt the wording around the same required workflow.

## Git-aware prompt

Use `--with-git` when the agent should create a task branch/worktree and commit its changes before submission.

```bash
boardctl agent-instructions \
  --agent agent-01 \
  --profile codex \
  --capability backend \
  --with-git
```

## Demo validation

Before running against a production repository, create a demo board:

```bash
mkdir agent-kanban-demo
cd agent-kanban-demo
boardctl demo-init
boardctl status
boardctl agent-instructions --agent agent-01 --profile generic
```

Then ask an agent to follow the printed instructions. The expected behaviour is:

1. run `boardctl doctor`;
2. claim exactly one eligible task;
3. read `boardctl context <TASK-ID>`;
4. make a scoped change;
5. run verification;
6. submit for review.

## Integration checklist

- The agent can run `boardctl --help`.
- `.agents/skills/agent-kanban/SKILL.md` exists.
- `boardctl skill check` returns success.
- The board has at least one eligible task.
- Each task has clear `affected_areas` and `verification` commands.
- The agent instructions include a unique `--agent` identity.
