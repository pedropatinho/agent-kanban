from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import json

from .board import Board
from .reporting import task_rows
from .simulator import load_events
from .version import __version__, PROTOCOL_VERSION


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _task_events(events: list[dict[str, Any]], task_id: str) -> list[dict[str, Any]]:
    return [event for event in events if event.get("task") == task_id]


def task_audit(board: Board, task_id: str) -> dict[str, Any]:
    """Build an auditable evidence bundle for a single task."""
    task = board.get(task_id)
    events = _task_events(load_events(board), task_id)
    policy_submit = board.policy_report(task_id, action="submit") if task.state in {"wip", "review", "done"} else None
    policy_approve = board.policy_report(task_id, action="approve") if task.state in {"review", "done"} else None
    workspace = task.meta.get("workspace") if isinstance(task.meta.get("workspace"), dict) else {}
    review_comments = list(task.meta.get("review_comments") or [])
    verification_results = list(task.meta.get("verification_results") or [])

    created = _parse_time(str(task.meta.get("created_at") or ""))
    submitted = _parse_time(str(task.meta.get("submitted_at") or ""))
    decided = _parse_time(str(task.meta.get("review_decision_at") or task.meta.get("verified_at") or ""))
    cycle_hours = None
    if created and decided:
        cycle_hours = round((decided - created).total_seconds() / 3600, 2)

    return {
        "generated_at": _now(),
        "tool_version": __version__,
        "protocol_version": PROTOCOL_VERSION,
        "task": {
            "id": task.id,
            "title": task.title,
            "state": task.state,
            "priority": task.meta.get("priority"),
            "owner": task.meta.get("owner"),
            "path": str(task.path.relative_to(board.root)) if task.path.is_relative_to(board.root) else str(task.path),
            "created_at": task.meta.get("created_at"),
            "updated_at": task.meta.get("updated_at"),
            "submitted_at": task.meta.get("submitted_at"),
            "review_decision_at": task.meta.get("review_decision_at"),
            "cycle_time_hours": cycle_hours,
        },
        "scope": {
            "affected_areas": task.meta.get("affected_areas") or [],
            "depends_on": task.meta.get("depends_on") or [],
            "conflicts_with": task.meta.get("conflicts_with") or [],
            "required_capabilities": task.meta.get("required_capabilities") or [],
        },
        "verification": {
            "status": task.meta.get("verification_status"),
            "verified_by": task.meta.get("verified_by"),
            "verified_at": task.meta.get("verified_at"),
            "commands": task.meta.get("verification") or [],
            "results": verification_results,
        },
        "review": {
            "status": task.meta.get("review_status"),
            "reviewer": task.meta.get("reviewer") or task.meta.get("verified_by"),
            "comments": review_comments,
            "blocking_comments": [c for c in review_comments if c.get("severity") in {"change", "blocker"}],
        },
        "git": {
            "branch": workspace.get("branch"),
            "worktree": workspace.get("worktree"),
            "base_revision": workspace.get("base_revision"),
            "last_commit": workspace.get("last_commit"),
            "last_guard": task.meta.get("last_git_guard"),
        },
        "policy": {
            "submit": policy_submit,
            "approve": policy_approve,
        },
        "events": events,
    }


def governance_report(board: Board) -> dict[str, Any]:
    """Summarise policy, audit, review, and evidence posture for the board."""
    tasks = board.all_tasks()
    events = load_events(board)
    cfg = board.config()
    rows = task_rows(board)
    states = Counter(row["state"] for row in rows)
    verification = Counter(str(row.get("verification_status") or "not_recorded") for row in rows)
    actors = Counter(str(event.get("actor") or "unknown") for event in events)
    event_counts = Counter(str(event.get("event") or "unknown") for event in events)

    missing_scope = []
    missing_verification = []
    failed_verification = []
    blocking_reviews = []
    stale_review = []
    policy_failures: list[dict[str, Any]] = []

    for task in tasks:
        if task.state in {"wip", "review", "done"} and not task.meta.get("affected_areas"):
            missing_scope.append({"id": task.id, "state": task.state, "title": task.title})
        if task.state in {"review", "done"} and task.meta.get("verification_status") != "passed":
            missing_verification.append({"id": task.id, "state": task.state, "title": task.title, "verification_status": task.meta.get("verification_status")})
        if task.meta.get("verification_status") == "failed":
            failed_verification.append({"id": task.id, "state": task.state, "title": task.title})
        comments = list(task.meta.get("review_comments") or [])
        blockers = [c for c in comments if c.get("severity") in {"change", "blocker"}]
        if blockers:
            blocking_reviews.append({"id": task.id, "state": task.state, "title": task.title, "count": len(blockers)})
        if task.state == "review":
            submitted = _parse_time(str(task.meta.get("submitted_at") or ""))
            if submitted:
                age_hours = round((datetime.now(timezone.utc) - submitted).total_seconds() / 3600, 2)
                if age_hours >= 24:
                    stale_review.append({"id": task.id, "title": task.title, "age_hours": age_hours})
        if task.state in {"wip", "review", "done"}:
            report = board.policy_report(task.id, action="all")
            if not report["allowed"]:
                policy_failures.append({"id": task.id, "state": task.state, "blocking": report["blocking"]})

    risk_score = 0
    risk_score += len(board.lint()) * 5
    risk_score += len(policy_failures) * 4
    risk_score += len(failed_verification) * 3
    risk_score += len(missing_verification) * 2
    risk_score += len(blocking_reviews) * 2
    risk_score += len(missing_scope)

    return {
        "generated_at": _now(),
        "tool_version": __version__,
        "protocol_version": PROTOCOL_VERSION,
        "summary": {
            "total_tasks": len(tasks),
            "events": len(events),
            "risk_score": risk_score,
            "lint_errors": len(board.lint()),
            "policy_failures": len(policy_failures),
            "missing_scope": len(missing_scope),
            "missing_verification": len(missing_verification),
            "failed_verification": len(failed_verification),
            "blocking_reviews": len(blocking_reviews),
        },
        "config": {
            "require_verification_on_submit": cfg.require_verification_on_submit,
            "require_affected_areas_on_submit": cfg.require_affected_areas_on_submit,
            "require_git_guard_on_submit": cfg.require_git_guard_on_submit,
            "min_quality_score_on_submit": cfg.min_quality_score_on_submit,
            "require_no_blocking_comments_on_approve": cfg.require_no_blocking_comments_on_approve,
            "coordination_backend": cfg.coordination_backend,
        },
        "states": dict(states),
        "verification": dict(verification),
        "event_counts": dict(event_counts),
        "actors": dict(actors),
        "findings": {
            "missing_scope": missing_scope,
            "missing_verification": missing_verification,
            "failed_verification": failed_verification,
            "blocking_reviews": blocking_reviews,
            "stale_review": stale_review,
            "policy_failures": policy_failures,
            "lint_errors": board.lint(),
        },
    }


def render_task_audit_markdown(bundle: dict[str, Any]) -> str:
    task = bundle["task"]
    lines = [
        f"# Task audit — {task['id']}",
        "",
        f"Generated: `{bundle['generated_at']}`",
        f"Tool version: `{bundle['tool_version']}`",
        "",
        "## Summary",
        "",
        f"- Title: {task['title']}",
        f"- State: `{task['state']}`",
        f"- Priority: `{task.get('priority')}`",
        f"- Owner: `{task.get('owner') or 'none'}`",
        f"- Cycle time: `{task.get('cycle_time_hours')}` hours",
        "",
        "## Scope",
        "",
    ]
    scope = bundle["scope"]
    for key in ["affected_areas", "depends_on", "conflicts_with", "required_capabilities"]:
        values = scope.get(key) or []
        lines.append(f"- {key}: " + (", ".join(f"`{v}`" for v in values) if values else "none"))
    verification = bundle["verification"]
    lines.extend([
        "",
        "## Verification",
        "",
        f"- Status: `{verification.get('status') or 'not recorded'}`",
        f"- Verified by: `{verification.get('verified_by') or 'unknown'}`",
        f"- Verified at: `{verification.get('verified_at') or 'unknown'}`",
    ])
    for result in verification.get("results") or []:
        lines.append(f"- `{result.get('command')}` → exit `{result.get('exit_code')}`")
    review = bundle["review"]
    lines.extend([
        "",
        "## Review",
        "",
        f"- Status: `{review.get('status') or 'not recorded'}`",
        f"- Reviewer: `{review.get('reviewer') or 'unknown'}`",
        f"- Blocking comments: `{len(review.get('blocking_comments') or [])}`",
    ])
    if review.get("comments"):
        lines.extend(["", "### Comments", ""])
        for comment in review["comments"]:
            where = f" `{comment.get('path')}`" if comment.get("path") else ""
            lines.append(f"- **{comment.get('severity')}** by {comment.get('reviewer')} at {comment.get('at')}{where}: {comment.get('text')}")
    policy = bundle.get("policy") or {}
    lines.extend(["", "## Policy", ""])
    for action in ["submit", "approve"]:
        report = policy.get(action)
        if report:
            lines.append(f"- {action}: `{'allowed' if report.get('allowed') else 'blocked'}`")
            for check in report.get("blocking") or []:
                lines.append(f"  - {check.get('name')}: {check.get('message')}")
    lines.extend(["", "## Events", ""])
    for event in bundle.get("events") or []:
        lines.append(f"- `{event.get('at')}` `{event.get('event')}` actor=`{event.get('actor')}`")
    return "\n".join(lines).rstrip() + "\n"


def write_governance_report(board: Board, output: Path | None = None) -> Path:
    output = output or board.board_dir / "reports" / "governance.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(governance_report(board), ensure_ascii=False, indent=2), encoding="utf-8")
    return output


def write_task_audit(board: Board, task_id: str, output: Path | None = None, *, fmt: str = "json") -> Path:
    base = board.board_dir / "reports" / "audits"
    suffix = "md" if fmt == "md" else "json"
    output = output or base / f"{task_id}.{suffix}"
    output.parent.mkdir(parents=True, exist_ok=True)
    bundle = task_audit(board, task_id)
    if fmt == "md":
        output.write_text(render_task_audit_markdown(bundle), encoding="utf-8")
    else:
        output.write_text(json.dumps(bundle, ensure_ascii=False, indent=2), encoding="utf-8")
    return output
