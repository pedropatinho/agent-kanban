from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator, Any
import json
import os
import shutil
import subprocess

import yaml

from .errors import BoardError, InvalidTransition, LockError, TaskNotEligible, TaskNotFound
from .schema import TASK_CARD_SCHEMA
from .task import Task, parse_task, write_task
from .templates import TEMPLATES, render_template
from .github import GitHubClient, parse_github_number, task_issue_title, task_issue_body, pr_body
from .version import __version__, PROTOCOL_VERSION, BOARD_SCHEMA_VERSION, TASK_SCHEMA_VERSION
from .coordination import SQLiteCoordinator

STATES = ["todo", "wip", "waiting", "blocked", "review", "done", "failed"]
CLAIMABLE_STATES = {"todo"}
DONE_STATE = "done"


@dataclass(frozen=True)
class BoardConfig:
    board_schema_version: int = BOARD_SCHEMA_VERSION
    protocol_version: str = PROTOCOL_VERSION
    tool_version: str = __version__
    lease_minutes: int = 30
    wip_limit_per_agent: int = 1
    global_wip_limit: int = 0
    max_attempts: int = 5
    require_review: bool = True
    require_verification_on_submit: bool = False
    require_affected_areas_on_submit: bool = False
    require_git_guard_on_submit: bool = False
    min_quality_score_on_submit: int = 0
    require_no_blocking_comments_on_approve: bool = True
    auto_conflict_on_affected_areas: bool = True
    git_worktree_base: str = ".worktrees"
    git_branch_prefix: str = "agent"
    git_ignore_board_changes: bool = True
    coordination_backend: str = "file"
    coordination_db: str = ".agent-board/coordination.sqlite3"


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso(dt: datetime) -> str:
    return dt.isoformat().replace("+00:00", "Z")


def parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def normalise_list(value: object) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(v) for v in value]
    return [str(value)]


def areas_overlap(left: list[str], right: list[str]) -> bool:
    for a in left:
        a_norm = a.rstrip("/") + "/"
        for b in right:
            b_norm = b.rstrip("/") + "/"
            if a_norm.startswith(b_norm) or b_norm.startswith(a_norm):
                return True
    return False


class Board:
    def __init__(self, root: Path):
        self.root = root
        self.board_dir = root / ".agent-board"
        self.locks_dir = self.board_dir / "locks"
        self.events_path = self.board_dir / "events.ndjson"
        self.config_path = self.board_dir / "config.yml"
        self.backups_dir = self.board_dir / "backups"

    def init(self) -> None:
        self.board_dir.mkdir(parents=True, exist_ok=True)
        for state in STATES:
            (self.board_dir / state).mkdir(exist_ok=True)
        self.locks_dir.mkdir(exist_ok=True)
        self.backups_dir.mkdir(exist_ok=True)
        if not self.events_path.exists():
            self.events_path.write_text("", encoding="utf-8")
        if not self.config_path.exists():
            self.config_path.write_text(
                f"board_schema_version: {BOARD_SCHEMA_VERSION}\n"
                f"protocol_version: '{PROTOCOL_VERSION}'\n"
                f"tool_version: '{__version__}'\n"
                "lease_minutes: 30\n"
                "wip_limit_per_agent: 1\n"
                "global_wip_limit: 0\n"
                "max_attempts: 5\n"
                "require_review: true\n"
                "require_verification_on_submit: false\n"
                "require_affected_areas_on_submit: false\n"
                "require_git_guard_on_submit: false\n"
                "min_quality_score_on_submit: 0\n"
                "require_no_blocking_comments_on_approve: true\n"
                "auto_conflict_on_affected_areas: true\n"
                "git_worktree_base: .worktrees\n"
                "git_branch_prefix: agent\n"
                "git_ignore_board_changes: true\n"
                "coordination_backend: file\n"
                "coordination_db: .agent-board/coordination.sqlite3\n",
                encoding="utf-8",
            )

    def ensure(self) -> None:
        if not self.board_dir.exists():
            raise BoardError("Board not initialised. Run: boardctl init")

    def config(self) -> BoardConfig:
        self.ensure()
        data = yaml.safe_load(self.config_path.read_text(encoding="utf-8")) if self.config_path.exists() else {}
        data = data or {}
        return BoardConfig(
            board_schema_version=int(data.get("board_schema_version", BOARD_SCHEMA_VERSION)),
            protocol_version=str(data.get("protocol_version", PROTOCOL_VERSION)),
            tool_version=str(data.get("tool_version", __version__)),
            lease_minutes=int(data.get("lease_minutes", 30)),
            wip_limit_per_agent=int(data.get("wip_limit_per_agent", 1)),
            global_wip_limit=int(data.get("global_wip_limit", 0)),
            max_attempts=int(data.get("max_attempts", 5)),
            require_review=bool(data.get("require_review", True)),
            require_verification_on_submit=bool(data.get("require_verification_on_submit", False)),
            require_affected_areas_on_submit=bool(data.get("require_affected_areas_on_submit", False)),
            require_git_guard_on_submit=bool(data.get("require_git_guard_on_submit", False)),
            min_quality_score_on_submit=int(data.get("min_quality_score_on_submit", 0)),
            require_no_blocking_comments_on_approve=bool(data.get("require_no_blocking_comments_on_approve", True)),
            auto_conflict_on_affected_areas=bool(data.get("auto_conflict_on_affected_areas", True)),
            git_worktree_base=str(data.get("git_worktree_base", ".worktrees")),
            git_branch_prefix=str(data.get("git_branch_prefix", "agent")),
            git_ignore_board_changes=bool(data.get("git_ignore_board_changes", True)),
            coordination_backend=str(data.get("coordination_backend", "file")),
            coordination_db=str(data.get("coordination_db", ".agent-board/coordination.sqlite3")),
        )

    def coordinator(self) -> SQLiteCoordinator | None:
        cfg = self.config()
        backend = cfg.coordination_backend.lower()
        if backend in {"file", "files", "none", ""}:
            return None
        if backend != "sqlite":
            raise BoardError(f"Unknown coordination_backend: {cfg.coordination_backend}")
        db_path = Path(cfg.coordination_db)
        if not db_path.is_absolute():
            db_path = self.root / db_path
        return SQLiteCoordinator(db_path)

    def coordination_init(self, backend: str = "sqlite", db: str = ".agent-board/coordination.sqlite3") -> dict[str, Any]:
        self.init()
        if backend != "sqlite":
            raise BoardError("Only the sqlite coordination backend is currently supported")
        data = yaml.safe_load(self.config_path.read_text(encoding="utf-8")) or {}
        data["coordination_backend"] = backend
        data["coordination_db"] = db
        self.config_path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
        coord = SQLiteCoordinator(self.root / db if not Path(db).is_absolute() else Path(db))
        coord.init()
        self.emit("coordination_enabled", "BOARD", actor="boardctl", backend=backend, db=db)
        return {"backend": backend, "db": db, "path": str(coord.path)}

    def coordination_status(self, stale_lock_minutes: int = 60) -> dict[str, Any]:
        self.ensure()
        cfg = self.config()
        payload: dict[str, Any] = {"backend": cfg.coordination_backend, "db": cfg.coordination_db}
        coord = self.coordinator()
        if coord is None:
            payload.update({"enabled": False, "exists": False, "locks": 0, "events": 0, "stale_locks": []})
            return payload
        status = coord.status(stale_lock_minutes=stale_lock_minutes)
        payload.update({
            "enabled": True,
            "path": str(status.path),
            "exists": status.exists,
            "schema_version": status.schema_version,
            "locks": status.lock_count,
            "events": status.event_count,
            "stale_locks": status.stale_locks,
        })
        return payload

    def coordination_cleanup(self, stale_lock_minutes: int = 60) -> list[str]:
        coord = self.coordinator()
        if coord is None:
            return []
        return coord.cleanup_stale_locks(stale_lock_minutes=stale_lock_minutes)

    def state_dir(self, state: str) -> Path:
        if state not in STATES:
            raise BoardError(f"Unknown state: {state}")
        return self.board_dir / state

    def all_tasks(self) -> list[Task]:
        self.ensure()
        tasks: list[Task] = []
        for state in STATES:
            for path in sorted(self.state_dir(state).glob("*.md")):
                tasks.append(parse_task(path, state))
        return tasks

    def by_id(self) -> dict[str, Task]:
        tasks = self.all_tasks()
        seen: dict[str, Task] = {}
        for task in tasks:
            if task.id in seen:
                raise BoardError(f"Duplicate task id: {task.id}")
            seen[task.id] = task
        return seen

    def get(self, task_id: str) -> Task:
        tasks = self.by_id()
        try:
            return tasks[task_id]
        except KeyError as exc:
            raise TaskNotFound(task_id) from exc

    @contextmanager
    def lock(self, task_id: str) -> Iterator[None]:
        coord = self.coordinator()
        if coord is not None:
            with coord.lock(f"task:{task_id}", owner="boardctl"):
                yield
            return
        self.locks_dir.mkdir(exist_ok=True)
        lock_path = self.locks_dir / f"{task_id}.lock"
        try:
            fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(json.dumps({"pid": os.getpid(), "created_at": iso(utcnow())}))
        except FileExistsError as exc:
            raise LockError(f"Task is locked: {task_id}") from exc
        try:
            yield
        finally:
            try:
                lock_path.unlink()
            except FileNotFoundError:
                pass

    def emit(self, event: str, task: str, actor: str | None = None, **extra: object) -> None:
        self.events_path.parent.mkdir(parents=True, exist_ok=True)
        record = {"event": event, "task": task, "actor": actor, "at": iso(utcnow())}
        record.update(extra)
        with self.events_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        try:
            coord = self.coordinator()
            if coord is not None:
                coord.append_event(event, task, actor, dict(extra))
        except Exception:
            # The append-only Markdown event log is authoritative. SQLite event
            # mirroring should never make a task transition fail.
            pass

    def backup_task(self, task: Task, reason: str) -> Path | None:
        """Copy a task card before destructive changes.

        Backups are deliberately best-effort: failure to back up should not hide
        the original operation error, but successful backups make recovery easier.
        """
        if not task.path.exists():
            return None
        self.backups_dir.mkdir(parents=True, exist_ok=True)
        stamp = iso(utcnow()).replace(":", "").replace("-", "").replace("Z", "Z")
        safe_reason = self._safe_ref(reason)
        target = self.backups_dir / f"{stamp}-{task.id}-{task.state}-{safe_reason}.md"
        shutil.copy2(task.path, target)
        return target

    def backup_board(self, reason: str = "manual") -> Path:
        self.ensure()
        self.backups_dir.mkdir(parents=True, exist_ok=True)
        stamp = iso(utcnow()).replace(":", "").replace("-", "").replace("Z", "Z")
        target = self.backups_dir / f"{stamp}-board-{self._safe_ref(reason)}"
        target.mkdir(parents=True, exist_ok=False)
        for state in STATES:
            src_dir = self.state_dir(state)
            dst_dir = target / state
            dst_dir.mkdir(exist_ok=True)
            for card in src_dir.glob("*.md"):
                shutil.copy2(card, dst_dir / card.name)
        for extra in [self.config_path, self.events_path, self.board_dir / "board.md"]:
            if extra.exists() and extra.is_file():
                shutil.copy2(extra, target / extra.name)
        self.emit("backup_created", "BOARD", actor="boardctl", path=str(target.relative_to(self.root)))
        return target

    def move(self, task: Task, new_state: str) -> Task:
        target = self.state_dir(new_state) / task.path.name
        target.parent.mkdir(exist_ok=True)
        self.backup_task(task, f"move-to-{new_state}")
        os.replace(task.path, target)
        task.path = target
        task.state = new_state
        return task

    def create(self, task_id: str, title: str, priority: str = "medium", body: str | None = None, **meta: Any) -> Task:
        self.ensure()
        path = self.state_dir("todo") / f"{task_id}.md"
        if path.exists() or task_id in self.by_id():
            raise BoardError(f"Task already exists: {task_id}")
        now = iso(utcnow())
        task_meta: dict[str, Any] = {
            "schema_version": TASK_SCHEMA_VERSION,
            "id": task_id,
            "title": title,
            "type": "task",
            "priority": priority,
            "parent": None,
            "depends_on": [],
            "conflicts_with": [],
            "required_capabilities": [],
            "owner": None,
            "lease_expires": None,
            "attempt": 0,
            "created_at": now,
            "updated_at": now,
            "affected_areas": [],
            "verification": [],
            "verification_status": None,
        }
        task_meta.update(meta)
        task = Task(
            path=path,
            state="todo",
            meta=task_meta,
            body=body or "## Context\n\n## Specification\n\n## Acceptance criteria\n\n- [ ] \n",
        )
        write_task(task)
        self.emit("created", task_id, actor="boardctl")
        return task

    def template_names(self) -> list[str]:
        return sorted(TEMPLATES)

    def template_info(self, name: str) -> dict[str, Any]:
        try:
            template = TEMPLATES[name]
        except KeyError as exc:
            raise BoardError(f"Unknown template: {name}") from exc
        return {
            "name": template.name,
            "description": template.description,
            "type": template.type,
            "required_capabilities": list(template.required_capabilities),
            "verification": list(template.verification),
        }

    def card_schema(self) -> dict[str, Any]:
        return TASK_CARD_SCHEMA

    def create_from_template(
        self,
        task_id: str,
        title: str,
        template: str,
        priority: str = "medium",
        variables: dict[str, str] | None = None,
        **meta: Any,
    ) -> Task:
        try:
            template_meta, body = render_template(template, variables)
        except KeyError as exc:
            raise BoardError(str(exc)) from exc
        merged = dict(template_meta)
        for key, value in meta.items():
            if value not in (None, [], {}):
                merged[key] = value
        return self.create(task_id, title, priority=priority, body=body, **merged)

    def _dependency_cycle_errors_for_graph(self, graph: dict[str, list[str]]) -> list[str]:
        seen: set[str] = set()
        stack: list[str] = []
        errors: list[str] = []

        def visit(node: str) -> None:
            if node in stack:
                cycle = stack[stack.index(node):] + [node]
                errors.append("Dependency cycle: " + " -> ".join(cycle))
                return
            if node in seen:
                return
            seen.add(node)
            stack.append(node)
            for dep in graph.get(node, []):
                if dep in graph:
                    visit(dep)
            stack.pop()

        for node in sorted(graph):
            visit(node)
        return sorted(set(errors))

    def dependency_report(self, task_id: str) -> dict[str, Any]:
        task = self.get(task_id)
        tasks = self.by_id()
        dependencies = []
        for dep in task.depends_on:
            dep_task = tasks.get(dep)
            dependencies.append({
                "id": dep,
                "state": dep_task.state if dep_task else "missing",
                "title": dep_task.title if dep_task else None,
                "satisfied": bool(dep_task and dep_task.state == DONE_STATE),
            })
        dependents = []
        for other in tasks.values():
            if task_id in other.depends_on:
                dependents.append({"id": other.id, "state": other.state, "title": other.title})
        return {"task": task_id, "depends_on": dependencies, "dependents": sorted(dependents, key=lambda item: item["id"])}

    def update_dependencies(
        self,
        task_id: str,
        *,
        add: list[str] | None = None,
        remove: list[str] | None = None,
        set_to: list[str] | None = None,
        clear: bool = False,
        actor: str = "boardctl",
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """Update a task's depends_on list without manual Markdown editing."""
        add = normalise_list(add)
        remove = normalise_list(remove)
        set_to = None if set_to is None else normalise_list(set_to)
        if clear and set_to is not None:
            raise BoardError("Use either --clear or --set, not both")
        if not add and not remove and set_to is None and not clear:
            return self.dependency_report(task_id)

        with self.lock(task_id):
            tasks = self.by_id()
            if task_id not in tasks:
                raise TaskNotFound(task_id)
            task = tasks[task_id]
            before = list(task.depends_on)
            deps = [] if clear else (list(set_to) if set_to is not None else list(before))

            for dep in remove:
                deps = [item for item in deps if item != dep]
            for dep in add:
                if dep not in deps:
                    deps.append(dep)

            if task_id in deps:
                raise BoardError(f"{task_id}: a task cannot depend on itself")
            missing = [dep for dep in deps if dep not in tasks]
            if missing:
                raise BoardError(f"{task_id}: unknown dependency task(s): {', '.join(missing)}")

            graph = {tid: list(t.depends_on) for tid, t in tasks.items()}
            graph[task_id] = list(deps)
            cycles = self._dependency_cycle_errors_for_graph(graph)
            if cycles:
                raise BoardError("; ".join(cycles))

            result = {
                "task": task_id,
                "before": before,
                "after": deps,
                "added": [dep for dep in deps if dep not in before],
                "removed": [dep for dep in before if dep not in deps],
                "changed": before != deps,
                "dry_run": dry_run,
            }
            if dry_run or before == deps:
                return result

            self.backup_task(task, "dependencies-update")
            task.meta["depends_on"] = deps
            task.meta["updated_at"] = iso(utcnow())
            write_task(task)
            self.emit(
                "dependencies_updated",
                task_id,
                actor=actor,
                before=before,
                after=deps,
                added=result["added"],
                removed=result["removed"],
            )
            return result

    def card_quality(self, task: Task) -> dict[str, Any]:
        warnings: list[str] = []
        score = 100
        body = task.body
        required_headings = ["Context", "Acceptance criteria"]
        for heading in required_headings:
            if f"## {heading}" not in body:
                warnings.append(f"missing heading: {heading}")
                score -= 15
        if "- [ ]" not in body:
            warnings.append("no checkbox acceptance criteria found")
            score -= 20
        if not normalise_list(task.meta.get("affected_areas")):
            warnings.append("affected_areas is empty; git-guard will be less useful")
            score -= 10
        if not normalise_list(task.meta.get("verification")):
            warnings.append("verification is empty; completion evidence may be weak")
            score -= 10
        if len(body.strip()) < 120:
            warnings.append("body is very short")
            score -= 15
        if "..." in body or "Describe " in body or "Record " in body:
            warnings.append("template placeholders appear to be unfilled")
            score -= 15
        return {"task": task.id, "score": max(score, 0), "warnings": warnings}

    def card_quality_by_id(self, task_id: str) -> dict[str, Any]:
        return self.card_quality(self.get(task_id))

    def policy_report(self, task_id: str, *, action: str = "submit") -> dict[str, Any]:
        """Evaluate configurable policy gates for a task/action.

        Policy gates are intentionally conservative and local: they do not replace
        human judgement, but they make unsafe task transitions explicit before an
        autonomous agent submits or approves work.
        """
        task = self.get(task_id)
        cfg = self.config()
        checks: list[dict[str, Any]] = []

        def add(name: str, passed: bool, severity: str, message: str, *, configured: bool = True, details: Any = None) -> None:
            checks.append({
                "name": name,
                "passed": bool(passed),
                "severity": severity,
                "configured": bool(configured),
                "message": message,
                "details": details,
            })

        if action in {"submit", "all"}:
            if cfg.require_verification_on_submit:
                add(
                    "verification_on_submit",
                    task.meta.get("verification_status") == "passed",
                    "blocker",
                    "Task must have passed verification before submit.",
                )
            else:
                add("verification_on_submit", True, "info", "Verification is not required by config.", configured=False)

            if cfg.require_affected_areas_on_submit:
                areas = normalise_list(task.meta.get("affected_areas"))
                add(
                    "affected_areas_on_submit",
                    bool(areas),
                    "blocker",
                    "Task must declare affected_areas before submit.",
                    details=areas,
                )
            else:
                add("affected_areas_on_submit", True, "info", "affected_areas is not required by config.", configured=False)

            if cfg.min_quality_score_on_submit > 0:
                quality = self.card_quality(task)
                add(
                    "minimum_quality_score",
                    int(quality.get("score", 0)) >= cfg.min_quality_score_on_submit,
                    "blocker",
                    f"Task quality score must be at least {cfg.min_quality_score_on_submit}.",
                    details=quality,
                )
            else:
                add("minimum_quality_score", True, "info", "No minimum task quality score is configured.", configured=False)

            if cfg.require_git_guard_on_submit:
                try:
                    guard = self.git_guard(task_id)
                    add(
                        "git_guard_on_submit",
                        not guard.get("violations"),
                        "blocker",
                        "Git diff must stay inside affected_areas before submit.",
                        details=guard,
                    )
                except Exception as exc:
                    add(
                        "git_guard_on_submit",
                        False,
                        "blocker",
                        "Git guard could not run before submit.",
                        details=str(exc),
                    )
            else:
                add("git_guard_on_submit", True, "info", "Git guard is not required by config.", configured=False)

        if action in {"approve", "all"}:
            comments = list(task.meta.get("review_comments") or [])
            blocking = [c for c in comments if c.get("severity") in {"change", "blocker"}]
            if cfg.require_no_blocking_comments_on_approve:
                add(
                    "no_blocking_review_comments",
                    not blocking,
                    "blocker",
                    "Task cannot be approved while change/blocker review comments exist.",
                    details=blocking,
                )
            else:
                add("no_blocking_review_comments", True, "info", "Blocking review comments are not enforced by config.", configured=False)

        blocking_checks = [c for c in checks if not c["passed"] and c["severity"] == "blocker"]
        return {
            "task": task.id,
            "state": task.state,
            "action": action,
            "allowed": not blocking_checks,
            "checks": checks,
            "blocking": blocking_checks,
            "config": {
                "require_verification_on_submit": cfg.require_verification_on_submit,
                "require_affected_areas_on_submit": cfg.require_affected_areas_on_submit,
                "require_git_guard_on_submit": cfg.require_git_guard_on_submit,
                "min_quality_score_on_submit": cfg.min_quality_score_on_submit,
                "require_no_blocking_comments_on_approve": cfg.require_no_blocking_comments_on_approve,
            },
        }

    def enforce_policy(self, task_id: str, *, action: str) -> None:
        report = self.policy_report(task_id, action=action)
        if not report["allowed"]:
            reasons = "; ".join(c["message"] for c in report["blocking"])
            raise InvalidTransition(f"Policy gate failed for {action}: {reasons}")


    def _git(self, *args: str, cwd: Path | None = None, check: bool = True) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", *args],
            cwd=cwd or self.root,
            text=True,
            capture_output=True,
            check=check,
        )

    def ensure_git_repo(self) -> None:
        proc = self._git("rev-parse", "--show-toplevel", check=False)
        if proc.returncode != 0:
            raise BoardError("Not a Git repository. Run `git init` or use boardctl without Git commands.")
        top = Path(proc.stdout.strip()).resolve()
        if top != self.root.resolve():
            raise BoardError(f"Git top-level is {top}, but board root is {self.root}")

    def git_head(self, cwd: Path | None = None) -> str:
        self.ensure_git_repo()
        proc = self._git("rev-parse", "HEAD", cwd=cwd)
        return proc.stdout.strip()

    def git_current_branch(self, cwd: Path | None = None) -> str:
        self.ensure_git_repo()
        proc = self._git("rev-parse", "--abbrev-ref", "HEAD", cwd=cwd, check=False)
        return proc.stdout.strip() if proc.returncode == 0 else "HEAD"

    def _safe_ref(self, value: str) -> str:
        safe = []
        for ch in value:
            if ch.isalnum() or ch in {"-", "_", "."}:
                safe.append(ch)
            else:
                safe.append("-")
        return "".join(safe).strip("-.") or "task"

    def task_branch(self, task_id: str, agent: str | None = None) -> str:
        cfg = self.config()
        suffix = self._safe_ref(task_id)
        if agent:
            return f"{cfg.git_branch_prefix}/{self._safe_ref(agent)}/{suffix}"
        return f"{cfg.git_branch_prefix}/{suffix}"

    def _branch_exists(self, branch: str) -> bool:
        return self._git("rev-parse", "--verify", branch, check=False).returncode == 0

    def _worktree_list_paths(self) -> set[Path]:
        proc = self._git("worktree", "list", "--porcelain", check=False)
        paths: set[Path] = set()
        if proc.returncode != 0:
            return paths
        for line in proc.stdout.splitlines():
            if line.startswith("worktree "):
                paths.add(Path(line.split(" ", 1)[1]).resolve())
        return paths

    def git_start(self, task_id: str, agent: str, *, worktree: bool = True, base: str | None = None) -> Task:
        """Create or reuse a Git branch/worktree for a claimed task."""
        self.ensure_git_repo()
        with self.lock(task_id):
            task = self.get(task_id)
            if task.state != "wip" or task.meta.get("owner") != agent:
                raise InvalidTransition("Only the owning agent can start Git workspace for a WIP task")
            base_ref = base or "HEAD"
            base_revision = self._git("rev-parse", base_ref).stdout.strip()
            branch = task.meta.get("workspace", {}).get("branch") if isinstance(task.meta.get("workspace"), dict) else None
            branch = str(branch or self.task_branch(task_id, agent))
            if not self._branch_exists(branch):
                self._git("branch", branch, base_revision)
            workspace: dict[str, Any] = dict(task.meta.get("workspace") or {})
            workspace.update({
                "branch": branch,
                "base_revision": workspace.get("base_revision") or base_revision,
                "started_at": workspace.get("started_at") or iso(utcnow()),
            })
            if worktree:
                wt_base = self.root / self.config().git_worktree_base
                wt_base.mkdir(parents=True, exist_ok=True)
                wt_path = (wt_base / self._safe_ref(task_id)).resolve()
                if wt_path not in self._worktree_list_paths():
                    if wt_path.exists() and any(wt_path.iterdir()):
                        raise BoardError(f"Worktree path exists and is not registered: {wt_path}")
                    self._git("worktree", "add", str(wt_path), branch)
                workspace["worktree"] = os.path.relpath(wt_path, self.root)
            else:
                self._git("checkout", branch)
                workspace["worktree"] = None
            task.meta["workspace"] = workspace
            task.meta["updated_at"] = iso(utcnow())
            write_task(task)
            self.emit("git_started", task_id, actor=agent, branch=branch, worktree=workspace.get("worktree"))
            return task

    def _task_cwd(self, task: Task) -> Path:
        workspace = task.meta.get("workspace") if isinstance(task.meta.get("workspace"), dict) else {}
        worktree = workspace.get("worktree") if workspace else None
        if worktree:
            return (self.root / str(worktree)).resolve()
        return self.root

    def git_changed_files(self, task_id: str) -> list[str]:
        self.ensure_git_repo()
        task = self.get(task_id)
        cwd = self._task_cwd(task)
        workspace = task.meta.get("workspace") if isinstance(task.meta.get("workspace"), dict) else {}
        base = str(workspace.get("base_revision") or "HEAD")
        files: set[str] = set()
        proc = self._git("diff", "--name-only", f"{base}...HEAD", cwd=cwd, check=False)
        if proc.returncode == 0:
            files.update(line.strip() for line in proc.stdout.splitlines() if line.strip())
        proc = self._git("status", "--porcelain", cwd=cwd, check=False)
        if proc.returncode == 0:
            for line in proc.stdout.splitlines():
                if not line.strip():
                    continue
                # Porcelain v1 path starts at column 4; renames use "old -> new".
                path = line[3:].strip()
                if " -> " in path:
                    path = path.split(" -> ", 1)[1]
                if path:
                    files.add(path)
        cfg = self.config()
        if cfg.git_ignore_board_changes:
            files = {f for f in files if not f.startswith(".agent-board/") and not f.startswith(cfg.git_worktree_base.rstrip("/") + "/")}
        return sorted(files)

    def git_guard(self, task_id: str) -> dict[str, Any]:
        task = self.get(task_id)
        changed = self.git_changed_files(task_id)
        allowed_areas = normalise_list(task.meta.get("affected_areas"))
        if not allowed_areas:
            return {"task": task_id, "changed_files": changed, "allowed_areas": [], "violations": changed}
        def allowed(path: str) -> bool:
            for area in allowed_areas:
                prefix = area.rstrip("/")
                if path == prefix or path.startswith(prefix + "/"):
                    return True
            return False
        violations = [path for path in changed if not allowed(path)]
        return {"task": task_id, "changed_files": changed, "allowed_areas": allowed_areas, "violations": violations}

    def git_commit(self, task_id: str, agent: str, message: str | None = None, *, guard: bool = True) -> Task:
        self.ensure_git_repo()
        with self.lock(task_id):
            task = self.get(task_id)
            if task.state != "wip" or task.meta.get("owner") != agent:
                raise InvalidTransition("Only the owning agent can commit a WIP task")
            if guard:
                report = self.git_guard(task_id)
                if report["violations"]:
                    raise BoardError("Diff contains files outside affected_areas: " + ", ".join(report["violations"]))
            cwd = self._task_cwd(task)
            self._git("add", "-A", cwd=cwd)
            staged = self._git("diff", "--cached", "--name-only", cwd=cwd, check=False)
            if staged.returncode != 0 or not staged.stdout.strip():
                raise BoardError("No staged changes to commit")
            msg = message or f"{task.id}: {task.title}"
            proc = subprocess.run(
                ["git", "-c", "user.name=boardctl", "-c", "user.email=boardctl@example.invalid", "commit", "-m", msg],
                cwd=cwd,
                text=True,
                capture_output=True,
            )
            if proc.returncode != 0:
                raise BoardError(proc.stderr.strip() or proc.stdout.strip() or "git commit failed")
            revision = self._git("rev-parse", "HEAD", cwd=cwd).stdout.strip()
            workspace = dict(task.meta.get("workspace") or {})
            commits = list(workspace.get("commits") or [])
            commits.append(revision)
            workspace["commits"] = commits
            workspace["last_commit"] = revision
            task.meta["workspace"] = workspace
            task.meta["updated_at"] = iso(utcnow())
            write_task(task)
            self.emit("git_committed", task_id, actor=agent, revision=revision)
            return task

    def git_summary(self, task_id: str) -> dict[str, Any]:
        task = self.get(task_id)
        workspace = task.meta.get("workspace") if isinstance(task.meta.get("workspace"), dict) else {}
        return {
            "task": task.id,
            "state": task.state,
            "branch": workspace.get("branch"),
            "worktree": workspace.get("worktree"),
            "base_revision": workspace.get("base_revision"),
            "changed_files": self.git_changed_files(task_id),
            "guard": self.git_guard(task_id),
        }



    def github_link_issue(self, task_id: str, issue: str | int, *, url: str | None = None, actor: str = "boardctl") -> Task:
        """Attach a GitHub issue reference to a task card without network access."""
        number = int(issue) if isinstance(issue, int) else parse_github_number(str(issue), kind="issue")
        with self.lock(task_id):
            task = self.get(task_id)
            github = dict(task.meta.get("github") or {})
            github["issue"] = {"number": number, "url": url or (str(issue) if str(issue).startswith("http") else None), "linked_at": iso(utcnow())}
            task.meta["github"] = github
            task.meta["updated_at"] = iso(utcnow())
            write_task(task)
            self.emit("github_issue_linked", task_id, actor=actor, issue=number, url=github["issue"].get("url"))
            return task

    def github_link_pr(self, task_id: str, pr: str | int, *, url: str | None = None, actor: str = "boardctl") -> Task:
        """Attach a GitHub pull request reference to a task card without network access."""
        number = int(pr) if isinstance(pr, int) else parse_github_number(str(pr), kind="pr")
        with self.lock(task_id):
            task = self.get(task_id)
            github = dict(task.meta.get("github") or {})
            github["pull_request"] = {"number": number, "url": url or (str(pr) if str(pr).startswith("http") else None), "linked_at": iso(utcnow())}
            task.meta["github"] = github
            task.meta["updated_at"] = iso(utcnow())
            write_task(task)
            self.emit("github_pr_linked", task_id, actor=actor, pr=number, url=github["pull_request"].get("url"))
            return task

    def github_issue_preview(self, task_id: str) -> dict[str, Any]:
        task = self.get(task_id)
        labels = ["agent-kanban", f"priority:{task.meta.get('priority', 'medium')}"]
        for capability in normalise_list(task.meta.get("required_capabilities")):
            labels.append(f"capability:{capability}")
        return {"task": task.id, "title": task_issue_title(task), "body": task_issue_body(task), "labels": labels}

    def github_create_issue(self, task_id: str, *, labels: list[str] | None = None, dry_run: bool = False) -> dict[str, Any]:
        task = self.get(task_id)
        preview = self.github_issue_preview(task_id)
        final_labels = labels if labels is not None else preview["labels"]
        result = GitHubClient(self.root).create_issue(preview["title"], preview["body"], final_labels, dry_run=dry_run)
        if not dry_run and result.get("number"):
            self.github_link_issue(task_id, int(result["number"]), url=result.get("url"), actor="gh")
        return result

    def github_import_issue(self, issue: str | int, *, task_id: str | None = None, priority: str = "medium", dry_run: bool = False) -> dict[str, Any] | Task:
        number = int(issue) if isinstance(issue, int) else parse_github_number(str(issue), kind="issue")
        data = GitHubClient(self.root).issue_view(number)
        title = str(data.get("title") or f"GitHub issue #{number}")
        body = str(data.get("body") or "")
        labels = data.get("labels") or []
        label_names = [str(label.get("name")) for label in labels if isinstance(label, dict) and label.get("name")]
        tid = task_id or f"GH-{number}"
        card_body = (
            f"## Context\n\nImported from GitHub issue #{number}.\n\n"
            f"GitHub URL: {data.get('url') or 'not provided'}\n\n"
            f"## Specification\n\n{body.strip() or 'No issue body was provided.'}\n\n"
            f"## Acceptance criteria\n\n- [ ] Issue reproduced or understood.\n- [ ] Implementation or documentation change completed.\n- [ ] Relevant verification recorded.\n"
        )
        if dry_run:
            return {"dry_run": True, "id": tid, "title": title, "priority": priority, "labels": label_names, "body": card_body}
        task = self.create(tid, title, priority=priority, body=card_body)
        task.meta["github"] = {"issue": {"number": number, "url": data.get("url"), "state": data.get("state"), "imported_at": iso(utcnow())}}
        task.meta["github_labels"] = label_names
        task.meta["updated_at"] = iso(utcnow())
        write_task(task)
        self.emit("github_issue_imported", tid, actor="gh", issue=number, url=data.get("url"))
        return task

    def github_pr_preview(self, task_id: str, *, title: str | None = None, draft: bool = False) -> dict[str, Any]:
        task = self.get(task_id)
        workspace = task.meta.get("workspace") if isinstance(task.meta.get("workspace"), dict) else {}
        return {"task": task.id, "title": title or f"{task.id}: {task.title}", "body": pr_body(task), "head": workspace.get("branch"), "draft": draft}

    def github_pr_create(self, task_id: str, *, title: str | None = None, draft: bool = False, dry_run: bool = False) -> dict[str, Any]:
        preview = self.github_pr_preview(task_id, title=title, draft=draft)
        result = GitHubClient(self.root).create_pr(preview["title"], preview["body"], preview.get("head"), draft=draft, dry_run=dry_run)
        if not dry_run and result.get("number"):
            self.github_link_pr(task_id, int(result["number"]), url=result.get("url"), actor="gh")
        return result

    def github_status(self, task_id: str, *, fetch: bool = False) -> dict[str, Any]:
        task = self.get(task_id)
        github = dict(task.meta.get("github") or {})
        status: dict[str, Any] = {"task": task.id, "github": github}
        if fetch:
            client = GitHubClient(self.root)
            issue = github.get("issue") if isinstance(github.get("issue"), dict) else None
            pr = github.get("pull_request") if isinstance(github.get("pull_request"), dict) else None
            if issue and issue.get("number"):
                status["issue_remote"] = client.issue_view(int(issue["number"]))
            if pr and pr.get("number"):
                status["pr_remote"] = client.pr_view(int(pr["number"]))
        return status

    def done_ids(self) -> set[str]:
        return {task.id for task in self.all_tasks() if task.state == DONE_STATE}

    def active_tasks(self) -> list[Task]:
        return [task for task in self.all_tasks() if task.state in {"wip", "review"}]

    def active_ids(self) -> set[str]:
        return {task.id for task in self.active_tasks()}

    def wip_count_for_agent(self, agent: str) -> int:
        return sum(1 for task in self.all_tasks() if task.state == "wip" and task.meta.get("owner") == agent)

    def is_eligible(self, task: Task, capabilities: set[str] | None = None, agent: str | None = None) -> tuple[bool, str | None]:
        if task.state not in CLAIMABLE_STATES:
            return False, f"state is {task.state}"
        cfg = self.config()
        if int(task.meta.get("attempt") or 0) >= cfg.max_attempts:
            return False, f"max attempts reached: {cfg.max_attempts}"
        if agent and cfg.wip_limit_per_agent > 0 and self.wip_count_for_agent(agent) >= cfg.wip_limit_per_agent:
            return False, f"WIP limit reached for {agent}: {cfg.wip_limit_per_agent}"
        if cfg.global_wip_limit > 0 and len([t for t in self.all_tasks() if t.state == "wip"]) >= cfg.global_wip_limit:
            return False, f"global WIP limit reached: {cfg.global_wip_limit}"
        done = self.done_ids()
        missing = [dep for dep in task.depends_on if dep not in done]
        if missing:
            return False, f"missing dependencies: {', '.join(missing)}"
        active = self.active_ids()
        conflicts = [tid for tid in task.conflicts_with if tid in active]
        if conflicts:
            return False, f"conflicts active: {', '.join(conflicts)}"
        if cfg.auto_conflict_on_affected_areas:
            task_areas = normalise_list(task.meta.get("affected_areas"))
            for active_task in self.active_tasks():
                if active_task.id == task.id:
                    continue
                active_areas = normalise_list(active_task.meta.get("affected_areas"))
                if task_areas and active_areas and areas_overlap(task_areas, active_areas):
                    return False, f"affected_areas overlap with active task {active_task.id}"
        required = set(normalise_list(task.meta.get("required_capabilities")))
        if capabilities is not None and not required.issubset(capabilities):
            return False, f"missing capabilities: {', '.join(sorted(required - capabilities))}"
        return True, None

    def eligible_tasks(self, capabilities: set[str] | None = None, agent: str | None = None) -> list[Task]:
        candidates = []
        for task in self.all_tasks():
            ok, _ = self.is_eligible(task, capabilities=capabilities, agent=agent)
            if ok:
                candidates.append(task)
        candidates.sort(key=lambda t: (t.priority_rank, t.meta.get("created_at", ""), t.id))
        return candidates

    def next_task(self, capabilities: set[str] | None = None, agent: str | None = None) -> Task | None:
        tasks = self.eligible_tasks(capabilities=capabilities, agent=agent)
        return tasks[0] if tasks else None

    def claim_next(self, agent: str, lease_minutes: int | None = None, capabilities: set[str] | None = None) -> Task | None:
        """Claim the highest-priority eligible task for an agent.

        This is intentionally a retrying operation: another agent may claim the
        first eligible task between selection and claim, so we try the next one
        instead of failing the whole operation.
        """
        for candidate in self.eligible_tasks(capabilities=capabilities, agent=agent):
            try:
                return self.claim(candidate.id, agent, lease_minutes=lease_minutes, capabilities=capabilities)
            except (TaskNotEligible, LockError):
                continue
        return None

    def claim(self, task_id: str, agent: str, lease_minutes: int | None = None, capabilities: set[str] | None = None) -> Task:
        with self.lock(task_id):
            cfg = self.config()
            task = self.get(task_id)
            ok, reason = self.is_eligible(task, capabilities=capabilities, agent=agent)
            if not ok:
                raise TaskNotEligible(reason or "not eligible")
            lease = lease_minutes or cfg.lease_minutes
            now = utcnow()
            task.meta["owner"] = agent
            task.meta["claimed_at"] = iso(now)
            task.meta["heartbeat_at"] = iso(now)
            task.meta["lease_expires"] = iso(now + timedelta(minutes=lease))
            task.meta["attempt"] = int(task.meta.get("attempt") or 0) + 1
            task.meta["updated_at"] = iso(now)
            task.meta["verification_status"] = None
            write_task(task)
            task = self.move(task, "wip")
            self.emit("claimed", task_id, actor=agent, lease_minutes=lease)
            return task

    def heartbeat(self, task_id: str, agent: str, lease_minutes: int | None = None) -> Task:
        with self.lock(task_id):
            cfg = self.config()
            task = self.get(task_id)
            if task.state != "wip" or task.meta.get("owner") != agent:
                raise InvalidTransition("Only the owning agent can heartbeat a WIP task")
            now = utcnow()
            task.meta["heartbeat_at"] = iso(now)
            task.meta["lease_expires"] = iso(now + timedelta(minutes=lease_minutes or cfg.lease_minutes))
            task.meta["updated_at"] = iso(now)
            write_task(task)
            self.emit("heartbeat", task_id, actor=agent)
            return task

    def record_verification(self, task_id: str, agent: str | None = None, commands: list[str] | None = None, run: bool = True) -> Task:
        with self.lock(task_id):
            task = self.get(task_id)
            if task.state not in {"wip", "review"}:
                raise InvalidTransition("Only WIP or review tasks can be verified")
            if task.state == "wip" and agent and task.meta.get("owner") != agent:
                raise InvalidTransition("Only the owning agent can verify a WIP task")
            verification_commands = commands or normalise_list(task.meta.get("verification"))
            if not verification_commands:
                raise BoardError("Task has no verification commands; pass --cmd or edit the task")
            results = []
            all_passed = True
            for command in verification_commands:
                if run:
                    proc = subprocess.run(command, cwd=self.root, shell=True, text=True, capture_output=True)
                    exit_code = proc.returncode
                    stdout_tail = proc.stdout[-4000:]
                    stderr_tail = proc.stderr[-4000:]
                else:
                    exit_code = 0
                    stdout_tail = ""
                    stderr_tail = ""
                results.append({
                    "command": command,
                    "exit_code": exit_code,
                    "stdout_tail": stdout_tail,
                    "stderr_tail": stderr_tail,
                    "ran_at": iso(utcnow()),
                    "actor": agent,
                })
                if exit_code != 0:
                    all_passed = False
            task.meta["verification_results"] = results
            task.meta["verification_status"] = "passed" if all_passed else "failed"
            task.meta["verified_by"] = agent
            task.meta["verified_at"] = iso(utcnow())
            task.meta["updated_at"] = iso(utcnow())
            write_task(task)
            self.emit("verified", task_id, actor=agent, status=task.meta["verification_status"])
            return task

    def submit(self, task_id: str, agent: str) -> Task:
        with self.lock(task_id):
            task = self.get(task_id)
            if task.state != "wip" or task.meta.get("owner") != agent:
                raise InvalidTransition("Only the owning agent can submit a WIP task")
            self.enforce_policy(task_id, action="submit")
            task.meta["submitted_at"] = iso(utcnow())
            task.meta["updated_at"] = iso(utcnow())
            write_task(task)
            task = self.move(task, "review")
            self.emit("submitted", task_id, actor=agent)
            return task

    def accept(self, task_id: str, reviewer: str) -> Task:
        with self.lock(task_id):
            task = self.get(task_id)
            if task.state != "review":
                raise InvalidTransition("Only review tasks can be accepted")
            if task.meta.get("verification_status") not in {"passed", None}:
                raise InvalidTransition("Cannot accept a task with failed verification")
            task.meta["verified_by"] = reviewer
            task.meta["verified_at"] = iso(utcnow())
            task.meta["verification_status"] = "passed"
            task.meta["owner"] = None
            task.meta["lease_expires"] = None
            task.meta["updated_at"] = iso(utcnow())
            write_task(task)
            task = self.move(task, "done")
            self.emit("accepted", task_id, actor=reviewer)
            self.unblock_waiting()
            return task

    def reject(self, task_id: str, reviewer: str, reason: str) -> Task:
        with self.lock(task_id):
            task = self.get(task_id)
            if task.state != "review":
                raise InvalidTransition("Only review tasks can be rejected")
            task.meta["review_status"] = "rejected"
            task.meta["review_reason"] = reason
            task.meta["updated_at"] = iso(utcnow())
            write_task(task)
            task = self.move(task, "wip")
            self.emit("rejected", task_id, actor=reviewer, reason=reason)
            return task

    def release(self, task_id: str, agent: str | None = None) -> Task:
        with self.lock(task_id):
            task = self.get(task_id)
            if task.state != "wip":
                raise InvalidTransition("Only WIP tasks can be released")
            if agent and task.meta.get("owner") != agent:
                raise InvalidTransition("Only the owning agent can release this task")
            task.meta["owner"] = None
            task.meta["lease_expires"] = None
            task.meta["updated_at"] = iso(utcnow())
            write_task(task)
            task = self.move(task, "todo")
            self.emit("released", task_id, actor=agent)
            return task

    def block(self, task_id: str, agent: str | None, reason: str) -> Task:
        with self.lock(task_id):
            task = self.get(task_id)
            if task.state not in {"todo", "wip", "review"}:
                raise InvalidTransition(f"Cannot block task in state {task.state}")
            task.meta["blocked_reason"] = reason
            task.meta["blocked_at"] = iso(utcnow())
            task.meta["updated_at"] = iso(utcnow())
            if task.state == "wip":
                task.meta["owner"] = None
                task.meta["lease_expires"] = None
            write_task(task)
            task = self.move(task, "blocked")
            self.emit("blocked", task_id, actor=agent, reason=reason)
            return task

    def unblock(self, task_id: str, actor: str | None = None) -> Task:
        with self.lock(task_id):
            task = self.get(task_id)
            if task.state != "blocked":
                raise InvalidTransition("Only blocked tasks can be unblocked")
            task.meta["blocked_reason"] = None
            task.meta["updated_at"] = iso(utcnow())
            write_task(task)
            task = self.move(task, "todo")
            self.emit("unblocked", task_id, actor=actor)
            return task

    def split(self, task_id: str, agent: str, subtasks: list[dict[str, object]]) -> Task:
        with self.lock(task_id):
            parent = self.get(task_id)
            if parent.state != "wip" or parent.meta.get("owner") != agent:
                raise InvalidTransition("Only the owning agent can split a WIP task")
            ids = [str(item["id"]) for item in subtasks]
            if len(ids) != len(set(ids)):
                raise BoardError("Split file contains duplicate subtask ids")
            existing = self.by_id()
            duplicate = [tid for tid in ids if tid in existing]
            if duplicate:
                raise BoardError(f"Subtask already exists: {', '.join(duplicate)}")
            for item in subtasks:
                body = str(item.get("body") or "## Context\n\n## Acceptance criteria\n\n- [ ] \n")
                child = self.create(
                    task_id=str(item["id"]),
                    title=str(item.get("title", item["id"])),
                    priority=str(item.get("priority", parent.meta.get("priority", "medium"))),
                    body=body,
                    parent=parent.id,
                    depends_on=normalise_list(item.get("depends_on")),
                    conflicts_with=normalise_list(item.get("conflicts_with")),
                    required_capabilities=normalise_list(item.get("required_capabilities")),
                    affected_areas=normalise_list(item.get("affected_areas")),
                    verification=normalise_list(item.get("verification")),
                )
                write_task(child)
            parent.meta["type"] = "composite"
            parent.meta["children"] = ids
            parent.meta["owner"] = None
            parent.meta["lease_expires"] = None
            parent.meta["updated_at"] = iso(utcnow())
            write_task(parent)
            parent = self.move(parent, "waiting")
            self.emit("split", task_id, actor=agent, children=ids)
            return parent


    def review_queue(self, reviewer: str | None = None) -> list[Task]:
        """Return tasks waiting for human or peer review.

        If reviewer is provided, tasks explicitly assigned to that reviewer are
        listed first, followed by unassigned review tasks.
        """
        tasks = [task for task in self.all_tasks() if task.state == "review"]
        if reviewer:
            tasks.sort(key=lambda t: (
                0 if t.meta.get("reviewer") == reviewer else 1 if not t.meta.get("reviewer") else 2,
                t.priority_rank,
                t.meta.get("submitted_at", ""),
                t.id,
            ))
        else:
            tasks.sort(key=lambda t: (t.priority_rank, t.meta.get("submitted_at", ""), t.id))
        return tasks

    def review_start(self, task_id: str, reviewer: str) -> Task:
        with self.lock(task_id):
            task = self.get(task_id)
            if task.state != "review":
                raise InvalidTransition("Only review tasks can be assigned to a reviewer")
            task.meta["reviewer"] = reviewer
            task.meta["review_status"] = "in_review"
            task.meta["review_started_at"] = task.meta.get("review_started_at") or iso(utcnow())
            task.meta["updated_at"] = iso(utcnow())
            write_task(task)
            self.emit("review_started", task_id, actor=reviewer)
            return task

    def review_comment(self, task_id: str, reviewer: str, text: str, *, severity: str = "info", path: str | None = None) -> Task:
        if severity not in {"info", "suggestion", "change", "blocker"}:
            raise BoardError("severity must be one of: info, suggestion, change, blocker")
        with self.lock(task_id):
            task = self.get(task_id)
            if task.state != "review":
                raise InvalidTransition("Review comments can only be added to review tasks")
            stamp = iso(utcnow())
            comments = list(task.meta.get("review_comments") or [])
            comment = {"at": stamp, "reviewer": reviewer, "severity": severity, "text": text.strip()}
            if path:
                comment["path"] = path
            comments.append(comment)
            task.meta["review_comments"] = comments
            task.meta["updated_at"] = stamp
            location = f" `{path}`" if path else ""
            task.body = (
                task.body.rstrip()
                + f"\n\n## Review comment — {stamp} — {reviewer} — {severity}{location}\n\n{text.strip()}\n"
            )
            write_task(task)
            self.emit("review_commented", task_id, actor=reviewer, severity=severity, path=path)
            return task

    def review_checklist(self, task_id: str) -> str:
        task = self.get(task_id)
        if task.state != "review":
            raise InvalidTransition("Only review tasks have a review checklist")
        comments = list(task.meta.get("review_comments") or [])
        blocking = [c for c in comments if c.get("severity") in {"change", "blocker"}]
        verification_status = task.meta.get("verification_status")
        lines = [
            f"# Review checklist for {task.id}: {task.title}",
            "",
            f"Reviewer: `{task.meta.get('reviewer') or 'unassigned'}`",
            f"Implemented by: `{task.meta.get('owner') or task.meta.get('implemented_by') or 'unknown'}`",
            f"Verification status: `{verification_status or 'not recorded'}`",
            "",
            "## Required checks",
            "",
            "- [ ] Scope matches the task card and acceptance criteria.",
            "- [ ] No obvious regressions or security risks were introduced.",
            "- [ ] Verification evidence is present and relevant.",
            "- [ ] Git diff is inside `affected_areas`, or deviations are justified.",
            "- [ ] Documentation/tests were updated when appropriate.",
            "",
            "## Current review signals",
            "",
            f"- Blocking comments: `{len(blocking)}`",
            f"- Total comments: `{len(comments)}`",
        ]
        workspace = task.meta.get("workspace") if isinstance(task.meta.get("workspace"), dict) else {}
        if workspace:
            lines.extend([
                f"- Branch: `{workspace.get('branch')}`",
                f"- Last commit: `{workspace.get('last_commit') or 'not recorded'}`",
            ])
        if comments:
            lines.extend(["", "## Comments", ""])
            for c in comments:
                where = f" — `{c.get('path')}`" if c.get("path") else ""
                lines.append(f"- **{c.get('severity')}** by {c.get('reviewer')} at {c.get('at')}{where}: {c.get('text')}")
        return "\n".join(lines).rstrip() + "\n"

    def review_approve(self, task_id: str, reviewer: str, *, note: str | None = None, allow_blocking_comments: bool = False) -> Task:
        task = self.get(task_id)
        comments = list(task.meta.get("review_comments") or [])
        blocking = [c for c in comments if c.get("severity") in {"change", "blocker"}]
        if blocking and self.config().require_no_blocking_comments_on_approve and not allow_blocking_comments:
            raise InvalidTransition("Cannot approve while change/blocker review comments exist; use --allow-blocking-comments to override")
        if not allow_blocking_comments:
            self.enforce_policy(task_id, action="approve")
        if note:
            self.review_comment(task_id, reviewer, note, severity="info")
        with self.lock(task_id):
            task = self.get(task_id)
            if task.state != "review":
                raise InvalidTransition("Only review tasks can be approved")
            task.meta["review_status"] = "approved"
            task.meta["reviewer"] = reviewer
            task.meta["review_decision_at"] = iso(utcnow())
            write_task(task)
        return self.accept(task_id, reviewer)

    def review_request_changes(self, task_id: str, reviewer: str, reason: str) -> Task:
        # Preserve the reason both as structured metadata and as an auditable comment.
        self.review_comment(task_id, reviewer, reason, severity="change")
        return self.reject(task_id, reviewer, reason)

    def append_note(self, task_id: str, actor: str, note: str) -> Task:
        with self.lock(task_id):
            task = self.get(task_id)
            stamp = iso(utcnow())
            task.body = task.body.rstrip() + f"\n\n## Note — {stamp} — {actor}\n\n{note.strip()}\n"
            task.meta["updated_at"] = stamp
            write_task(task)
            self.emit("noted", task_id, actor=actor)
            return task

    def unblock_waiting(self) -> None:
        for task in self.all_tasks():
            if task.state != "waiting":
                continue
            children = set(normalise_list(task.meta.get("children")))
            if children and children.issubset(self.done_ids()):
                task.meta["updated_at"] = iso(utcnow())
                write_task(task)
                self.move(task, "todo")
                self.emit("children_completed", task.id, actor="boardctl")

    def fail(self, task_id: str, actor: str | None = None, reason: str | None = None) -> Task:
        with self.lock(task_id):
            task = self.get(task_id)
            if task.state == "done":
                raise InvalidTransition("Done tasks cannot be failed")
            task.meta["failure_reason"] = reason
            task.meta["owner"] = None
            task.meta["lease_expires"] = None
            task.meta["updated_at"] = iso(utcnow())
            write_task(task)
            task = self.move(task, "failed")
            self.emit("failed", task_id, actor=actor, reason=reason)
            return task

    def reconcile(self, actor: str = "boardctl") -> list[str]:
        changed: list[str] = []
        now = utcnow()
        cfg = self.config()
        for task in self.all_tasks():
            if task.state != "wip":
                continue
            expiry = parse_time(task.meta.get("lease_expires"))
            if expiry and expiry < now:
                with self.lock(task.id):
                    task = self.get(task.id)
                    task.meta["owner"] = None
                    task.meta["lease_expires"] = None
                    task.meta["updated_at"] = iso(utcnow())
                    write_task(task)
                    if int(task.meta.get("attempt") or 0) >= cfg.max_attempts:
                        self.move(task, "failed")
                        self.emit("max_attempts_failed", task.id, actor=actor)
                    else:
                        self.move(task, "todo")
                        self.emit("lease_expired", task.id, actor=actor)
                    changed.append(task.id)
        self.unblock_waiting()
        return changed


    def version_info(self) -> dict[str, Any]:
        """Return package, protocol, and board schema version information."""
        board_config: dict[str, Any] = {}
        if self.config_path.exists():
            board_config = yaml.safe_load(self.config_path.read_text(encoding="utf-8")) or {}
        return {
            "tool_version": __version__,
            "protocol_version": PROTOCOL_VERSION,
            "board_schema_version": BOARD_SCHEMA_VERSION,
            "task_schema_version": TASK_SCHEMA_VERSION,
            "board": {
                "initialised": self.board_dir.exists(),
                "config_path": str(self.config_path.relative_to(self.root)) if self.config_path.exists() else None,
                "board_schema_version": board_config.get("board_schema_version"),
                "protocol_version": board_config.get("protocol_version"),
                "tool_version": board_config.get("tool_version"),
            },
        }

    def migration_plan(self) -> list[str]:
        """Return the safe migrations needed to bring the board to v1.0."""
        self.ensure()
        actions: list[str] = []
        data = yaml.safe_load(self.config_path.read_text(encoding="utf-8")) if self.config_path.exists() else {}
        data = data or {}
        if data.get("board_schema_version") != BOARD_SCHEMA_VERSION:
            actions.append(f"set config board_schema_version={BOARD_SCHEMA_VERSION}")
        if data.get("protocol_version") != PROTOCOL_VERSION:
            actions.append(f"set config protocol_version={PROTOCOL_VERSION}")
        if data.get("tool_version") != __version__:
            actions.append(f"set config tool_version={__version__}")
        for task in self.all_tasks():
            if task.meta.get("schema_version") != TASK_SCHEMA_VERSION:
                actions.append(f"set {task.id} schema_version={TASK_SCHEMA_VERSION}")
            # Normalise stable nullable fields introduced before 1.0.
            for field in ["owner", "lease_expires", "parent"]:
                if field not in task.meta:
                    actions.append(f"set {task.id} {field}=null")
        return actions

    def migrate(self, *, dry_run: bool = False) -> dict[str, Any]:
        """Apply safe, idempotent migrations for the stable v1.0 protocol."""
        self.ensure()
        actions = self.migration_plan()
        backup_path: str | None = None
        if dry_run or not actions:
            return {"dry_run": dry_run, "backup": None, "actions": actions, "changed": False}
        backup_path = str(self.backup_board("migrate-v1.0").relative_to(self.root))
        data = yaml.safe_load(self.config_path.read_text(encoding="utf-8")) if self.config_path.exists() else {}
        data = data or {}
        data["board_schema_version"] = BOARD_SCHEMA_VERSION
        data["protocol_version"] = PROTOCOL_VERSION
        data["tool_version"] = __version__
        # Preserve user settings while emitting deterministic, readable YAML.
        self.config_path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
        for task in self.all_tasks():
            changed = False
            if task.meta.get("schema_version") != TASK_SCHEMA_VERSION:
                task.meta["schema_version"] = TASK_SCHEMA_VERSION
                changed = True
            for field in ["owner", "lease_expires", "parent"]:
                if field not in task.meta:
                    task.meta[field] = None
                    changed = True
            if changed:
                task.meta["updated_at"] = iso(utcnow())
                write_task(task)
                self.emit("task_migrated", task.id, actor="boardctl", schema_version=TASK_SCHEMA_VERSION)
        self.emit("board_migrated", "BOARD", actor="boardctl", protocol_version=PROTOCOL_VERSION, board_schema_version=BOARD_SCHEMA_VERSION)
        self.write_rendered_board()
        return {"dry_run": False, "backup": backup_path, "actions": actions, "changed": True}

    def validate_card(self, task: Task) -> list[str]:
        errors: list[str] = []
        required = ["schema_version", "id", "title", "type", "priority", "depends_on", "conflicts_with", "required_capabilities", "affected_areas", "verification"]
        for field in required:
            if field not in task.meta:
                errors.append(f"{task.id}: missing required field {field}")
        if task.meta.get("schema_version") not in {TASK_SCHEMA_VERSION, str(TASK_SCHEMA_VERSION)}:
            errors.append(f"{task.id}: unsupported schema_version {task.meta.get('schema_version')}")
        if str(task.meta.get("id", "")) != task.id:
            errors.append(f"{task.id}: id property is inconsistent")
        if str(task.meta.get("priority", "medium")).lower() not in {"critical", "high", "medium", "low"}:
            errors.append(f"{task.id}: invalid priority {task.meta.get('priority')}")
        task_type = str(task.meta.get("type", "task"))
        if task_type not in {"task", "composite", "research", "decision", "spike"}:
            errors.append(f"{task.id}: invalid type {task_type}")
        if not task.id or " " in task.id:
            errors.append(f"{task.id}: id must be non-empty and contain no spaces")
        for field in ["depends_on", "conflicts_with", "required_capabilities", "affected_areas", "verification", "children"]:
            value = task.meta.get(field)
            if value is not None and not isinstance(value, list):
                errors.append(f"{task.id}: {field} must be a list")
        attempt = task.meta.get("attempt", 0)
        if not isinstance(attempt, int) or attempt < 0:
            errors.append(f"{task.id}: attempt must be a non-negative integer")
        for field in ["created_at", "updated_at", "claimed_at", "heartbeat_at", "lease_expires", "submitted_at", "verified_at"]:
            value = task.meta.get(field)
            if value:
                try:
                    parse_time(str(value))
                except ValueError:
                    errors.append(f"{task.id}: {field} is not a valid ISO timestamp")
        if task.state == "wip":
            if not task.meta.get("owner"):
                errors.append(f"{task.id}: WIP task lacks owner")
            if not task.meta.get("lease_expires"):
                errors.append(f"{task.id}: WIP task lacks lease_expires")
        if task.state in {"todo", "blocked", "done", "failed"} and task.meta.get("owner"):
            errors.append(f"{task.id}: {task.state} task should not have owner")
        if task.state == "done" and task.meta.get("verification_status") != "passed":
            errors.append(f"{task.id}: done task lacks passed verification_status")
        return errors

    def validate_card_by_id(self, task_id: str) -> list[str]:
        return self.validate_card(self.get(task_id))

    def stale_lock_paths(self, older_than_minutes: int = 60) -> list[Path]:
        self.ensure()
        cutoff = utcnow() - timedelta(minutes=older_than_minutes)
        stale: list[Path] = []
        for path in self.locks_dir.glob("*.lock"):
            try:
                data = json.loads(path.read_text(encoding="utf-8") or "{}")
                created = parse_time(data.get("created_at"))
            except Exception:
                created = None
            if created is None or created < cutoff:
                stale.append(path)
        return stale

    def doctor(self, *, stale_lock_minutes: int = 60) -> dict[str, Any]:
        errors = self.lint()
        stale_locks = self.stale_lock_paths(stale_lock_minutes)
        expired_wip = []
        now = utcnow()
        for task in self.all_tasks():
            if task.state == "wip":
                expiry = parse_time(task.meta.get("lease_expires"))
                if expiry and expiry < now:
                    expired_wip.append(task.id)
        coordination = self.coordination_status() if self.board_dir.exists() else {"enabled": False, "stale_locks": []}
        coord_stale = coordination.get("stale_locks", []) if coordination.get("enabled") else []
        return {
            "ok": not errors and not stale_locks and not expired_wip and not coord_stale,
            "lint_errors": errors,
            "stale_locks": [str(path.relative_to(self.root)) for path in stale_locks],
            "coordination": coordination,
            "expired_wip": expired_wip,
            "recommendations": self._doctor_recommendations(errors, stale_locks, expired_wip),
        }

    def _doctor_recommendations(self, errors: list[str], stale_locks: list[Path], expired_wip: list[str]) -> list[str]:
        recs: list[str] = []
        if stale_locks:
            recs.append("Run `boardctl repair --stale-lock-minutes N` to remove stale lock files.")
        if expired_wip:
            recs.append("Run `boardctl reconcile` or `boardctl repair` to recover expired WIP leases.")
        if any("filename should be" in error for error in errors):
            recs.append("Run `boardctl repair --rename-cards` to rename task files to their canonical ids.")
        if errors and not recs:
            recs.append("Fix card metadata manually, then run `boardctl lint` again.")
        return recs

    def repair(self, *, stale_lock_minutes: int = 60, rename_cards: bool = False, dry_run: bool = False) -> dict[str, Any]:
        self.ensure()
        actions: list[str] = []
        backup_path: str | None = None
        if not dry_run:
            backup_path = str(self.backup_board("repair").relative_to(self.root))
        for path in self.stale_lock_paths(stale_lock_minutes):
            actions.append(f"remove stale lock {path.relative_to(self.root)}")
            if not dry_run:
                path.unlink(missing_ok=True)
        if not dry_run:
            for name in self.coordination_cleanup(stale_lock_minutes=stale_lock_minutes):
                actions.append(f"remove stale coordination lock {name}")
        else:
            for item in self.coordination_status(stale_lock_minutes=stale_lock_minutes).get("stale_locks", []):
                actions.append(f"would remove stale coordination lock {item.get('name')}")
        if rename_cards:
            for task in self.all_tasks():
                expected = task.path.with_name(f"{task.id}.md")
                if expected != task.path:
                    actions.append(f"rename {task.path.relative_to(self.root)} -> {expected.relative_to(self.root)}")
                    if not dry_run:
                        if expected.exists():
                            raise BoardError(f"Cannot rename {task.path}: target exists {expected}")
                        self.backup_task(task, "rename-card")
                        os.replace(task.path, expected)
        if not dry_run:
            changed = self.reconcile(actor="repair")
            for task_id in changed:
                actions.append(f"reconcile {task_id}")
            self.write_rendered_board()
            actions.append("render board.md")
        else:
            expired = self.doctor(stale_lock_minutes=stale_lock_minutes)["expired_wip"]
            for task_id in expired:
                actions.append(f"would reconcile {task_id}")
        return {"dry_run": dry_run, "backup": backup_path, "actions": actions, "remaining_lint_errors": self.lint() if not dry_run else []}

    def lint(self) -> list[str]:
        errors: list[str] = []
        tasks = self.all_tasks()
        ids = [task.id for task in tasks]
        if len(ids) != len(set(ids)):
            errors.append("Duplicate task ids exist")
        id_set = set(ids)
        for task in tasks:
            errors.extend(self.validate_card(task))
            if task.path.name != f"{task.id}.md":
                errors.append(f"{task.id}: filename should be {task.id}.md")
            for dep in task.depends_on:
                if dep not in id_set:
                    errors.append(f"{task.id}: missing dependency {dep}")
            for conflict in task.conflicts_with:
                if conflict not in id_set:
                    errors.append(f"{task.id}: missing conflict task {conflict}")
            parent = task.meta.get("parent")
            if parent and parent not in id_set:
                errors.append(f"{task.id}: missing parent {parent}")
            children = normalise_list(task.meta.get("children"))
            for child in children:
                if child not in id_set:
                    errors.append(f"{task.id}: missing child {child}")
            if task.state == "done" and task.meta.get("verification_status") != "passed":
                errors.append(f"{task.id}: done task lacks passed verification_status")
            if task.state == "wip":
                if not task.meta.get("owner"):
                    errors.append(f"{task.id}: WIP task lacks owner")
                if not task.meta.get("lease_expires"):
                    errors.append(f"{task.id}: WIP task lacks lease_expires")
        errors.extend(self._cycle_errors(tasks))
        return sorted(set(errors))

    def _cycle_errors(self, tasks: list[Task]) -> list[str]:
        graph = {task.id: task.depends_on for task in tasks}
        seen: set[str] = set()
        stack: set[str] = set()
        errors: list[str] = []

        def visit(node: str) -> None:
            if node in stack:
                errors.append(f"Dependency cycle involving {node}")
                return
            if node in seen:
                return
            seen.add(node)
            stack.add(node)
            for dep in graph.get(node, []):
                visit(dep)
            stack.remove(node)

        for node in graph:
            visit(node)
        return sorted(set(errors))

    def task_context(self, task_id: str, include_done: bool = False) -> str:
        task = self.get(task_id)
        all_by_id = self.by_id()
        lines = [f"# Context for {task.id}: {task.title}", ""]
        lines.append(f"State: `{task.state}`")
        if task.meta.get("owner"):
            lines.append(f"Owner: `{task.meta.get('owner')}`")
        lines.append("")
        lines.append("## Task card")
        lines.append("")
        lines.append(task.path.read_text(encoding="utf-8").rstrip())
        lines.append("")
        deps = task.depends_on
        if deps:
            lines.append("## Dependencies")
            lines.append("")
            for dep in deps:
                dep_task = all_by_id.get(dep)
                if dep_task is None:
                    lines.append(f"- {dep}: missing")
                elif include_done or dep_task.state != "done":
                    lines.append(f"- {dep}: {dep_task.state} — {dep_task.title}")
            lines.append("")
        children = normalise_list(task.meta.get("children"))
        if children:
            lines.append("## Children")
            lines.append("")
            for child in children:
                child_task = all_by_id.get(child)
                if child_task is None:
                    lines.append(f"- {child}: missing")
                else:
                    lines.append(f"- {child}: {child_task.state} — {child_task.title}")
            lines.append("")
        return "\n".join(lines).rstrip() + "\n"

    def render(self) -> str:
        lines = ["# Agent Kanban Board", ""]
        for state in STATES:
            tasks = [task for task in self.all_tasks() if task.state == state]
            lines.append(f"## {state}")
            lines.append("")
            if not tasks:
                lines.append("_No tasks._")
            else:
                for task in sorted(tasks, key=lambda t: (t.priority_rank, t.id)):
                    owner = f" — {task.meta.get('owner')}" if task.meta.get("owner") else ""
                    deps = f" deps={','.join(task.depends_on)}" if task.depends_on else ""
                    ver = f" verify={task.meta.get('verification_status')}" if task.meta.get("verification_status") else ""
                    lines.append(f"- **{task.id}** — {task.title}{owner}{deps}{ver}")
            lines.append("")
        return "\n".join(lines)

    def write_rendered_board(self) -> Path:
        path = self.board_dir / "board.md"
        path.write_text(self.render(), encoding="utf-8")
        return path

    def mermaid(self) -> str:
        lines = ["flowchart TD"]
        tasks = self.all_tasks()
        if not tasks:
            return "flowchart TD\n"
        for task in tasks:
            label = f"{task.id}<br/>{task.title}"
            lines.append(f'  {task.id.replace("-", "_")}["{label}"]')
            for dep in task.depends_on:
                lines.append(f'  {dep.replace("-", "_")} --> {task.id.replace("-", "_")}')
        return "\n".join(lines) + "\n"

    def status(self) -> dict[str, Any]:
        tasks = self.all_tasks()
        by_state = {state: 0 for state in STATES}
        for task in tasks:
            by_state[task.state] += 1
        return {
            "total": len(tasks),
            "by_state": by_state,
            "eligible": len(self.eligible_tasks()),
            "lint_errors": len(self.lint()),
        }
