from pathlib import Path

import pytest

from agent_board.board import Board
from agent_board.errors import TaskNotEligible
from agent_board.task import write_task


def test_create_claim_submit_accept(tmp_path: Path):
    board = Board(tmp_path)
    board.init()
    board.create("TASK-1", "First task", priority="high")

    task = board.next_task()
    assert task is not None
    assert task.id == "TASK-1"

    claimed = board.claim("TASK-1", "agent-1")
    assert claimed.state == "wip"

    submitted = board.submit("TASK-1", "agent-1")
    assert submitted.state == "review"

    accepted = board.accept("TASK-1", "reviewer-1")
    assert accepted.state == "done"
    assert board.lint() == []


def test_dependencies_block_claim(tmp_path: Path):
    board = Board(tmp_path)
    board.init()
    board.create("TASK-1", "Dependency")
    task2 = board.create("TASK-2", "Dependent")
    task2.meta["depends_on"] = ["TASK-1"]
    write_task(task2)

    with pytest.raises(TaskNotEligible):
        board.claim("TASK-2", "agent-1")

    board.claim("TASK-1", "agent-1")
    board.submit("TASK-1", "agent-1")
    board.accept("TASK-1", "reviewer-1")

    claimed = board.claim("TASK-2", "agent-1")
    assert claimed.state == "wip"


def test_split_parent_waits_then_returns_to_todo(tmp_path: Path):
    board = Board(tmp_path)
    board.init()
    board.create("TASK-1", "Parent")
    board.claim("TASK-1", "agent-1")
    board.split(
        "TASK-1",
        "agent-1",
        [
            {"id": "TASK-1-A", "title": "Child A"},
            {"id": "TASK-1-B", "title": "Child B", "depends_on": ["TASK-1-A"]},
        ],
    )

    assert board.get("TASK-1").state == "waiting"
    board.claim("TASK-1-A", "agent-2")
    board.submit("TASK-1-A", "agent-2")
    board.accept("TASK-1-A", "reviewer")

    board.claim("TASK-1-B", "agent-2")
    board.submit("TASK-1-B", "agent-2")
    board.accept("TASK-1-B", "reviewer")

    assert board.get("TASK-1").state == "todo"


def test_lint_missing_dependency(tmp_path: Path):
    board = Board(tmp_path)
    board.init()
    task = board.create("TASK-1", "Broken")
    task.meta["depends_on"] = ["DOES-NOT-EXIST"]
    write_task(task)
    errors = board.lint()
    assert any("missing dependency" in error for error in errors)

from agent_board.task import parse_task


def test_wip_limit_per_agent_blocks_second_claim(tmp_path: Path):
    board = Board(tmp_path)
    board.init()
    board.create("TASK-1", "First")
    board.create("TASK-2", "Second")

    board.claim("TASK-1", "agent-1")
    with pytest.raises(TaskNotEligible):
        board.claim("TASK-2", "agent-1")

    board.claim("TASK-2", "agent-2")


def test_auto_affected_area_conflict(tmp_path: Path):
    board = Board(tmp_path)
    board.init()
    t1 = board.create("TASK-1", "Auth change")
    t1.meta["affected_areas"] = ["src/auth/"]
    write_task(t1)
    t2 = board.create("TASK-2", "Auth nested change")
    t2.meta["affected_areas"] = ["src/auth/tokens/"]
    write_task(t2)

    board.claim("TASK-1", "agent-1")
    with pytest.raises(TaskNotEligible):
        board.claim("TASK-2", "agent-2")


def test_record_verification_pass_and_fail(tmp_path: Path):
    board = Board(tmp_path)
    board.init()
    task = board.create("TASK-1", "Verify")
    task.meta["verification"] = ["python -c 'print(123)'"]
    write_task(task)

    board.claim("TASK-1", "agent-1")
    verified = board.record_verification("TASK-1", "agent-1")
    assert verified.meta["verification_status"] == "passed"
    assert verified.meta["verification_results"][0]["exit_code"] == 0

    failed = board.record_verification("TASK-1", "agent-1", commands=["python -c 'raise SystemExit(7)'"])
    assert failed.meta["verification_status"] == "failed"
    assert failed.meta["verification_results"][0]["exit_code"] == 7


def test_append_note_and_status(tmp_path: Path):
    board = Board(tmp_path)
    board.init()
    board.create("TASK-1", "Note target")
    task = board.append_note("TASK-1", "agent-1", "Implementation decision recorded.")
    assert "Implementation decision recorded." in task.body
    status = board.status()
    assert status["total"] == 1
    assert status["by_state"]["todo"] == 1


def test_claim_next_and_context(tmp_path: Path):
    board = Board(tmp_path)
    board.init()
    board.create("TASK-1", "First")
    claimed = board.claim_next("agent-1")
    assert claimed is not None
    assert claimed.id == "TASK-1"
    context = board.task_context("TASK-1")
    assert "Context for TASK-1" in context
    assert "## Task card" in context


def test_agent_loop_command(tmp_path: Path):
    from agent_board.cli import main

    board = Board(tmp_path)
    board.init()
    task = board.create("TASK-1", "Loop")
    task.meta["verification"] = ["python -c 'print(456)'"]
    write_task(task)

    rc = main([
        "--root", str(tmp_path),
        "agent-loop",
        "--agent", "agent-1",
        "--command", "python -c 'print(\"worked {task}\")'",
        "--verify",
        "--submit",
    ])
    assert rc == 0
    assert board.get("TASK-1").state == "review"
    assert "worked TASK-1" in board.get("TASK-1").body


def _init_git_repo(root: Path):
    import subprocess
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True, text=True)
    subprocess.run(["git", "config", "user.name", "tester"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.email", "tester@example.invalid"], cwd=root, check=True)
    (root / "src").mkdir()
    (root / "src" / "app.py").write_text("print('base')\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=root, check=True)
    subprocess.run(["git", "commit", "-m", "initial"], cwd=root, check=True, capture_output=True, text=True)


def test_git_start_guard_and_commit(tmp_path: Path):
    board = Board(tmp_path)
    board.init()
    _init_git_repo(tmp_path)
    task = board.create("TASK-GIT", "Git task")
    task.meta["affected_areas"] = ["src/"]
    write_task(task)
    board.claim("TASK-GIT", "agent-1")

    started = board.git_start("TASK-GIT", "agent-1")
    workspace = started.meta["workspace"]
    assert workspace["branch"] == "agent/agent-1/TASK-GIT"
    wt = tmp_path / workspace["worktree"]
    (wt / "src" / "app.py").write_text("print('changed')\n", encoding="utf-8")

    report = board.git_guard("TASK-GIT")
    assert report["violations"] == []
    assert report["changed_files"] == ["src/app.py"]

    committed = board.git_commit("TASK-GIT", "agent-1")
    assert committed.meta["workspace"]["last_commit"]


def test_git_guard_rejects_out_of_scope_change(tmp_path: Path):
    board = Board(tmp_path)
    board.init()
    _init_git_repo(tmp_path)
    task = board.create("TASK-GUARD", "Guard task")
    task.meta["affected_areas"] = ["src/auth/"]
    write_task(task)
    board.claim("TASK-GUARD", "agent-1")
    started = board.git_start("TASK-GUARD", "agent-1")
    wt = tmp_path / started.meta["workspace"]["worktree"]
    (wt / "src" / "app.py").write_text("print('outside')\n", encoding="utf-8")

    report = board.git_guard("TASK-GUARD")
    assert report["violations"] == ["src/app.py"]


def test_validate_doctor_repair_and_backup(tmp_path: Path):
    board = Board(tmp_path)
    board.init()
    task = board.create("TASK-1", "Health")
    assert board.validate_card_by_id("TASK-1") == []
    backup = board.backup_board("test")
    assert backup.exists()

    lock_path = board.locks_dir / "OLD.lock"
    lock_path.write_text('{"created_at":"2000-01-01T00:00:00Z"}', encoding="utf-8")
    report = board.doctor(stale_lock_minutes=1)
    assert not report["ok"]
    assert any("OLD.lock" in item for item in report["stale_locks"])

    result = board.repair(stale_lock_minutes=1)
    assert any("remove stale lock" in action for action in result["actions"])
    assert not lock_path.exists()


def test_dry_run_claim_does_not_move_task(tmp_path: Path):
    from agent_board.cli import main

    board = Board(tmp_path)
    board.init()
    board.create("TASK-DRY", "Dry run")
    rc = main(["--root", str(tmp_path), "claim", "TASK-DRY", "--agent", "agent-1", "--dry-run"])
    assert rc == 0
    assert board.get("TASK-DRY").state == "todo"


def test_validate_card_detects_bad_schema(tmp_path: Path):
    board = Board(tmp_path)
    board.init()
    task = board.create("TASK-BAD", "Bad")
    task.meta["depends_on"] = "TASK-X"
    write_task(task)
    errors = board.validate_card_by_id("TASK-BAD")
    assert any("depends_on must be a list" in error for error in errors)


def test_templates_schema_and_quality(tmp_path: Path):
    board = Board(tmp_path)
    board.init()
    assert "bugfix" in board.template_names()
    assert board.card_schema()["title"] == "Agent Kanban Task Card"
    task = board.create_from_template(
        "TASK-TPL",
        "Fix token refresh",
        template="bugfix",
        variables={
            "symptom": "Token refresh fails after expiry.",
            "reproduction": "1. Login\n2. Wait for expiry\n3. Refresh token",
            "specification": "Refresh should return a new valid token.",
            "acceptance": "- [ ] Expired refresh tokens are rejected.\n- [ ] Valid refresh tokens are rotated.",
            "regression_test": "- [ ] Regression test covers token rotation.",
        },
        affected_areas=["src/auth/", "tests/auth/"],
        verification=["pytest tests/auth"],
    )
    assert task.meta["template"] == "bugfix"
    assert "Token refresh fails" in task.body
    report = board.card_quality_by_id("TASK-TPL")
    assert report["score"] >= 70


def test_cli_create_from_template_and_schema(tmp_path: Path, capsys):
    from agent_board.cli import main

    board = Board(tmp_path)
    board.init()
    rc = main([
        "--root", str(tmp_path),
        "create-from-template", "TASK-DOC", "Document install",
        "--template", "docs",
        "--var", "context=Users need install instructions.",
        "--affected-area", "README.md",
        "--verification", "python -c 'print(1)'",
    ])
    assert rc == 0
    assert board.get("TASK-DOC").meta["template"] == "docs"

    rc = main(["--root", str(tmp_path), "schema"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "Agent Kanban Task Card" in out


def test_human_review_flow_approve(tmp_path: Path):
    board = Board(tmp_path)
    board.init()
    board.create("TASK-REV", "Review me")
    board.claim("TASK-REV", "agent-1")
    board.submit("TASK-REV", "agent-1")

    started = board.review_start("TASK-REV", "human-1")
    assert started.meta["reviewer"] == "human-1"
    commented = board.review_comment("TASK-REV", "human-1", "Looks good.", severity="info")
    assert commented.meta["review_comments"][0]["text"] == "Looks good."
    checklist = board.review_checklist("TASK-REV")
    assert "Required checks" in checklist

    approved = board.review_approve("TASK-REV", "human-1")
    assert approved.state == "done"
    assert approved.meta["review_status"] == "approved"


def test_human_review_request_changes(tmp_path: Path):
    board = Board(tmp_path)
    board.init()
    board.create("TASK-CHANGES", "Needs review")
    board.claim("TASK-CHANGES", "agent-1")
    board.submit("TASK-CHANGES", "agent-1")

    changed = board.review_request_changes("TASK-CHANGES", "human-1", "Add a regression test.")
    assert changed.state == "wip"
    assert changed.meta["review_status"] == "rejected"
    assert "Add a regression test" in changed.body


def test_cli_review_queue_and_checklist(tmp_path: Path, capsys):
    from agent_board.cli import main

    board = Board(tmp_path)
    board.init()
    board.create("TASK-CLI-REV", "Review by CLI")
    board.claim("TASK-CLI-REV", "agent-1")
    board.submit("TASK-CLI-REV", "agent-1")

    rc = main(["--root", str(tmp_path), "review-queue"])
    assert rc == 0
    assert "TASK-CLI-REV" in capsys.readouterr().out

    rc = main(["--root", str(tmp_path), "review-start", "TASK-CLI-REV", "--reviewer", "human-1"])
    assert rc == 0
    rc = main(["--root", str(tmp_path), "review-checklist", "TASK-CLI-REV"])
    assert rc == 0
    assert "Review checklist" in capsys.readouterr().out


def test_simulator_scenario_and_metrics(tmp_path):
    from agent_board.board import Board
    from agent_board.simulator import MultiAgentSimulator, board_metrics, create_demo_scenario

    board = Board(tmp_path)
    created = create_demo_scenario(board, tasks=6)
    assert len(created) == 6

    simulator = MultiAgentSimulator(board, MultiAgentSimulator.default_agents(4), seed=3)
    report = simulator.run(steps=40)
    assert report["actions"].get("claim", 0) >= 1
    assert report["status"]["total"] == 6

    metrics = board_metrics(board)
    assert metrics["total_tasks"] == 6
    assert "created" in metrics["event_counts"]


def test_simulator_cli(tmp_path):
    from agent_board.cli import main

    assert main(["--root", str(tmp_path), "init"]) == 0
    assert main(["--root", str(tmp_path), "sim-init", "--tasks", "4"]) == 0
    assert main(["--root", str(tmp_path), "simulate", "--agents", "3", "--steps", "20", "--seed", "2"]) == 0
    assert main(["--root", str(tmp_path), "metrics"]) == 0
    assert main(["--root", str(tmp_path), "events", "--limit", "5"]) == 0


def test_github_issue_preview_and_links(tmp_path: Path):
    board = Board(tmp_path)
    board.init()
    task = board.create("TASK-GH", "Expose GitHub integration")
    task.meta["affected_areas"] = ["agent_board/github.py"]
    task.meta["verification"] = ["pytest"]
    write_task(task)

    preview = board.github_issue_preview("TASK-GH")
    assert "[TASK-GH] Expose GitHub integration" == preview["title"]
    assert "agent-kanban-task: TASK-GH" in preview["body"]
    assert "agent-kanban" in preview["labels"]

    linked = board.github_link_issue("TASK-GH", "https://github.com/example/repo/issues/123")
    assert linked.meta["github"]["issue"]["number"] == 123

    linked = board.github_link_pr("TASK-GH", "#456")
    assert linked.meta["github"]["pull_request"]["number"] == 456
    status = board.github_status("TASK-GH")
    assert status["github"]["issue"]["number"] == 123
    assert status["github"]["pull_request"]["number"] == 456


def test_github_cli_previews_and_dry_run(tmp_path: Path, capsys):
    from agent_board.cli import main

    board = Board(tmp_path)
    board.init()
    board.create("TASK-GH-CLI", "CLI GitHub preview")

    rc = main(["--root", str(tmp_path), "github-issue-preview", "TASK-GH-CLI"])
    assert rc == 0
    assert "agent-kanban-task: TASK-GH-CLI" in capsys.readouterr().out

    rc = main(["--root", str(tmp_path), "github-issue-create", "TASK-GH-CLI", "--dry-run", "--label", "test"])
    assert rc == 0
    assert '"dry_run": true' in capsys.readouterr().out

    rc = main(["--root", str(tmp_path), "github-pr-preview", "TASK-GH-CLI", "--draft"])
    assert rc == 0
    assert "Agent Kanban task" in capsys.readouterr().out


def test_version_and_migration_metadata(tmp_path: Path):
    board = Board(tmp_path)
    board.init()
    task = board.create("TASK-MIG", "Migration target")
    from agent_board.version import __version__
    assert board.version_info()["tool_version"] == __version__
    assert task.meta["schema_version"] == 1

    # Simulate an older pre-v1 card/config by removing version metadata.
    data = task.meta
    data.pop("schema_version", None)
    write_task(task)
    config = board.config_path.read_text(encoding="utf-8")
    config = "\n".join(line for line in config.splitlines() if not line.startswith(("board_schema_version:", "protocol_version:", "tool_version:"))) + "\n"
    board.config_path.write_text(config, encoding="utf-8")

    planned = board.migrate(dry_run=True)
    assert planned["changed"] is False
    assert any("schema_version=1" in action for action in planned["actions"])

    result = board.migrate()
    assert result["changed"] is True
    assert result["backup"]
    assert board.get("TASK-MIG").meta["schema_version"] == 1
    assert board.config().board_schema_version == 1
    assert board.config().protocol_version == "1.0"


def test_cli_version_and_migrate(tmp_path: Path, capsys):
    from agent_board.cli import main

    assert main(["--root", str(tmp_path), "init"]) == 0
    assert main(["--root", str(tmp_path), "version"]) == 0
    from agent_board.version import __version__
    assert f"agent-kanban {__version__}" in capsys.readouterr().out
    assert main(["--root", str(tmp_path), "migrate", "--dry-run"]) == 0
    assert "Board already" in capsys.readouterr().out


def test_skill_install_check_and_instructions(tmp_path: Path, capsys):
    from agent_board.cli import main

    assert main(["--root", str(tmp_path), "skill", "install"]) == 0
    installed = tmp_path / ".agents" / "skills" / "agent-kanban" / "SKILL.md"
    assert installed.exists()
    assert "Agent Kanban" in installed.read_text(encoding="utf-8")

    assert main(["--root", str(tmp_path), "skill", "check"]) == 0
    assert "Skill OK" in capsys.readouterr().out

    assert main(["--root", str(tmp_path), "agent-instructions", "--agent", "agent-42", "--capability", "backend"]) == 0
    out = capsys.readouterr().out
    assert "agent-42" in out
    assert "boardctl claim-next --agent agent-42 --capability backend" in out


def test_skill_check_detects_drift(tmp_path: Path):
    from agent_board.skill import check_skill, install_skill
    from agent_board.errors import BoardError

    path = install_skill(tmp_path)
    assert check_skill(tmp_path).matches_packaged is True
    path.write_text("modified", encoding="utf-8")
    assert check_skill(tmp_path).matches_packaged is False
    try:
        install_skill(tmp_path)
    except BoardError as exc:
        assert "--force" in str(exc)
    else:
        raise AssertionError("Expected BoardError for modified installed skill")
    install_skill(tmp_path, force=True)
    assert check_skill(tmp_path).matches_packaged is True


def test_init_with_skill_and_profile_instructions(tmp_path: Path, capsys):
    from agent_board.cli import main

    assert main(["--root", str(tmp_path), "init", "--with-skill"]) == 0
    assert (tmp_path / ".agents" / "skills" / "agent-kanban" / "SKILL.md").exists()

    rc = main([
        "--root", str(tmp_path),
        "agent-instructions",
        "--agent", "agent-77",
        "--profile", "codex",
        "--capability", "backend",
        "--with-git",
    ])
    assert rc == 0
    out = capsys.readouterr().out
    assert "Agent profile: codex" in out
    assert "boardctl git-start <TASK-ID> --agent agent-77" in out
    assert "boardctl claim-next --agent agent-77 --capability backend" in out


def test_demo_init_creates_scaffold_tasks_and_skill(tmp_path: Path):
    from agent_board.cli import main
    from agent_board.board import Board

    assert main(["--root", str(tmp_path), "demo-init", "--tasks", "3"]) == 0
    assert (tmp_path / "src" / "demo_app" / "__init__.py").exists()
    assert (tmp_path / "tests" / "test_demo_app.py").exists()
    assert (tmp_path / ".agents" / "skills" / "agent-kanban" / "SKILL.md").exists()
    board = Board(tmp_path)
    assert len(board.all_tasks()) == 3
    assert board.status()["eligible"] >= 1



def test_observability_report_dashboard_and_exports(tmp_path: Path):
    from agent_board.cli import main
    from agent_board.reporting import observability_report, task_csv, event_csv

    board = Board(tmp_path)
    board.init()
    board.create("TASK-OBS", "Observe me", verification=["python -c 'print(1)'"])
    board.claim("TASK-OBS", "agent-1")
    board.record_verification("TASK-OBS", "agent-1")
    board.submit("TASK-OBS", "agent-1")

    report = observability_report(board)
    assert report["summary"]["total_tasks"] == 1
    assert report["summary"]["review_tasks"] == 1
    assert "TASK-OBS" in task_csv(board)
    assert "claimed" in event_csv(board)

    assert main(["--root", str(tmp_path), "report"]) == 0
    assert (tmp_path / ".agent-board" / "reports" / "observability.json").exists()
    assert main(["--root", str(tmp_path), "dashboard"]) == 0
    dashboard = tmp_path / ".agent-board" / "reports" / "dashboard.html"
    assert dashboard.exists()
    assert "Agent Kanban Dashboard" in dashboard.read_text(encoding="utf-8")
    assert main(["--root", str(tmp_path), "export", "tasks"]) == 0
    assert "TASK-OBS" in (tmp_path / ".agent-board" / "reports" / "tasks.csv").read_text(encoding="utf-8")
    assert main(["--root", str(tmp_path), "export", "events"]) == 0
    assert "claimed" in (tmp_path / ".agent-board" / "reports" / "events.csv").read_text(encoding="utf-8")


def test_cli_help_discovery_commands(capsys):
    from agent_board.cli import main

    assert main(["commands"]) == 0
    out = capsys.readouterr().out
    assert "Getting started" in out
    assert "Agent work loop" in out
    assert "claim-next" in out
    assert "Health and observability" in out

    assert main(["help", "claim-next"]) == 0
    out = capsys.readouterr().out
    assert "Atomically claim the next eligible task" in out
    assert "boardctl claim-next --agent agent-01" in out

    assert main(["help", "observability"]) == 0
    out = capsys.readouterr().out
    assert "boardctl dashboard" in out


def test_sqlite_coordination_init_status_and_event_mirror(tmp_path: Path):
    board = Board(tmp_path)
    board.init()
    result = board.coordination_init()
    assert result["backend"] == "sqlite"
    assert (tmp_path / ".agent-board" / "coordination.sqlite3").exists()

    board.create("TASK-COORD", "Coordination task")
    board.claim("TASK-COORD", "agent-1")
    status = board.coordination_status()
    assert status["enabled"] is True
    assert status["events"] >= 2
    assert status["locks"] == 0


def test_cli_coordination_commands(tmp_path: Path):
    from agent_board.cli import main

    assert main(["--root", str(tmp_path), "init"]) == 0
    assert main(["--root", str(tmp_path), "coordination", "init"]) == 0
    assert main(["--root", str(tmp_path), "coordination", "status"]) == 0
    assert main(["--root", str(tmp_path), "coordination", "cleanup"]) == 0


def test_orchestration_plan_start_status_and_stop(tmp_path: Path, capsys):
    from agent_board.cli import main

    board = Board(tmp_path)
    board.init()
    task = board.create("TASK-ORCH", "Run by orchestration")
    task.meta["verification"] = ["python -c 'print(1)'"]
    write_task(task)

    rc = main(["--root", str(tmp_path), "orchestrate", "plan", "--agents", "2", "--command", "python -c 'print(\"worker {agent} {task}\")'"])
    assert rc == 0
    assert "orchestration plan" in capsys.readouterr().out.lower()

    rc = main([
        "--root", str(tmp_path),
        "orchestrate", "start",
        "--agents", "1",
        "--iterations", "1",
        "--run-id", "run-test",
        "--command", "python -c 'print(\"worker {agent} {task}\")'",
        "--verify",
        "--submit",
    ])
    assert rc == 0
    assert board.get("TASK-ORCH").state == "review"
    assert (tmp_path / ".agent-board" / "runs" / "run-test.json").exists()

    rc = main(["--root", str(tmp_path), "orchestrate", "status", "run-test"])
    assert rc == 0
    assert "run-test" in capsys.readouterr().out

    rc = main(["--root", str(tmp_path), "orchestrate", "stop", "run-test"])
    assert rc == 0
    assert (tmp_path / ".agent-board" / "runs" / "run-test.stop").exists()


def test_orchestration_dry_run_json(tmp_path: Path, capsys):
    from agent_board.cli import main

    board = Board(tmp_path)
    board.init()
    rc = main([
        "--root", str(tmp_path), "--json",
        "orchestrate", "start",
        "--agents", "2",
        "--run-id", "planned",
        "--dry-run",
        "--command", "python -c 'print(1)'",
    ])
    assert rc == 0
    out = capsys.readouterr().out
    assert '"run_id": "planned"' in out
    assert '"status": "planned"' in out



def test_policy_gates_block_submit_when_configured(tmp_path: Path):
    from agent_board.task import write_task

    board = Board(tmp_path)
    board.init()
    cfg = board.config_path.read_text(encoding="utf-8")
    cfg = cfg.replace("require_verification_on_submit: false", "require_verification_on_submit: true")
    cfg = cfg.replace("require_affected_areas_on_submit: false", "require_affected_areas_on_submit: true")
    cfg = cfg.replace("min_quality_score_on_submit: 0", "min_quality_score_on_submit: 70")
    board.config_path.write_text(cfg, encoding="utf-8")

    task = board.create("TASK-POLICY", "Policy gated task")
    task.meta["verification"] = ["python -c 'print(1)'"]
    task.body = "## Context\n\nThis is a complete enough task description for policy quality scoring.\n\n## Acceptance criteria\n\n- [ ] The task passes verification.\n- [ ] The task declares scope.\n"
    write_task(task)
    board.claim("TASK-POLICY", "agent-1")

    report = board.policy_report("TASK-POLICY", action="submit")
    assert report["allowed"] is False
    assert any(c["name"] == "verification_on_submit" for c in report["blocking"])

    with pytest.raises(Exception):
        board.submit("TASK-POLICY", "agent-1")

    task = board.get("TASK-POLICY")
    task.meta["affected_areas"] = ["src/"]
    write_task(task)
    board.record_verification("TASK-POLICY", "agent-1")
    assert board.policy_report("TASK-POLICY", action="submit")["allowed"] is True
    assert board.submit("TASK-POLICY", "agent-1").state == "review"


def test_cli_policy_show_and_check(tmp_path: Path, capsys):
    from agent_board.cli import main

    board = Board(tmp_path)
    board.init()
    board.create("TASK-POLICY-CLI", "Policy CLI")

    assert main(["--root", str(tmp_path), "policy", "show"]) == 0
    assert "Policy gates" in capsys.readouterr().out

    assert main(["--root", str(tmp_path), "policy", "check", "TASK-POLICY-CLI", "--action", "submit"]) == 0
    out = capsys.readouterr().out
    assert "Policy check for TASK-POLICY-CLI" in out

    cfg = board.config_path.read_text(encoding="utf-8").replace("require_affected_areas_on_submit: false", "require_affected_areas_on_submit: true")
    board.config_path.write_text(cfg, encoding="utf-8")
    assert main(["--root", str(tmp_path), "policy", "check", "TASK-POLICY-CLI", "--action", "submit"]) == 1
    assert "FAIL affected_areas_on_submit" in capsys.readouterr().out


def test_audit_governance_and_task_bundle(tmp_path: Path):
    from agent_board.audit import governance_report, render_task_audit_markdown, task_audit

    board = Board(tmp_path)
    board.init()
    task = board.create("TASK-AUDIT-1", "Auditable task", affected_areas=["src/"], verification=["python -c 'print(1)'"])
    board.claim(task.id, "agent-1")
    board.record_verification(task.id, "agent-1")
    board.submit(task.id, "agent-1")
    board.review_approve(task.id, "reviewer-1", note="Looks good")

    report = governance_report(board)
    assert report["summary"]["total_tasks"] == 1
    assert report["summary"]["events"] >= 4
    assert report["states"].get("done") == 1

    bundle = task_audit(board, "TASK-AUDIT-1")
    assert bundle["task"]["state"] == "done"
    assert bundle["verification"]["status"] == "passed"
    assert bundle["review"]["reviewer"] == "reviewer-1"
    markdown = render_task_audit_markdown(bundle)
    assert "# Task audit — TASK-AUDIT-1" in markdown
    assert "## Events" in markdown


def test_audit_cli_exports(tmp_path: Path):
    from agent_board.cli import main

    board = Board(tmp_path)
    board.init()
    board.create("TASK-AUDIT-2", "CLI audit", affected_areas=["docs/"], verification=["python -c 'print(1)'"])
    board.claim("TASK-AUDIT-2", "agent-1")
    board.record_verification("TASK-AUDIT-2", "agent-1")
    board.submit("TASK-AUDIT-2", "agent-1")

    assert main(["--root", str(tmp_path), "audit", "governance"]) == 0
    assert (tmp_path / ".agent-board" / "reports" / "governance.json").exists()
    assert main(["--root", str(tmp_path), "audit", "export", "TASK-AUDIT-2", "--format", "md"]) == 0
    audit_path = tmp_path / ".agent-board" / "reports" / "audits" / "TASK-AUDIT-2.md"
    assert audit_path.exists()
    assert "Task audit" in audit_path.read_text(encoding="utf-8")


def test_readiness_report_and_adoption_kit(tmp_path: Path):
    from agent_board.readiness import readiness_report, write_adoption_kit

    board = Board(tmp_path)
    board.init()
    board.create(
        "TASK-READY-1",
        "Ready task",
        affected_areas=["src/"],
        verification=["python -c 'print(1)'"],
    )
    report = readiness_report(board, agent="agent-1", capabilities=[])
    assert report["summary"]["tasks"] == 1
    assert any(rule["name"] == "skill_installed" for rule in report["rules"])

    kit = write_adoption_kit(board)
    assert (kit / "README.md").exists()
    assert (kit / "recommended-config.yml").exists()


def test_readiness_cli(tmp_path: Path, capsys):
    from agent_board.cli import main

    board = Board(tmp_path)
    board.init()
    board.create("TASK-READY-CLI", "CLI readiness", affected_areas=["src/"], verification=["python -c 'print(1)'"])

    code = main(["--root", str(tmp_path), "readiness", "check"])
    assert code in {0, 1}
    assert "score" in capsys.readouterr().out

    code = main(["--root", str(tmp_path), "readiness", "export", "--format", "md"])
    assert code in {0, 1}
    assert (tmp_path / ".agent-board" / "reports" / "readiness.md").exists()

    assert main(["--root", str(tmp_path), "adoption-kit"]) == 0
    assert (tmp_path / ".agent-board" / "reports" / "adoption-kit" / "first-run-checklist.md").exists()


def test_runbook_checklist_cli(tmp_path):
    from agent_board.cli import main
    assert main(["--root", str(tmp_path), "init"]) == 0
    assert main(["--root", str(tmp_path), "runbook", "checklist", "--phase", "preflight"]) == 0


def test_runbook_generate_writes_file(tmp_path):
    from agent_board.cli import main
    assert main(["--root", str(tmp_path), "init"]) == 0
    assert main(["--root", str(tmp_path), "runbook", "generate"]) == 0
    assert (tmp_path / ".agent-board" / "reports" / "runbook.md").exists()


def test_depends_command_adds_removes_and_validates_cycles(tmp_path: Path, capsys):
    from agent_board.cli import main

    board = Board(tmp_path)
    board.init()
    board.create("TASK-0001", "Dependency")
    board.create("TASK-0002", "Second dependency")
    board.create("TASK-0003", "Dependent")

    rc = main(["--root", str(tmp_path), "depends", "TASK-0003", "--depends-on", "TASK-0001"])
    assert rc == 0
    assert board.get("TASK-0003").depends_on == ["TASK-0001"]
    assert "Updated: TASK-0003" in capsys.readouterr().out

    rc = main(["--root", str(tmp_path), "depends", "TASK-0003", "--set", "TASK-0001", "--set", "TASK-0002", "--dry-run"])
    assert rc == 0
    assert board.get("TASK-0003").depends_on == ["TASK-0001"]
    assert "Would update" in capsys.readouterr().out

    rc = main(["--root", str(tmp_path), "depends", "TASK-0003", "--remove", "TASK-0001"])
    assert rc == 0
    assert board.get("TASK-0003").depends_on == []

    rc = main(["--root", str(tmp_path), "depends", "TASK-0003", "--depends-on", "TASK-0001"])
    assert rc == 0
    rc = main(["--root", str(tmp_path), "depends", "TASK-0001", "--depends-on", "TASK-0003"])
    assert rc == 2
    assert board.get("TASK-0001").depends_on == []


def test_depends_report_lists_dependents(tmp_path: Path, capsys):
    from agent_board.cli import main

    board = Board(tmp_path)
    board.init()
    board.create("TASK-1", "Base")
    board.create("TASK-2", "Dependent", depends_on=["TASK-1"])

    rc = main(["--root", str(tmp_path), "depends", "TASK-1"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "Dependencies for TASK-1" in out
    assert "dependents:" in out
    assert "TASK-2" in out
