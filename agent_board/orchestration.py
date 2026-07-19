from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import json
import os
import shlex
import subprocess
import sys

from .board import Board
from .errors import BoardError


def utcnow() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


@dataclass(frozen=True)
class WorkerSpec:
    agent: str
    capabilities: list[str]


def runs_dir(board: Board) -> Path:
    return board.board_dir / "runs"


def run_path(board: Board, run_id: str) -> Path:
    return runs_dir(board) / f"{run_id}.json"


def stop_path(board: Board, run_id: str) -> Path:
    return runs_dir(board) / f"{run_id}.stop"


def make_run_id(prefix: str = "run") -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{prefix}-{stamp}-{os.getpid()}"


def worker_specs(count: int, capabilities: list[str] | None = None, prefix: str = "agent") -> list[WorkerSpec]:
    if count < 1:
        raise BoardError("--agents must be at least 1")
    caps = list(capabilities or [])
    return [WorkerSpec(agent=f"{prefix}-{idx:02d}", capabilities=caps) for idx in range(1, count + 1)]


def render_plan(workers: list[WorkerSpec], command: str, *, root: Path, iterations: int = 1, with_git: bool = False, verify: bool = False, submit: bool = False) -> str:
    lines = ["Agent Kanban orchestration plan", "", f"root: {root}", f"workers: {len(workers)}", f"iterations per worker: {iterations}", f"git workflow: {with_git}", f"verify: {verify}", f"submit: {submit}", "", "Worker commands:"]
    base = ["boardctl", "--root", str(root), "agent-loop"]
    if with_git:
        base.extend(["--git-start", "--git-guard", "--git-commit"])
    if verify:
        base.append("--verify")
    if submit:
        base.append("--submit")
    for worker in workers:
        cmd = base + ["--agent", worker.agent]
        for cap in worker.capabilities:
            cmd += ["--capability", cap]
        cmd += ["--command", command]
        lines.append("  " + shlex.join(cmd))
    return "\n".join(lines) + "\n"


def _load_run(board: Board, run_id: str) -> dict[str, Any]:
    path = run_path(board, run_id)
    if not path.exists():
        raise BoardError(f"Unknown run: {run_id}")
    return json.loads(path.read_text(encoding="utf-8"))


def _write_run(board: Board, data: dict[str, Any]) -> Path:
    runs_dir(board).mkdir(parents=True, exist_ok=True)
    path = run_path(board, data["run_id"])
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def list_runs(board: Board) -> list[dict[str, Any]]:
    board.ensure()
    directory = runs_dir(board)
    if not directory.exists():
        return []
    items: list[dict[str, Any]] = []
    for path in sorted(directory.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            data = {"run_id": path.stem, "status": "corrupt", "path": str(path)}
        data.setdefault("path", str(path))
        data["stop_requested"] = stop_path(board, data.get("run_id", path.stem)).exists()
        items.append(data)
    return items


def request_stop(board: Board, run_id: str) -> Path:
    board.ensure()
    data = _load_run(board, run_id)
    path = stop_path(board, run_id)
    path.write_text(json.dumps({"run_id": run_id, "requested_at": utcnow()}, indent=2) + "\n", encoding="utf-8")
    data["status"] = "stopping"
    data["stop_requested_at"] = utcnow()
    _write_run(board, data)
    board.emit("orchestration_stop_requested", "BOARD", actor="boardctl", run_id=run_id)
    return path


def _agent_loop_command(root: Path, worker: WorkerSpec, command: str, *, with_git: bool, verify: bool, submit: bool, no_release_on_fail: bool) -> list[str]:
    args = [sys.executable, "-m", "agent_board.cli", "--root", str(root), "agent-loop", "--agent", worker.agent]
    for cap in worker.capabilities:
        args += ["--capability", cap]
    if with_git:
        args += ["--git-start", "--git-guard", "--git-commit"]
    if verify:
        args.append("--verify")
    if submit:
        args.append("--submit")
    if no_release_on_fail:
        args.append("--no-release-on-fail")
    args += ["--command", command]
    return args


def run_local(
    board: Board,
    *,
    agents: int,
    command: str,
    capabilities: list[str] | None = None,
    iterations: int = 1,
    concurrency: int | None = None,
    run_id: str | None = None,
    with_git: bool = False,
    verify: bool = False,
    submit: bool = False,
    no_release_on_fail: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    board.ensure()
    if iterations < 1:
        raise BoardError("--iterations must be at least 1")
    workers = worker_specs(agents, capabilities)
    concurrency = concurrency or agents
    if concurrency < 1:
        raise BoardError("--concurrency must be at least 1")
    run_id = run_id or make_run_id()
    data: dict[str, Any] = {
        "run_id": run_id,
        "status": "planned" if dry_run else "running",
        "created_at": utcnow(),
        "updated_at": utcnow(),
        "root": str(board.root),
        "agents": [worker.__dict__ for worker in workers],
        "iterations": iterations,
        "concurrency": concurrency,
        "command": command,
        "with_git": with_git,
        "verify": verify,
        "submit": submit,
        "results": [],
    }
    _write_run(board, data)
    board.emit("orchestration_planned" if dry_run else "orchestration_started", "BOARD", actor="boardctl", run_id=run_id, agents=agents, iterations=iterations)
    if dry_run:
        return data

    def run_one(worker: WorkerSpec, iteration: int) -> dict[str, Any]:
        cmd = _agent_loop_command(board.root, worker, command, with_git=with_git, verify=verify, submit=submit, no_release_on_fail=no_release_on_fail)
        proc = subprocess.run(cmd, cwd=board.root, text=True, capture_output=True)
        return {
            "agent": worker.agent,
            "iteration": iteration,
            "exit_code": proc.returncode,
            "command": shlex.join(cmd),
            "stdout": proc.stdout[-4000:],
            "stderr": proc.stderr[-4000:],
            "finished_at": utcnow(),
        }

    status = "completed"
    try:
        for iteration in range(1, iterations + 1):
            if stop_path(board, run_id).exists():
                status = "stopped"
                break
            with ThreadPoolExecutor(max_workers=min(concurrency, len(workers))) as executor:
                futures = {executor.submit(run_one, worker, iteration): worker for worker in workers}
                for future in as_completed(futures):
                    result = future.result()
                    data["results"].append(result)
                    data["updated_at"] = utcnow()
                    _write_run(board, data)
            if stop_path(board, run_id).exists():
                status = "stopped"
                break
    except KeyboardInterrupt:
        status = "interrupted"
    except Exception as exc:
        status = "failed"
        data.setdefault("errors", []).append(str(exc))
        raise
    finally:
        data["status"] = status
        data["updated_at"] = utcnow()
        failures = [item for item in data["results"] if item.get("exit_code") not in (0, 1)]
        # exit code 1 often means no eligible task for that worker, not an orchestration failure.
        data["failure_count"] = len(failures)
        _write_run(board, data)
        board.emit("orchestration_finished", "BOARD", actor="boardctl", run_id=run_id, status=status, failure_count=len(failures))
    return data


def resume_run(board: Board, run_id: str) -> dict[str, Any]:
    data = _load_run(board, run_id)
    capabilities = []
    agents_data = data.get("agents") or []
    if agents_data:
        capabilities = list(agents_data[0].get("capabilities") or [])
    stop = stop_path(board, run_id)
    if stop.exists():
        stop.unlink()
    return run_local(
        board,
        agents=len(agents_data) or 1,
        command=data["command"],
        capabilities=capabilities,
        iterations=int(data.get("iterations", 1)),
        concurrency=int(data.get("concurrency", len(agents_data) or 1)),
        run_id=run_id,
        with_git=bool(data.get("with_git")),
        verify=bool(data.get("verify")),
        submit=bool(data.get("submit")),
    )
