from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any
import json
import os

import yaml

from .board import Board, normalise_list
from .task import Task
from .version import __version__, PROTOCOL_VERSION, BOARD_SCHEMA_VERSION


@dataclass(frozen=True)
class ReadinessRule:
    name: str
    passed: bool
    severity: str
    message: str
    details: Any = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "passed": self.passed,
            "severity": self.severity,
            "message": self.message,
            "details": self.details,
        }


def _state_counts(tasks: list[Task]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for task in tasks:
        counts[task.state] = counts.get(task.state, 0) + 1
    return dict(sorted(counts.items()))


def _eligible_count(board: Board, agent: str | None, capabilities: list[str]) -> int:
    try:
        return len(board.eligible_tasks(agent=agent, capabilities=capabilities))
    except TypeError:
        try:
            return len(board.eligible_tasks(agent, capabilities))
        except Exception:
            return 0
    except Exception:
        return 0


def readiness_report(
    board: Board,
    *,
    agent: str | None = None,
    capabilities: list[str] | None = None,
    strict: bool = False,
) -> dict[str, Any]:
    """Return a release/readiness report for running coding agents on a board."""
    capabilities = capabilities or []
    board.ensure()
    tasks = board.all_tasks()
    cfg = board.config()
    lint_errors = board.lint()
    doctor = board.doctor()
    counts = _state_counts(tasks)
    eligible = _eligible_count(board, agent, capabilities)
    rules: list[ReadinessRule] = []

    def add(name: str, passed: bool, severity: str, message: str, details: Any = None) -> None:
        rules.append(ReadinessRule(name, bool(passed), severity, message, details))

    add("board_initialised", board.board_dir.exists(), "blocker", ".agent-board exists.")
    add("schema_version", cfg.board_schema_version == BOARD_SCHEMA_VERSION, "blocker", "Board schema is current.", cfg.board_schema_version)
    add("protocol_version", str(cfg.protocol_version) == PROTOCOL_VERSION, "blocker", "Board protocol is current.", cfg.protocol_version)
    add("lint_clean", not lint_errors, "blocker", "Board lint has no errors.", lint_errors)
    add("doctor_clean", bool(doctor.get("ok")), "blocker", "Board doctor reports no stale locks or expired WIP.", doctor)
    add("has_tasks", bool(tasks), "warning", "Board contains at least one task.", len(tasks))
    add("has_claimable_work", eligible > 0 or counts.get("review", 0) > 0 or counts.get("wip", 0) > 0, "warning", "There is eligible work, active WIP, or review work.", {"eligible": eligible, "states": counts})

    skill_path = board.root / ".agents" / "skills" / "agent-kanban" / "SKILL.md"
    add("skill_installed", skill_path.exists(), "warning", "Packaged skill is installed in the target repository.", str(skill_path.relative_to(board.root)) if skill_path.exists() else str(skill_path))

    config_warnings: list[str] = []
    if not cfg.require_verification_on_submit:
        config_warnings.append("require_verification_on_submit is false")
    if not cfg.require_affected_areas_on_submit:
        config_warnings.append("require_affected_areas_on_submit is false")
    if strict and not cfg.require_git_guard_on_submit:
        config_warnings.append("require_git_guard_on_submit is false")
    add("policy_configured", not config_warnings, "warning", "Recommended safety gates are enabled.", config_warnings)

    low_quality: list[dict[str, Any]] = []
    missing_scope: list[str] = []
    missing_verification: list[str] = []
    for task in tasks:
        if task.state in {"todo", "wip", "review"}:
            q = board.card_quality(task)
            if int(q.get("score", 0)) < (70 if strict else 50):
                low_quality.append(q)
            if not normalise_list(task.meta.get("affected_areas")):
                missing_scope.append(task.id)
            if not normalise_list(task.meta.get("verification")):
                missing_verification.append(task.id)
    add("task_quality", not low_quality, "warning", "Active tasks have acceptable quality scores.", low_quality[:10])
    add("task_scope", not missing_scope, "warning", "Active tasks declare affected_areas.", missing_scope[:20])
    add("task_verification", not missing_verification, "warning", "Active tasks declare verification commands.", missing_verification[:20])

    blockers = [rule.as_dict() for rule in rules if not rule.passed and rule.severity == "blocker"]
    warnings = [rule.as_dict() for rule in rules if not rule.passed and rule.severity == "warning"]
    score = max(0, 100 - 30 * len(blockers) - 8 * len(warnings))
    return {
        "tool_version": __version__,
        "protocol_version": PROTOCOL_VERSION,
        "board_schema_version": BOARD_SCHEMA_VERSION,
        "ready": not blockers and (not strict or not warnings),
        "score": score,
        "strict": strict,
        "agent": agent,
        "capabilities": capabilities,
        "summary": {
            "tasks": len(tasks),
            "states": counts,
            "eligible": eligible,
            "blockers": len(blockers),
            "warnings": len(warnings),
        },
        "rules": [rule.as_dict() for rule in rules],
        "blockers": blockers,
        "warnings": warnings,
        "recommendations": readiness_recommendations(blockers, warnings),
    }


def readiness_recommendations(blockers: list[dict[str, Any]], warnings: list[dict[str, Any]]) -> list[str]:
    recs: list[str] = []
    names = {item["name"] for item in blockers + warnings}
    if "schema_version" in names or "protocol_version" in names:
        recs.append("Run `boardctl migrate` and commit the resulting board changes.")
    if "lint_clean" in names:
        recs.append("Run `boardctl lint` and fix the reported task-card issues.")
    if "doctor_clean" in names:
        recs.append("Run `boardctl doctor`, then `boardctl repair --dry-run` before applying repairs.")
    if "skill_installed" in names:
        recs.append("Run `boardctl skill install` or initialise new boards with `boardctl init --with-skill`.")
    if "policy_configured" in names:
        recs.append("Consider enabling verification, affected_areas, and git-guard policy gates in .agent-board/config.yml.")
    if "task_quality" in names:
        recs.append("Run `boardctl quality TASK-ID` for low-quality cards and clarify context, scope, and acceptance criteria.")
    if "task_scope" in names:
        recs.append("Add affected_areas to active tasks so agents and git-guard can enforce scope.")
    if "task_verification" in names:
        recs.append("Add verification commands to active tasks so completion can be evidenced.")
    if not recs:
        recs.append("Board is ready for a controlled agent run. Create a backup before launching multiple agents.")
    return recs


def render_readiness_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# Agent Kanban Readiness Report",
        "",
        f"Ready: {'yes' if report['ready'] else 'no'}",
        f"Score: {report['score']}/100",
        f"Strict mode: {'yes' if report.get('strict') else 'no'}",
        "",
        "## Summary",
        "",
        f"- Tasks: {report['summary']['tasks']}",
        f"- Eligible work: {report['summary']['eligible']}",
        f"- Blockers: {report['summary']['blockers']}",
        f"- Warnings: {report['summary']['warnings']}",
        "",
        "## State counts",
        "",
    ]
    for state, count in report["summary"].get("states", {}).items():
        lines.append(f"- {state}: {count}")
    lines.extend(["", "## Checks", ""])
    for rule in report["rules"]:
        mark = "PASS" if rule["passed"] else rule["severity"].upper()
        lines.append(f"- **{mark}** `{rule['name']}` — {rule['message']}")
    lines.extend(["", "## Recommendations", ""])
    for rec in report.get("recommendations", []):
        lines.append(f"- {rec}")
    return "\n".join(lines).rstrip() + "\n"


def write_readiness_report(board: Board, report: dict[str, Any], output: Path | None = None, *, fmt: str = "json") -> Path:
    reports_dir = board.board_dir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    path = output or reports_dir / ("readiness.md" if fmt == "md" else "readiness.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    if fmt == "md":
        path.write_text(render_readiness_markdown(report), encoding="utf-8")
    else:
        path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def write_adoption_kit(board: Board, output: Path | None = None) -> Path:
    """Write a small self-contained adoption kit for a target repository."""
    board.ensure()
    target = output or (board.board_dir / "reports" / "adoption-kit")
    target.mkdir(parents=True, exist_ok=True)
    (target / "README.md").write_text(
        "# Agent Kanban Adoption Kit\n\n"
        "This folder contains a minimal handoff bundle for introducing Agent Kanban to a repository.\n\n"
        "## Setup\n\n"
        "```bash\n"
        "boardctl init --with-skill\n"
        "boardctl doctor\n"
        "boardctl readiness check --strict\n"
        "boardctl backup --reason before-agent-run\n"
        "```\n\n"
        "## First agent prompt\n\n"
        "```bash\n"
        "boardctl agent-instructions --agent agent-01 --profile generic --with-git\n"
        "```\n\n"
        "## First task template\n\n"
        "```bash\n"
        "boardctl create-from-template TASK-0001 \"Add focused regression tests\" \\\n"
        "  --template test \\\n"
        "  --affected-area tests/ \\\n"
        "  --verification \"pytest\"\n"
        "```\n",
        encoding="utf-8",
    )
    (target / "recommended-config.yml").write_text(
        yaml.safe_dump(
            {
                "require_verification_on_submit": True,
                "require_affected_areas_on_submit": True,
                "require_git_guard_on_submit": True,
                "min_quality_score_on_submit": 70,
                "require_no_blocking_comments_on_approve": True,
                "coordination_backend": "sqlite",
                "coordination_db": ".agent-board/coordination.sqlite3",
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    (target / "first-run-checklist.md").write_text(
        "# First Run Checklist\n\n"
        "- [ ] Install `boardctl` with `uv tool install`.\n"
        "- [ ] Run `boardctl init --with-skill`.\n"
        "- [ ] Create 3-5 small tasks with affected_areas and verification.\n"
        "- [ ] Run `boardctl readiness check --strict`.\n"
        "- [ ] Run `boardctl backup --reason before-first-agent-run`.\n"
        "- [ ] Launch one agent before launching multiple agents.\n"
        "- [ ] After the run, execute `boardctl audit governance` and `boardctl dashboard`.\n",
        encoding="utf-8",
    )
    return target
