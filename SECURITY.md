# Security Policy

Agent Kanban coordinates coding agents and can execute local commands through features such as verification commands and `agent-loop`.

## Reporting vulnerabilities

Please report security issues privately to the project maintainers. Do not publish exploit details until a fix is available.

## Operational guidance

- Treat task cards as executable-adjacent inputs because they may contain verification commands.
- Review `agent-loop --command` before use.
- Do not run untrusted boards with privileged credentials.
- Prefer isolated worktrees and least-privilege tokens for GitHub automation.
- Use `boardctl git-guard` before committing agent-generated changes.
