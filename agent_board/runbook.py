from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import json

from .board import Board, STATES
from .readiness import readiness_report, render_readiness_markdown
from .reporting import observability_report

PHASES = ["preflight", "launch", "monitor", "review", "recovery", "closeout"]

CHECKLISTS: dict[str, list[str]] = {
    "preflight": [
        "Run `boardctl doctor` and resolve reported blockers.",
        "Run `boardctl lint` and ensure the board is valid.",
        "Run `boardctl readiness check --strict` before starting agents.",
        "Create a backup with `boardctl backup --reason before-agent-run`.",
        "Confirm that every active task has `affected_areas` and verification commands.",
        "Install or check the skill with `boardctl skill check`.",
    ],
    "launch": [
        "Use `boardctl agent-instructions` to generate the exact agent prompt.",
        "Prefer `boardctl coordination init` when running more than one local agent.",
        "Start with a low concurrency smoke test before increasing worker count.",
        "Use explicit agent identifiers such as `agent-backend-01`.",
        "Keep `--with-git`, `--verify`, and `--submit` enabled for controlled runs.",
    ],
    "monitor": [
        "Run `boardctl orchestrate status` to inspect active or recent runs.",
        "Run `boardctl status` to inspect task distribution by state.",
        "Run `boardctl events --limit 50` to inspect recent board actions.",
        "Run `boardctl dashboard` to write a static dashboard snapshot.",
        "Stop a problematic run with `boardctl orchestrate stop <RUN-ID>`.",
    ],
    "review": [
        "Use `boardctl review-queue` to list tasks waiting for human review.",
        "Start review with `boardctl review-start TASK-ID --reviewer <name>`.",
        "Use `boardctl review-checklist TASK-ID` before approval.",
        "Record actionable feedback with `boardctl review-comment`.",
        "Approve only after policy gates pass and verification evidence is present.",
    ],
    "recovery": [
        "Create an incident backup with `boardctl backup --reason incident`.",
        "Run `boardctl reconcile` to recover expired leases and completed parents.",
        "Run `boardctl repair --dry-run` before applying repairs.",
        "Use `boardctl coordination cleanup` to remove stale shared locks.",
        "Inspect per-task audit bundles with `boardctl audit task TASK-ID --format md`.",
    ],
    "closeout": [
        "Run `boardctl audit governance` after the run.",
        "Run `boardctl report`, `boardctl export tasks`, and `boardctl export events`.",
        "Run `boardctl dashboard` for a final static summary.",
        "Archive important reports from `.agent-board/reports/`.",
        "Capture follow-up work as new task cards instead of editing done cards.",
    ],
}


def runbook_payload(board: Board, agent: str | None = None, capabilities: list[str] | None = None, strict: bool = True) -> dict[str, Any]:
    capabilities = capabilities or []
    board.ensure()
    tasks = board.all_tasks()
    counts = {state: 0 for state in STATES}
    for task in tasks:
        counts[task.state] = counts.get(task.state, 0) + 1
    return {
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "root": str(board.root),
        "agent": agent,
        "capabilities": capabilities,
        "task_counts": counts,
        "readiness": readiness_report(board, agent=agent, capabilities=capabilities, strict=strict),
        "observability_summary": observability_report(board).get("summary", {}),
        "checklists": CHECKLISTS,
        "recommended_commands": {
            "preflight": [
                "boardctl doctor",
                "boardctl lint",
                "boardctl readiness check --strict",
                "boardctl backup --reason before-agent-run",
            ],
            "launch": [
                "boardctl coordination init",
                "boardctl agent-instructions --agent agent-01 --profile codex --with-git",
                "boardctl orchestrate plan --agents 2 --command './run-agent.sh {task} {task_file}' --verify --submit",
            ],
            "monitor": [
                "boardctl orchestrate status",
                "boardctl events --limit 50",
                "boardctl dashboard",
            ],
            "closeout": [
                "boardctl audit governance",
                "boardctl report",
                "boardctl export tasks",
                "boardctl export events",
            ],
        },
    }


def render_checklist(phase: str = "all") -> str:
    phases = PHASES if phase == "all" else [phase]
    unknown = [item for item in phases if item not in CHECKLISTS]
    if unknown:
        raise ValueError(f"Unknown runbook phase: {', '.join(unknown)}")
    lines = ["# Agent Kanban Runbook Checklist", ""]
    for item in phases:
        title = item.replace("-", " ").title()
        lines.append(f"## {title}")
        lines.append("")
        for entry in CHECKLISTS[item]:
            lines.append(f"- [ ] {entry}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_runbook(payload: dict[str, Any]) -> str:
    lines = [
        "# Agent Kanban Operational Runbook",
        "",
        f"Generated: {payload['generated_at']}",
        f"Repository root: `{payload['root']}`",
        "",
        "## Current board snapshot",
        "",
    ]
    for state, count in payload["task_counts"].items():
        lines.append(f"- `{state}`: {count}")
    lines.extend(["", "## Readiness", ""])
    lines.append(render_readiness_markdown(payload["readiness"]).rstrip())
    lines.extend(["", "## Operating checklist", ""])
    lines.append(render_checklist("all").replace("# Agent Kanban Runbook Checklist\n\n", "").rstrip())
    lines.extend(["", "## Recommended command sequence", ""])
    for phase, commands in payload["recommended_commands"].items():
        lines.append(f"### {phase.title()}")
        lines.append("")
        lines.append("```bash")
        lines.extend(commands)
        lines.append("```")
        lines.append("")
    lines.extend([
        "## Notes for operators",
        "",
        "- Treat task cards as operational records; use `boardctl note` for decisions.",
        "- Do not mark work as done directly from an agent; submit to review first.",
        "- Keep reports under `.agent-board/reports/` for release review and retrospectives.",
    ])
    return "\n".join(lines).rstrip() + "\n"


def write_runbook(board: Board, payload: dict[str, Any], output: Path | None = None, fmt: str = "md") -> Path:
    reports = board.board_dir / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    if output is None:
        output = reports / ("runbook.json" if fmt == "json" else "runbook.md")
    if not output.is_absolute():
        output = board.root / output
    output.parent.mkdir(parents=True, exist_ok=True)
    if fmt == "json":
        output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    else:
        output.write_text(render_runbook(payload), encoding="utf-8")
    return output
