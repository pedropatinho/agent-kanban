from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone
from html import escape
from pathlib import Path
from typing import Any
import csv
import json

from .board import Board, STATES
from .simulator import board_metrics, load_events
from .task import Task
from .version import __version__, PROTOCOL_VERSION


def _parse_at(value: object) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def _age_hours(task: Task) -> float | None:
    created = _parse_at(task.meta.get("created_at"))
    if not created:
        return None
    now = datetime.now(timezone.utc)
    return round((now - created).total_seconds() / 3600, 2)


def task_rows(board: Board) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for task in sorted(board.all_tasks(), key=lambda t: (STATES.index(t.state), t.priority_rank, t.id)):
        rows.append({
            "id": task.id,
            "title": task.title,
            "state": task.state,
            "priority": task.meta.get("priority", "medium"),
            "owner": task.meta.get("owner") or "",
            "reviewer": task.meta.get("reviewer") or "",
            "verification_status": task.meta.get("verification_status") or "",
            "attempt": task.meta.get("attempt", 0),
            "depends_on": ",".join(task.depends_on),
            "affected_areas": ",".join(str(x) for x in (task.meta.get("affected_areas") or [])),
            "created_at": task.meta.get("created_at") or "",
            "updated_at": task.meta.get("updated_at") or "",
            "age_hours": _age_hours(task),
            "path": str(task.path.relative_to(board.root)) if task.path.is_relative_to(board.root) else str(task.path),
        })
    return rows


def task_csv(board: Board) -> str:
    rows = task_rows(board)
    fields = [
        "id", "title", "state", "priority", "owner", "reviewer", "verification_status",
        "attempt", "depends_on", "affected_areas", "created_at", "updated_at", "age_hours", "path",
    ]
    from io import StringIO
    buf = StringIO()
    writer = csv.DictWriter(buf, fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue()


def event_rows(board: Board) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for item in load_events(board):
        rows.append({
            "at": item.get("at", ""),
            "event": item.get("event", item.get("action", "")),
            "task": item.get("task", ""),
            "actor": item.get("actor", item.get("agent", "")),
            "detail": item.get("detail", ""),
            "raw": json.dumps(item, ensure_ascii=False, sort_keys=True),
        })
    return rows


def event_csv(board: Board) -> str:
    fields = ["at", "event", "task", "actor", "detail", "raw"]
    from io import StringIO
    buf = StringIO()
    writer = csv.DictWriter(buf, fieldnames=fields)
    writer.writeheader()
    writer.writerows(event_rows(board))
    return buf.getvalue()


def observability_report(board: Board) -> dict[str, Any]:
    tasks = board.all_tasks()
    metrics = board_metrics(board)
    events = load_events(board)
    cycle_started: dict[str, datetime] = {}
    cycle_times: list[float] = []
    blocked_tasks: list[dict[str, Any]] = []
    stale_wip: list[dict[str, Any]] = []
    review_queue: list[dict[str, Any]] = []

    for event in events:
        name = str(event.get("event", ""))
        task_id = str(event.get("task", ""))
        at = _parse_at(event.get("at"))
        if not task_id or not at:
            continue
        if name == "claimed":
            cycle_started[task_id] = at
        elif name in {"accepted", "review_approved"} and task_id in cycle_started:
            hours = (at - cycle_started[task_id]).total_seconds() / 3600
            if hours >= 0:
                cycle_times.append(round(hours, 2))

    now = datetime.now(timezone.utc)
    for task in tasks:
        age = _age_hours(task)
        if task.state == "blocked":
            blocked_tasks.append({"id": task.id, "title": task.title, "owner": task.meta.get("owner"), "age_hours": age})
        if task.state == "wip":
            updated = _parse_at(task.meta.get("updated_at")) or _parse_at(task.meta.get("created_at"))
            hours_since_update = round((now - updated).total_seconds() / 3600, 2) if updated else None
            if hours_since_update is None or hours_since_update >= 4:
                stale_wip.append({"id": task.id, "title": task.title, "owner": task.meta.get("owner"), "hours_since_update": hours_since_update})
        if task.state == "review":
            review_queue.append({"id": task.id, "title": task.title, "reviewer": task.meta.get("reviewer"), "verification_status": task.meta.get("verification_status")})

    throughput_by_actor: Counter[str] = Counter()
    for event in events:
        if event.get("event") in {"accepted", "review_approved"} and event.get("actor"):
            throughput_by_actor[str(event["actor"])] += 1

    return {
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "tool_version": __version__,
        "protocol_version": PROTOCOL_VERSION,
        "summary": {
            "total_tasks": len(tasks),
            "eligible_tasks": metrics["eligible"],
            "done_tasks": metrics["by_state"].get("done", 0),
            "blocked_tasks": metrics["by_state"].get("blocked", 0),
            "review_tasks": metrics["by_state"].get("review", 0),
            "lint_errors": len(metrics["lint_errors"]),
            "event_count": len(events),
        },
        "states": metrics["by_state"],
        "priorities": metrics["priorities"],
        "verification": metrics["verification"],
        "owners": metrics["owners"],
        "event_counts": metrics["event_counts"],
        "actor_counts": metrics["actor_counts"],
        "throughput_by_reviewer": dict(throughput_by_actor),
        "cycle_time_hours": {
            "samples": len(cycle_times),
            "average": round(sum(cycle_times) / len(cycle_times), 2) if cycle_times else None,
            "min": min(cycle_times) if cycle_times else None,
            "max": max(cycle_times) if cycle_times else None,
        },
        "blocked": blocked_tasks,
        "stale_wip": stale_wip,
        "review_queue": review_queue,
        "lint_errors": metrics["lint_errors"],
    }


def _bar(label: str, value: int, total: int) -> str:
    pct = 0 if total == 0 else int((value / total) * 100)
    return f"<div class='bar-row'><span>{escape(label)}</span><div class='bar'><i style='width:{pct}%'></i></div><strong>{value}</strong></div>"


def render_html_dashboard(board: Board) -> str:
    report = observability_report(board)
    rows = task_rows(board)
    total = max(1, int(report["summary"]["total_tasks"]))
    state_bars = "\n".join(_bar(state, int(count), total) for state, count in report["states"].items())
    verification_total = max(1, sum(int(v) for v in report["verification"].values()))
    verification_bars = "\n".join(_bar(k, int(v), verification_total) for k, v in report["verification"].items())
    task_table = "\n".join(
        "<tr>" + "".join(f"<td>{escape(str(row.get(col, '')))}</td>" for col in ["id", "state", "priority", "owner", "verification_status", "title"]) + "</tr>"
        for row in rows
    )
    lint = report["lint_errors"] or ["No lint errors."]
    lint_items = "\n".join(f"<li>{escape(str(item))}</li>" for item in lint)
    review_items = "\n".join(f"<li><strong>{escape(x['id'])}</strong> — {escape(x['title'])}</li>" for x in report["review_queue"]) or "<li>No tasks in review.</li>"
    stale_items = "\n".join(f"<li><strong>{escape(x['id'])}</strong> — owner {escape(str(x.get('owner') or ''))}, {escape(str(x.get('hours_since_update')))}h since update</li>" for x in report["stale_wip"]) or "<li>No stale WIP detected.</li>"
    return f"""<!doctype html>
<html lang=\"en\">
<head>
<meta charset=\"utf-8\">
<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">
<title>Agent Kanban Dashboard</title>
<style>
body {{ font-family: system-ui, -apple-system, Segoe UI, sans-serif; margin: 2rem; line-height: 1.45; color: #17202a; }}
header {{ display: flex; justify-content: space-between; gap: 1rem; align-items: baseline; border-bottom: 1px solid #ddd; margin-bottom: 1.5rem; }}
.cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 1rem; }}
.card {{ border: 1px solid #ddd; border-radius: 12px; padding: 1rem; background: #fafafa; }}
.card strong {{ display: block; font-size: 1.8rem; }}
.grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 1.5rem; margin-top: 1.5rem; }}
.bar-row {{ display: grid; grid-template-columns: 90px 1fr 45px; gap: .75rem; align-items: center; margin: .5rem 0; }}
.bar {{ background: #e9ecef; height: 12px; border-radius: 999px; overflow: hidden; }}
.bar i {{ display: block; height: 100%; background: #4a5568; }}
table {{ border-collapse: collapse; width: 100%; margin-top: 1rem; }}
th, td {{ border-bottom: 1px solid #eee; padding: .45rem; text-align: left; vertical-align: top; }}
th {{ background: #f6f8fa; }}
code {{ background: #f6f8fa; padding: .1rem .3rem; border-radius: 4px; }}
</style>
</head>
<body>
<header>
  <h1>Agent Kanban Dashboard</h1>
  <p>Generated {escape(report['generated_at'])} · agent-kanban {escape(report['tool_version'])}</p>
</header>
<section class=\"cards\">
  <div class=\"card\"><span>Total tasks</span><strong>{report['summary']['total_tasks']}</strong></div>
  <div class=\"card\"><span>Eligible</span><strong>{report['summary']['eligible_tasks']}</strong></div>
  <div class=\"card\"><span>Done</span><strong>{report['summary']['done_tasks']}</strong></div>
  <div class=\"card\"><span>Lint errors</span><strong>{report['summary']['lint_errors']}</strong></div>
</section>
<section class=\"grid\">
  <div><h2>States</h2>{state_bars}</div>
  <div><h2>Verification</h2>{verification_bars}</div>
  <div><h2>Cycle time</h2><p>Samples: <strong>{report['cycle_time_hours']['samples']}</strong></p><p>Average: <strong>{report['cycle_time_hours']['average']}</strong> hours</p></div>
</section>
<section class=\"grid\">
  <div><h2>Review queue</h2><ul>{review_items}</ul></div>
  <div><h2>Stale WIP</h2><ul>{stale_items}</ul></div>
  <div><h2>Health</h2><ul>{lint_items}</ul></div>
</section>
<section>
  <h2>Tasks</h2>
  <table><thead><tr><th>ID</th><th>State</th><th>Priority</th><th>Owner</th><th>Verification</th><th>Title</th></tr></thead><tbody>{task_table}</tbody></table>
</section>
</body>
</html>
"""


def write_report(board: Board, output: Path | None = None) -> Path:
    board.ensure()
    target = output or (board.board_dir / "reports" / "observability.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(observability_report(board), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target


def write_dashboard(board: Board, output: Path | None = None) -> Path:
    board.ensure()
    target = output or (board.board_dir / "reports" / "dashboard.html")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render_html_dashboard(board), encoding="utf-8")
    return target


def write_export(board: Board, kind: str, output: Path | None = None) -> Path:
    board.ensure()
    target = output or (board.board_dir / "reports" / f"{kind}.csv")
    target.parent.mkdir(parents=True, exist_ok=True)
    if kind == "tasks":
        target.write_text(task_csv(board), encoding="utf-8")
    elif kind == "events":
        target.write_text(event_csv(board), encoding="utf-8")
    else:
        raise ValueError(f"Unknown export kind: {kind}")
    return target
