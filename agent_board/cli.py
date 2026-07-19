from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
import yaml

from .board import Board, STATES
from .errors import BoardError
from .simulator import MultiAgentSimulator, board_metrics, create_demo_scenario
from .reporting import observability_report, write_dashboard, write_export, write_report
from .skill import DEFAULT_SKILL_TARGET, SUPPORTED_AGENT_PROFILES, agent_instructions, check_skill, install_skill, packaged_skill_text
from .orchestration import list_runs, render_plan, request_stop, resume_run, run_local, worker_specs
from .audit import governance_report, task_audit, write_governance_report, write_task_audit
from .readiness import readiness_report, render_readiness_markdown, write_adoption_kit, write_readiness_report
from .runbook import PHASES as RUNBOOK_PHASES, render_checklist, render_runbook, runbook_payload, write_runbook


class BoardctlHelpFormatter(argparse.RawTextHelpFormatter):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("max_help_position", 34)
        kwargs.setdefault("width", 100)
        super().__init__(*args, **kwargs)


COMMAND_GROUPS: dict[str, list[tuple[str, str]]] = {
    "Getting started": [
        ("init", "Initialise .agent-board, optionally with the packaged skill"),
        ("demo-init", "Create a small demo project and sample tasks"),
        ("skill", "Install, print, or check the packaged coding-agent skill"),
        ("agent-instructions", "Print instructions ready to paste into a coding agent"),
        ("version", "Show tool, protocol, and board schema versions"),
        ("migrate", "Upgrade an existing board to the stable protocol"),
    ],
    "Task authoring": [
        ("create", "Create a task card"),
        ("create-from-template", "Create a task from a structured template"),
        ("templates", "List or inspect available task templates"),
        ("schema", "Print the task-card JSON Schema"),
        ("quality", "Score a task card for agent readiness"),
        ("split", "Split a WIP task into subtasks"),
        ("depends", "Show or update task dependencies"),
        ("note", "Append an auditable note to a task"),
    ],
    "Agent work loop": [
        ("list", "List tasks, with optional state/eligibility filters"),
        ("next", "Show the next eligible task"),
        ("claim", "Claim a specific eligible task"),
        ("claim-next", "Atomically claim the next eligible task"),
        ("heartbeat", "Extend a task lease"),
        ("context", "Print a task context bundle for an agent"),
        ("verify", "Run and record verification commands"),
        ("submit", "Submit a WIP task for review"),
        ("release", "Release a WIP task back to todo"),
        ("block", "Move a task to blocked"),
        ("unblock", "Move a blocked task back to todo"),
        ("fail", "Move a task to failed"),
        ("agent-loop", "Claim one task, run a command, verify, and optionally submit"),
    ],
    "Human review": [
        ("review-queue", "List tasks waiting for review"),
        ("review-start", "Assign/start review of a task"),
        ("review-checklist", "Print a reviewer checklist"),
        ("review-comment", "Add a structured review comment"),
        ("review-request-changes", "Reject with a structured change request"),
        ("review-approve", "Approve a reviewed task and move it to done"),
        ("accept", "Accept a task in review"),
        ("reject", "Reject a task in review"),
    ],
    "Git and GitHub": [
        ("git-start", "Create/reuse a branch and optional worktree"),
        ("git-status", "Show Git workspace status for a task"),
        ("git-guard", "Reject diffs outside affected_areas"),
        ("git-commit", "Commit task changes in its Git workspace"),
        ("github-issue-preview", "Preview the GitHub issue body for a task"),
        ("github-issue-create", "Create a GitHub issue with gh"),
        ("github-issue-link", "Link an existing GitHub issue"),
        ("github-issue-import", "Import a GitHub issue as a task"),
        ("github-pr-preview", "Preview the GitHub PR body"),
        ("github-pr-create", "Create a GitHub PR with gh"),
        ("github-pr-link", "Link an existing GitHub PR"),
        ("github-status", "Show recorded GitHub links"),
    ],
    "Shared coordination": [
        ("coordination", "Enable/status/cleanup SQLite-backed coordination"),
        ("orchestrate", "Plan, start, stop, resume, and inspect local multi-agent runs"),
    ],
    "Policy and safety": [
        ("policy", "Inspect and evaluate configurable safety gates"),
        ("git-guard", "Reject diffs outside affected_areas"),
        ("quality", "Score a task card for agent readiness"),
        ("validate-card", "Validate one task card schema"),
    ],
    "Audit and governance": [
        ("audit", "Create task audit bundles and governance reports"),
        ("readiness", "Check whether a board is ready for agent execution"),
        ("runbook", "Generate operational runbooks and checklists"),
        ("adoption-kit", "Write a small adoption bundle for new repositories"),
        ("policy", "Inspect and evaluate configurable safety gates"),
        ("events", "Print recent board events"),
    ],
    "Health and observability": [
        ("status", "Print board status"),
        ("show", "Print one task card"),
        ("lint", "Check board invariants"),
        ("doctor", "Diagnose board health and recovery actions"),
        ("repair", "Apply safe board repairs"),
        ("backup", "Create a timestamped board snapshot"),
        ("validate-card", "Validate one task card schema"),
        ("reconcile", "Recover expired leases and unblock parents"),
        ("render", "Render .agent-board/board.md"),
        ("graph", "Print a Mermaid dependency graph"),
        ("metrics", "Print board metrics"),
        ("events", "Print recent board events"),
        ("report", "Write an observability JSON report"),
        ("dashboard", "Write a static HTML dashboard"),
        ("export", "Export board data as CSV"),
    ],
    "Simulation": [
        ("sim-init", "Create a deterministic simulator scenario"),
        ("simulate", "Run a local multi-agent simulation"),
    ],
}

COMMAND_INDEX = {name: desc for group in COMMAND_GROUPS.values() for name, desc in group}

TOP_LEVEL_EXAMPLES = """
Common workflows:
  boardctl init --with-skill
  boardctl create-from-template TASK-0001 "Add auth tests" --template test --affected-area tests/auth --verification "pytest tests/auth"
  boardctl agent-instructions --agent agent-01 --profile codex --capability backend --with-git
  boardctl claim-next --agent agent-01 --capability backend
  boardctl context TASK-0001
  boardctl verify TASK-0001 --agent agent-01
  boardctl submit TASK-0001 --agent agent-01

Discovery:
  boardctl commands          Show commands grouped by workflow
  boardctl help claim-next   Show examples for a command/topic
  boardctl <command> --help  Show arguments for one command
"""

HELP_TOPICS: dict[str, str] = {
    "init": """Initialise an Agent Kanban board in the current repository.

Examples:
  boardctl init
  boardctl init --with-skill
  boardctl init --with-skill --force-skill
""",
    "create-from-template": """Create a task from one of the built-in templates.

Examples:
  boardctl templates
  boardctl templates bugfix
  boardctl create-from-template TASK-0100 "Fix token refresh" --template bugfix \
    --var "symptom=Refresh tokens are rejected after access-token expiry" \
    --affected-area src/auth/ --affected-area tests/auth/ \
    --verification "pytest tests/auth"
""",
    "depends": """Show or update task dependencies without editing Markdown by hand.

Examples:
  boardctl depends TASK-0003
  boardctl depends TASK-0003 --depends-on TASK-0001
  boardctl depends TASK-0003 --depends-on TASK-0001 --depends-on TASK-0002
  boardctl depends TASK-0003 --remove TASK-0001
  boardctl depends TASK-0003 --set TASK-0001 --set TASK-0002
  boardctl depends TASK-0003 --clear
  boardctl depends TASK-0003 --depends-on TASK-0001 --dry-run

The command validates that dependency tasks exist and that the change does not create
a dependency cycle.
""",
    "claim-next": """Atomically claim the next eligible task for an agent.

A task is eligible when it is in todo, dependencies are done, capability requirements match,
WIP limits allow the claim, and no active task conflicts with its affected areas.

Examples:
  boardctl claim-next --agent agent-01
  boardctl claim-next --agent agent-01 --capability backend --capability security
  boardctl claim-next --agent agent-01 --dry-run
""",
    "agent-loop": """Run one autonomous worker iteration.

The command claims one task, optionally creates a Git workspace, runs your external agent command,
records stdout/stderr as a note, optionally verifies, commits, and submits.

Examples:
  boardctl agent-loop --agent agent-01 --command './run-agent.sh {task} {task_file}'
  boardctl agent-loop --agent agent-01 --capability backend --git-start --git-guard --git-commit \
    --command './run-agent.sh {task} {task_file}' --verify --submit

Placeholders: {task}, {task_file}, {agent}, {root}, {worktree}
""",
    "agent-instructions": """Print instructions ready to paste into a coding agent.

Examples:
  boardctl agent-instructions --agent agent-01
  boardctl agent-instructions --agent agent-01 --profile codex --capability backend --with-git
  boardctl agent-instructions --agent reviewer-01 --profile generic --capability review

Profiles: generic, codex, claude-code, cursor, aider, github-copilot
""",
    "git": """Recommended Git task flow.

Examples:
  boardctl claim-next --agent agent-01 --capability backend
  boardctl git-start TASK-0001 --agent agent-01
  boardctl context TASK-0001
  boardctl git-guard TASK-0001
  boardctl verify TASK-0001 --agent agent-01
  boardctl git-commit TASK-0001 --agent agent-01
  boardctl submit TASK-0001 --agent agent-01
""",
    "review": """Recommended human-review flow.

Examples:
  boardctl review-queue
  boardctl review-start TASK-0001 --reviewer pedro
  boardctl review-checklist TASK-0001
  boardctl review-comment TASK-0001 --reviewer pedro --severity change --text "Add a regression test."
  boardctl review-request-changes TASK-0001 --reviewer pedro --reason "Missing regression test"
  boardctl review-approve TASK-0001 --reviewer pedro
""",
    "observability": """Recommended observability flow after an agent run.

Examples:
  boardctl reconcile
  boardctl doctor
  boardctl report
  boardctl export tasks
  boardctl export events
  boardctl dashboard
""",
    "coordination": """Optional shared coordination for multi-agent runs.

Markdown task cards remain the source of truth. SQLite adds stronger cross-process locks
and a queryable event mirror for agents running in the same repository or shared filesystem.

Examples:
  boardctl coordination init
  boardctl coordination status
  boardctl coordination cleanup --stale-lock-minutes 30
  boardctl doctor
""",
    "orchestration": """Run multiple local agent-loop workers as a named run.

Use this for smoke-testing several agents on one machine or shared filesystem. Each worker
invokes boardctl agent-loop and therefore still uses the normal claim, verification, Git,
and submit protocol.

Examples:
  boardctl orchestrate plan --agents 3 --command './run-agent.sh {task} {task_file}'
  boardctl orchestrate start --agents 3 --iterations 2 --command './run-agent.sh {task} {task_file}' --verify --submit
  boardctl orchestrate status
  boardctl orchestrate stop <RUN-ID>
  boardctl orchestrate resume <RUN-ID>
""",
    "policy": """Inspect policy gates before an agent submits or a reviewer approves work.

Policy gates are configured in .agent-board/config.yml. They are local guardrails, not
a replacement for review. Use them to require verification, affected_areas, git-guard,
or a minimum task quality score before submit.

Examples:
  boardctl policy show
  boardctl policy check TASK-0001 --action submit
  boardctl policy check TASK-0001 --action approve --json

Useful config keys:
  require_verification_on_submit: true
  require_affected_areas_on_submit: true
  require_git_guard_on_submit: true
  min_quality_score_on_submit: 70
  require_no_blocking_comments_on_approve: true
""",
    "audit": """Create governance reports and per-task audit bundles.

Examples:
  boardctl audit governance
  boardctl audit governance --json
  boardctl audit task TASK-0001
  boardctl audit task TASK-0001 --format md
  boardctl audit export TASK-0001 --format md

Outputs are written under .agent-board/reports/ by default.
""",
    "readiness": """Check whether a board is ready for a controlled agent run.

Readiness combines schema/version checks, lint, doctor, installed skill status,
policy configuration, active task quality, affected_areas, and verification coverage.

Examples:
  boardctl readiness check
  boardctl readiness check --strict
  boardctl readiness check --agent agent-01 --capability backend
  boardctl readiness export --format md
""",
    "adoption-kit": """Write a small adoption bundle for teams introducing Agent Kanban.

Examples:
  boardctl adoption-kit
  boardctl adoption-kit --output docs/agent-kanban-adoption
""",
    "runbook": """Generate operational runbooks and phase checklists for agent runs.

Examples:
  boardctl runbook checklist
  boardctl runbook checklist --phase preflight
  boardctl runbook generate
  boardctl runbook generate --format json
  boardctl runbook generate --agent agent-01 --capability backend --strict

The Markdown runbook is written to .agent-board/reports/runbook.md by default.
""",
}


def format_command_catalog() -> str:
    lines = ["boardctl commands", "", "Commands are grouped by workflow. Use `boardctl <command> --help` for arguments.", ""]
    for group, commands in COMMAND_GROUPS.items():
        lines.append(group)
        lines.append("-" * len(group))
        for name, desc in commands:
            lines.append(f"  {name:<28} {desc}")
        lines.append("")
    lines.append("Useful topics:")
    lines.append("  boardctl help depends")
    lines.append("  boardctl help git")
    lines.append("  boardctl help review")
    lines.append("  boardctl help observability")
    lines.append("  boardctl help coordination")
    lines.append("  boardctl help orchestration")
    lines.append("  boardctl help audit")
    lines.append("  boardctl help readiness")
    lines.append("  boardctl help runbook")
    return "\n".join(lines).rstrip() + "\n"


def format_help_topic(topic: str | None) -> str:
    if not topic:
        return format_command_catalog()
    key = topic.strip()
    if key in HELP_TOPICS:
        return HELP_TOPICS[key].rstrip() + "\n"
    if key in COMMAND_INDEX:
        return f"{key}: {COMMAND_INDEX[key]}\n\nRun `boardctl {key} --help` for arguments.\n"
    known = ", ".join(sorted(set(HELP_TOPICS) | set(COMMAND_INDEX)))
    raise BoardError(f"Unknown help topic '{topic}'. Known topics/commands: {known}")


def add_agent_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--agent", required=True)
    parser.add_argument("--capability", action="append", default=[])


def parse_key_values(items: list[str]) -> dict[str, str]:
    values: dict[str, str] = {}
    for item in items:
        if "=" not in item:
            raise BoardError(f"Expected KEY=VALUE, got: {item}")
        key, value = item.split("=", 1)
        values[key] = value
    return values


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="boardctl",
        description="File-backed Kanban protocol for coding agents.",
        epilog=TOP_LEVEL_EXAMPLES,
        formatter_class=BoardctlHelpFormatter,
    )
    parser.add_argument("--root", default=".", help="Repository root. Defaults to current directory.")
    parser.add_argument("--json", action="store_true", help="Emit JSON where supported.")
    sub = parser.add_subparsers(dest="cmd", required=True, metavar="command")

    def add_command(*args, **kwargs):
        kwargs.setdefault("formatter_class", BoardctlHelpFormatter)
        return sub.add_parser(*args, **kwargs)

    add_command("commands", help="Show commands grouped by workflow", formatter_class=BoardctlHelpFormatter)
    help_cmd = add_command("help", help="Show workflow examples for a command or topic", formatter_class=BoardctlHelpFormatter)
    help_cmd.add_argument("topic", nargs="?", help="Command or topic, for example: claim-next, git, review, observability")

    init_cmd = add_command("init", help="Initialise .agent-board")
    init_cmd.add_argument("--with-skill", action="store_true", help="Also install the packaged Agent Kanban skill")
    init_cmd.add_argument("--force-skill", action="store_true", help="Overwrite an existing installed skill when used with --with-skill")
    init_cmd.epilog = HELP_TOPICS["init"]
    add_command("version", help="Print tool and board protocol versions")

    skill = add_command("skill", help="Install, print, or check the packaged coding-agent skill")
    skill_sub = skill.add_subparsers(dest="skill_cmd", required=True)
    skill_install = skill_sub.add_parser("install", help="Install SKILL.md into this repository")
    skill_install.add_argument("--target", default=str(DEFAULT_SKILL_TARGET), help="Target path relative to --root")
    skill_install.add_argument("--force", action="store_true", help="Overwrite an existing different skill file")
    skill_sub.add_parser("print", help="Print the packaged SKILL.md")
    skill_check = skill_sub.add_parser("check", help="Check whether the repository skill is installed and current")
    skill_check.add_argument("--target", default=str(DEFAULT_SKILL_TARGET), help="Target path relative to --root")

    instructions = add_command("agent-instructions", help="Print a ready-to-paste instruction block for a coding agent")
    instructions.add_argument("--agent", default="agent-01")
    instructions.add_argument("--skill-path", default=str(DEFAULT_SKILL_TARGET))
    instructions.add_argument("--capability", action="append", default=[])
    instructions.add_argument("--profile", default="generic", choices=SUPPORTED_AGENT_PROFILES)
    instructions.add_argument("--with-git", action="store_true", help="Include optional Git workflow commands")
    instructions.epilog = HELP_TOPICS["agent-instructions"]

    migrate = add_command("migrate", help="Migrate a board to the stable v1.0 protocol")
    migrate.add_argument("--dry-run", action="store_true", help="Show planned migrations without mutating the board")

    coordination = add_command("coordination", help="Enable or inspect shared SQLite coordination")
    coord_sub = coordination.add_subparsers(dest="coord_cmd", required=True)
    coord_init = coord_sub.add_parser("init", help="Enable SQLite coordination for this board")
    coord_init.add_argument("--db", default=".agent-board/coordination.sqlite3", help="SQLite database path, relative to --root by default")
    coord_status = coord_sub.add_parser("status", help="Show coordination backend, locks, and mirrored events")
    coord_status.add_argument("--stale-lock-minutes", type=int, default=60)
    coord_cleanup = coord_sub.add_parser("cleanup", help="Remove stale SQLite coordination locks")
    coord_cleanup.add_argument("--stale-lock-minutes", type=int, default=60)

    policy = add_command("policy", help="Inspect and evaluate configurable safety gates")
    policy_sub = policy.add_subparsers(dest="policy_cmd", required=True)
    policy_show = policy_sub.add_parser("show", help="Show configured policy gates")
    policy_check = policy_sub.add_parser("check", help="Evaluate policy gates for a task/action")
    policy_check.add_argument("id")
    policy_check.add_argument("--action", default="submit", choices=["submit", "approve", "all"])
    policy.epilog = HELP_TOPICS["policy"]

    orchestrate = add_command("orchestrate", help="Plan and run local multi-agent orchestration")
    orch_sub = orchestrate.add_subparsers(dest="orch_cmd", required=True)
    orch_plan = orch_sub.add_parser("plan", help="Print a local multi-agent run plan")
    orch_start = orch_sub.add_parser("start", help="Start a local multi-agent run and wait for completion")
    for orch in (orch_plan, orch_start):
        orch.add_argument("--agents", type=int, default=2, help="Number of local workers to run")
        orch.add_argument("--capability", action="append", default=[], help="Capability assigned to every worker. Can be repeated.")
        orch.add_argument("--iterations", type=int, default=1, help="Agent-loop iterations per worker")
        orch.add_argument("--command", required=True, help="External command passed to agent-loop. Placeholders: {task}, {task_file}, {agent}, {root}, {worktree}")
        orch.add_argument("--with-git", action="store_true", help="Use git-start, git-guard, and git-commit in each worker")
        orch.add_argument("--verify", action="store_true", help="Run task verification in each worker")
        orch.add_argument("--submit", action="store_true", help="Submit successful tasks for review")
    orch_start.add_argument("--concurrency", type=int, help="Maximum workers running at once. Defaults to --agents")
    orch_start.add_argument("--run-id", help="Explicit run id. Defaults to a timestamped id")
    orch_start.add_argument("--dry-run", action="store_true", help="Create a planned run record without running workers")
    orch_start.add_argument("--no-release-on-fail", action="store_true", help="Keep failed task work in WIP")
    orch_status = orch_sub.add_parser("status", help="List orchestration runs or show one run")
    orch_status.add_argument("run_id", nargs="?")
    orch_stop = orch_sub.add_parser("stop", help="Request a run to stop between iterations")
    orch_stop.add_argument("run_id")
    orch_resume = orch_sub.add_parser("resume", help="Resume a stopped/interrupted run")
    orch_resume.add_argument("run_id")
    orchestrate.epilog = HELP_TOPICS["orchestration"]

    create = add_command("create", help="Create a new task")
    create.add_argument("id")
    create.add_argument("title")
    create.add_argument("--priority", default="medium", choices=["critical", "high", "medium", "low"])
    create.add_argument("--body-file")
    create.add_argument("--depends-on", action="append", default=[])
    create.add_argument("--conflicts-with", action="append", default=[])
    create.add_argument("--required-capability", action="append", default=[])
    create.add_argument("--affected-area", action="append", default=[])
    create.add_argument("--verification", action="append", default=[])

    create_t = add_command("create-from-template", help="Create a task using a named template")
    create_t.add_argument("id")
    create_t.add_argument("title")
    create_t.add_argument("--template", required=True, help="Template name. See: boardctl templates")
    create_t.add_argument("--priority", default="medium", choices=["critical", "high", "medium", "low"])
    create_t.add_argument("--var", action="append", default=[], metavar="KEY=VALUE", help="Template variable. Can be repeated.")
    create_t.add_argument("--depends-on", action="append", default=[])
    create_t.add_argument("--conflicts-with", action="append", default=[])
    create_t.add_argument("--required-capability", action="append", default=[])
    create_t.add_argument("--affected-area", action="append", default=[])
    create_t.add_argument("--verification", action="append", default=[])
    create_t.epilog = HELP_TOPICS["create-from-template"]

    templates = add_command("templates", help="List templates or show one template")
    templates.add_argument("name", nargs="?", help="Optional template name to describe")

    demo_init = add_command("demo-init", help="Create a small demo repository scaffold and board")
    demo_init.add_argument("--with-skill", action="store_true", default=True, help="Install the packaged skill into the demo repository")
    demo_init.add_argument("--tasks", type=int, default=5, help="Number of demo tasks to create")
    demo_init.add_argument("--force-skill", action="store_true", help="Overwrite an existing installed skill")

    add_command("schema", help="Print the task-card JSON Schema")

    quality = add_command("quality", help="Score one task card for agent-readiness")
    quality.add_argument("id")

    list_cmd = add_command("list", help="List tasks")
    list_cmd.add_argument("--state", choices=STATES)
    list_cmd.add_argument("--eligible", action="store_true")
    list_cmd.add_argument("--agent")
    list_cmd.add_argument("--capability", action="append", default=[])

    nxt = add_command("next", help="Show next eligible task")
    nxt.add_argument("--agent")
    nxt.add_argument("--capability", action="append", default=[])

    claim = add_command("claim", help="Claim an eligible task")
    claim.add_argument("id")
    add_agent_args(claim)
    claim.add_argument("--lease-minutes", type=int)
    claim.add_argument("--dry-run", action="store_true", help="Check eligibility without mutating the board")

    claim_next = add_command("claim-next", help="Claim the next eligible task atomically")
    add_agent_args(claim_next)
    claim_next.add_argument("--lease-minutes", type=int)
    claim_next.add_argument("--dry-run", action="store_true", help="Show which task would be claimed")
    claim_next.epilog = HELP_TOPICS["claim-next"]

    heartbeat = add_command("heartbeat", help="Extend a task lease")
    heartbeat.add_argument("id")
    heartbeat.add_argument("--agent", required=True)
    heartbeat.add_argument("--lease-minutes", type=int)

    verify = add_command("verify", help="Run and record verification commands")
    verify.add_argument("id")
    verify.add_argument("--agent")
    verify.add_argument("--cmd", dest="verification_cmd", action="append", default=[], help="Verification command. Can be repeated.")
    verify.add_argument("--no-run", action="store_true", help="Record commands as passed without executing them.")

    submit = add_command("submit", help="Submit WIP task for review")
    submit.add_argument("id")
    submit.add_argument("--agent", required=True)
    submit.add_argument("--dry-run", action="store_true", help="Check whether submit would be allowed")

    accept = add_command("accept", help="Accept a task in review")
    accept.add_argument("id")
    accept.add_argument("--reviewer", required=True)

    reject = add_command("reject", help="Reject a task in review")
    reject.add_argument("id")
    reject.add_argument("--reviewer", required=True)
    reject.add_argument("--reason", required=True)


    review_queue = add_command("review-queue", help="List tasks currently waiting for review")
    review_queue.add_argument("--reviewer")

    review_start = add_command("review-start", help="Assign/start review of a task")
    review_start.add_argument("id")
    review_start.add_argument("--reviewer", required=True)

    review_checklist = add_command("review-checklist", help="Print a human review checklist for a task")
    review_checklist.add_argument("id")

    review_comment = add_command("review-comment", help="Add a structured review comment")
    review_comment.add_argument("id")
    review_comment.add_argument("--reviewer", required=True)
    review_comment.add_argument("--severity", default="info", choices=["info", "suggestion", "change", "blocker"])
    review_comment.add_argument("--path")
    review_comment.add_argument("--text")
    review_comment.add_argument("--file")

    review_approve = add_command("review-approve", help="Approve a task in review and move it to done")
    review_approve.add_argument("id")
    review_approve.add_argument("--reviewer", required=True)
    review_approve.add_argument("--note")
    review_approve.add_argument("--allow-blocking-comments", action="store_true")

    review_changes = add_command("review-request-changes", help="Reject a task with a structured change request")
    review_changes.add_argument("id")
    review_changes.add_argument("--reviewer", required=True)
    review_changes.add_argument("--reason", required=True)

    release = add_command("release", help="Release a WIP task back to todo")
    release.add_argument("id")
    release.add_argument("--agent")
    release.add_argument("--dry-run", action="store_true")

    block = add_command("block", help="Move a task to blocked")
    block.add_argument("id")
    block.add_argument("--agent")
    block.add_argument("--reason", required=True)
    block.add_argument("--dry-run", action="store_true")

    unblock = add_command("unblock", help="Move a blocked task back to todo")
    unblock.add_argument("id")
    unblock.add_argument("--actor")

    fail = add_command("fail", help="Move a task to failed")
    fail.add_argument("id")
    fail.add_argument("--actor")
    fail.add_argument("--reason")
    fail.add_argument("--dry-run", action="store_true")

    split = add_command("split", help="Split a WIP task into subtasks from YAML")
    split.add_argument("id")
    split.add_argument("--agent", required=True)
    split.add_argument("--file", required=True, help="YAML file with a list under 'subtasks'")

    depends = add_command("depends", help="Show or update a task's depends_on list")
    depends.add_argument("id")
    depends.add_argument("--depends-on", dest="depends_on", action="append", default=[], help="Dependency to add. Can be repeated.")
    depends.add_argument("--remove", action="append", default=[], help="Dependency to remove. Can be repeated.")
    depends.add_argument("--set", dest="set_to", action="append", help="Replace dependencies with this task id. Can be repeated.")
    depends.add_argument("--clear", action="store_true", help="Remove all dependencies")
    depends.add_argument("--actor", default="boardctl", help="Actor recorded in the event log")
    depends.add_argument("--dry-run", action="store_true", help="Validate and preview without changing the card")
    depends.epilog = HELP_TOPICS["depends"]

    note = add_command("note", help="Append an auditable note to a task")
    note.add_argument("id")
    note.add_argument("--actor", required=True)
    note.add_argument("--text")
    note.add_argument("--file")

    context = add_command("context", help="Print a task context bundle for an agent")
    context.add_argument("id")
    context.add_argument("--include-done", action="store_true")

    git_start = add_command("git-start", help="Create/reuse a Git branch and optional worktree for a WIP task")
    git_start.add_argument("id")
    git_start.add_argument("--agent", required=True)
    git_start.add_argument("--base", help="Base ref for the task branch. Defaults to HEAD.")
    git_start.add_argument("--no-worktree", action="store_true", help="Use the current worktree instead of creating .worktrees/TASK-ID")

    git_status = add_command("git-status", help="Show Git workspace status for a task")
    git_status.add_argument("id")

    git_guard = add_command("git-guard", help="Fail if task diff changes files outside affected_areas")
    git_guard.add_argument("id")

    git_commit = add_command("git-commit", help="Commit task changes in its Git workspace")
    git_commit.add_argument("id")
    git_commit.add_argument("--agent", required=True)
    git_commit.add_argument("--message")
    git_commit.add_argument("--no-guard", action="store_true", help="Skip affected_areas guard before committing")


    gh_issue_preview = add_command("github-issue-preview", help="Preview the GitHub issue that would be created for a task")
    gh_issue_preview.add_argument("id")

    gh_issue_create = add_command("github-issue-create", help="Create a GitHub issue for a task using gh CLI")
    gh_issue_create.add_argument("id")
    gh_issue_create.add_argument("--label", action="append", default=[], help="GitHub label. Defaults to generated labels if omitted.")
    gh_issue_create.add_argument("--dry-run", action="store_true")

    gh_issue_link = add_command("github-issue-link", help="Link an existing GitHub issue to a task")
    gh_issue_link.add_argument("id")
    gh_issue_link.add_argument("issue", help="Issue number, #number, or URL")
    gh_issue_link.add_argument("--url")
    gh_issue_link.add_argument("--actor", default="boardctl")

    gh_issue_import = add_command("github-issue-import", help="Import a GitHub issue into a new task card")
    gh_issue_import.add_argument("issue", help="Issue number, #number, or URL")
    gh_issue_import.add_argument("--id", dest="task_id")
    gh_issue_import.add_argument("--priority", default="medium", choices=["critical", "high", "medium", "low"])
    gh_issue_import.add_argument("--dry-run", action="store_true")

    gh_pr_preview = add_command("github-pr-preview", help="Preview the GitHub PR body for a task")
    gh_pr_preview.add_argument("id")
    gh_pr_preview.add_argument("--title")
    gh_pr_preview.add_argument("--draft", action="store_true")

    gh_pr_create = add_command("github-pr-create", help="Create a GitHub PR for a task branch using gh CLI")
    gh_pr_create.add_argument("id")
    gh_pr_create.add_argument("--title")
    gh_pr_create.add_argument("--draft", action="store_true")
    gh_pr_create.add_argument("--dry-run", action="store_true")

    gh_pr_link = add_command("github-pr-link", help="Link an existing GitHub PR to a task")
    gh_pr_link.add_argument("id")
    gh_pr_link.add_argument("pr", help="PR number, #number, or URL")
    gh_pr_link.add_argument("--url")
    gh_pr_link.add_argument("--actor", default="boardctl")

    gh_status = add_command("github-status", help="Show GitHub links recorded on a task")
    gh_status.add_argument("id")
    gh_status.add_argument("--fetch", action="store_true", help="Fetch current issue/PR state using gh CLI")

    loop = add_command("agent-loop", help="Claim one task, run an external command, verify, and optionally submit")
    add_agent_args(loop)
    loop.add_argument("--command", required=True, help="Shell command. Placeholders: {task}, {task_file}, {agent}, {root}")
    loop.add_argument("--lease-minutes", type=int)
    loop.add_argument("--verify", action="store_true", help="Run task verification after the command")
    loop.add_argument("--submit", action="store_true", help="Submit the task if command and optional verification pass")
    loop.add_argument("--no-release-on-fail", action="store_true", help="Keep failed work in WIP instead of releasing it")
    loop.add_argument("--git-start", action="store_true", help="Create/reuse a Git branch and worktree before running the command")
    loop.add_argument("--git-no-worktree", action="store_true", help="With --git-start, use the current worktree")
    loop.add_argument("--git-guard", action="store_true", help="Check changed files against affected_areas after the command")
    loop.add_argument("--git-commit", action="store_true", help="Commit task changes before optional submit")
    loop.epilog = HELP_TOPICS["agent-loop"]

    backup = add_command("backup", help="Create a timestamped snapshot under .agent-board/backups")
    backup.add_argument("--reason", default="manual")

    validate = add_command("validate-card", help="Validate one task card schema")
    validate.add_argument("id")

    doctor = add_command("doctor", help="Diagnose board health and recovery actions")
    doctor.add_argument("--stale-lock-minutes", type=int, default=60)

    repair = add_command("repair", help="Apply safe board repairs after creating a backup")
    repair.add_argument("--stale-lock-minutes", type=int, default=60)
    repair.add_argument("--rename-cards", action="store_true", help="Rename card files to match their ids")
    repair.add_argument("--dry-run", action="store_true", help="Show repairs without mutating the board")


    sim_init = add_command("sim-init", help="Create a deterministic simulator scenario")
    sim_init.add_argument("--tasks", type=int, default=12)

    simulate = add_command("simulate", help="Run a local multi-agent board simulation")
    simulate.add_argument("--agents", type=int, default=3)
    simulate.add_argument("--steps", type=int, default=50)
    simulate.add_argument("--seed", type=int, default=1)
    simulate.add_argument("--failure-rate", type=float, default=0.0)
    simulate.add_argument("--no-auto-review", action="store_true")

    add_command("metrics", help="Print board metrics from current cards and event log")

    audit = add_command("audit", help="Create task audit bundles and governance reports")
    audit_sub = audit.add_subparsers(dest="audit_cmd", required=True)
    audit_gov = audit_sub.add_parser("governance", help="Write or print a governance report")
    audit_gov.add_argument("--output", help="Output path. Defaults to .agent-board/reports/governance.json")
    audit_task_cmd = audit_sub.add_parser("task", help="Print an audit bundle for one task")
    audit_task_cmd.add_argument("id")
    audit_task_cmd.add_argument("--format", choices=["json", "md"], default="json")
    audit_export = audit_sub.add_parser("export", help="Write an audit bundle for one task")
    audit_export.add_argument("id")
    audit_export.add_argument("--format", choices=["json", "md"], default="json")
    audit_export.add_argument("--output", help="Output path. Defaults to .agent-board/reports/audits/<TASK-ID>.<format>")
    audit.epilog = HELP_TOPICS["audit"]

    readiness = add_command("readiness", help="Check whether the board is ready for agent execution")
    readiness_sub = readiness.add_subparsers(dest="readiness_cmd", required=True)
    readiness_check = readiness_sub.add_parser("check", help="Print a readiness report")
    readiness_check.add_argument("--strict", action="store_true", help="Treat warnings as not ready")
    readiness_check.add_argument("--agent", help="Agent id used when checking eligible work")
    readiness_check.add_argument("--capability", action="append", default=[], help="Capability used when checking eligible work")
    readiness_check.add_argument("--format", choices=["text", "json", "md"], default="text")
    readiness_export = readiness_sub.add_parser("export", help="Write readiness report to .agent-board/reports")
    readiness_export.add_argument("--strict", action="store_true")
    readiness_export.add_argument("--agent")
    readiness_export.add_argument("--capability", action="append", default=[])
    readiness_export.add_argument("--format", choices=["json", "md"], default="json")
    readiness_export.add_argument("--output")
    readiness.epilog = HELP_TOPICS["readiness"]


    runbook = add_command("runbook", help="Generate operational runbooks and checklists")
    runbook_sub = runbook.add_subparsers(dest="runbook_cmd", required=True)
    runbook_checklist = runbook_sub.add_parser("checklist", help="Print an operational checklist")
    runbook_checklist.add_argument("--phase", choices=["all"] + RUNBOOK_PHASES, default="all")
    runbook_checklist.add_argument("--format", choices=["md", "json"], default="md")
    runbook_generate = runbook_sub.add_parser("generate", help="Write or print an operational runbook")
    runbook_generate.add_argument("--agent", help="Agent id to include in readiness checks")
    runbook_generate.add_argument("--capability", action="append", default=[], help="Capability used in readiness checks")
    runbook_generate.add_argument("--strict", action="store_true", help="Treat warnings as not ready in the embedded readiness report")
    runbook_generate.add_argument("--format", choices=["md", "json"], default="md")
    runbook_generate.add_argument("--output", help="Output path. Defaults to .agent-board/reports/runbook.<format>")
    runbook_generate.add_argument("--print", dest="print_output", action="store_true", help="Print to stdout instead of writing a file")
    runbook.epilog = HELP_TOPICS["runbook"]

    adoption = add_command("adoption-kit", help="Write an Agent Kanban adoption bundle")
    adoption.add_argument("--output", help="Output directory. Defaults to .agent-board/reports/adoption-kit")
    adoption.epilog = HELP_TOPICS["adoption-kit"]

    report = add_command("report", help="Write an observability JSON report")
    report.add_argument("--output", help="Output path. Defaults to .agent-board/reports/observability.json")

    dashboard = add_command("dashboard", help="Write a static HTML observability dashboard")
    dashboard.add_argument("--output", help="Output path. Defaults to .agent-board/reports/dashboard.html")

    export = add_command("export", help="Export board data as CSV")
    export.add_argument("kind", choices=["tasks", "events"], help="Data set to export")
    export.add_argument("--output", help="Output path. Defaults to .agent-board/reports/<kind>.csv")

    events = add_command("events", help="Print recent board events")
    events.add_argument("--limit", type=int, default=20)

    add_command("reconcile", help="Recover expired leases and unblock waiting parents")
    add_command("lint", help="Check board invariants")
    add_command("render", help="Render .agent-board/board.md")
    add_command("graph", help="Print a Mermaid dependency graph")
    add_command("status", help="Print board status")

    show = add_command("show", help="Print one task")
    show.add_argument("id")

    return parser


def task_record(task):
    return {
        "id": task.id,
        "title": task.title,
        "state": task.state,
        "priority": task.meta.get("priority"),
        "owner": task.meta.get("owner"),
        "path": str(task.path),
        "depends_on": task.depends_on,
        "verification_status": task.meta.get("verification_status"),
        "workspace": task.meta.get("workspace"),
    }


def print_task(task, as_json: bool = False) -> None:
    if as_json:
        print(json.dumps(task_record(task), ensure_ascii=False, indent=2))
    else:
        print(f"{task.id}\t{task.state}\t{task.title}\t{task.path}")


def main(argv: list[str] | None = None) -> int:
    parser = make_parser()
    args = parser.parse_args(argv)
    board = Board(Path(args.root).resolve())

    try:
        if args.cmd == "commands":
            print(format_command_catalog(), end="")
            return 0

        if args.cmd == "help":
            print(format_help_topic(args.topic), end="")
            return 0

        if args.cmd == "init":
            board.init()
            print(f"Initialised {board.board_dir}")
            if args.with_skill:
                path = install_skill(board.root, force=args.force_skill)
                print(f"Installed skill: {path}")
            return 0

        if args.cmd == "skill":
            if args.skill_cmd == "print":
                print(packaged_skill_text(), end="")
                return 0
            if args.skill_cmd == "install":
                path = install_skill(board.root, target=args.target, force=args.force)
                print(f"Installed skill: {path}")
                return 0
            if args.skill_cmd == "check":
                result = check_skill(board.root, target=args.target)
                if args.json:
                    print(json.dumps({
                        "target": str(result.target),
                        "exists": result.exists,
                        "matches_packaged": result.matches_packaged,
                        "target_sha256": result.target_sha256,
                        "packaged_sha256": result.packaged_sha256,
                    }, ensure_ascii=False, indent=2))
                else:
                    if not result.exists:
                        print(f"Skill not installed: {result.target}")
                    elif result.matches_packaged:
                        print(f"Skill OK: {result.target}")
                    else:
                        print(f"Skill differs from packaged version: {result.target}")
                return 0 if result.exists and result.matches_packaged else 1

        if args.cmd == "agent-instructions":
            print(agent_instructions(args.agent, skill_path=args.skill_path, capabilities=args.capability, profile=args.profile, include_git=args.with_git), end="")
            return 0

        if args.cmd == "version":
            info = board.version_info()
            if args.json:
                print(json.dumps(info, ensure_ascii=False, indent=2))
            else:
                print(f"agent-kanban {info['tool_version']}")
                print(f"protocol {info['protocol_version']}")
                print(f"board schema {info['board_schema_version']}")
                board_info = info.get('board', {})
                if board_info.get('initialised'):
                    print(f"board protocol {board_info.get('protocol_version')}")
                    print(f"board schema {board_info.get('board_schema_version')}")
                else:
                    print("board not initialised")
            return 0

        if args.cmd == "migrate":
            result = board.migrate(dry_run=args.dry_run)
            if args.json:
                print(json.dumps(result, ensure_ascii=False, indent=2))
            else:
                if result.get("backup"):
                    print(f"Backup: {result['backup']}")
                if result["actions"]:
                    print("Migration actions:" if not args.dry_run else "Planned migration actions:")
                    for action in result["actions"]:
                        print(f"- {action}")
                else:
                    print("Board already at stable v1.0 protocol")
            return 0

        if args.cmd == "coordination":
            if args.coord_cmd == "init":
                result = board.coordination_init(db=args.db)
                if args.json:
                    print(json.dumps(result, ensure_ascii=False, indent=2))
                else:
                    print(f"Enabled SQLite coordination: {result['db']}")
                return 0
            if args.coord_cmd == "status":
                result = board.coordination_status(stale_lock_minutes=args.stale_lock_minutes)
                if args.json:
                    print(json.dumps(result, ensure_ascii=False, indent=2))
                else:
                    print(f"backend: {result['backend']}")
                    print(f"enabled: {result['enabled']}")
                    if result.get("enabled"):
                        print(f"database: {result.get('db')}")
                        print(f"locks: {result.get('locks')}")
                        print(f"mirrored events: {result.get('events')}")
                        stale = result.get("stale_locks", [])
                        if stale:
                            print("stale locks:")
                            for item in stale:
                                print(f"- {item.get('name')} owner={item.get('owner')} created_at={item.get('created_at')}")
                return 0
            if args.coord_cmd == "cleanup":
                removed = board.coordination_cleanup(stale_lock_minutes=args.stale_lock_minutes)
                if args.json:
                    print(json.dumps({"removed": removed}, ensure_ascii=False, indent=2))
                else:
                    if removed:
                        print("Removed stale coordination locks:")
                        for name in removed:
                            print(f"- {name}")
                    else:
                        print("No stale coordination locks found")
                return 0

        if args.cmd == "policy":
            if args.policy_cmd == "show":
                cfg = board.config()
                data = {
                    "require_verification_on_submit": cfg.require_verification_on_submit,
                    "require_affected_areas_on_submit": cfg.require_affected_areas_on_submit,
                    "require_git_guard_on_submit": cfg.require_git_guard_on_submit,
                    "min_quality_score_on_submit": cfg.min_quality_score_on_submit,
                    "require_no_blocking_comments_on_approve": cfg.require_no_blocking_comments_on_approve,
                }
                if args.json:
                    print(json.dumps(data, ensure_ascii=False, indent=2))
                else:
                    print("Policy gates")
                    for key, value in data.items():
                        print(f"- {key}: {value}")
                return 0
            if args.policy_cmd == "check":
                report = board.policy_report(args.id, action=args.action)
                if args.json:
                    print(json.dumps(report, ensure_ascii=False, indent=2))
                else:
                    print(f"Policy check for {report['task']} ({report['action']}): {'allowed' if report['allowed'] else 'blocked'}")
                    for check in report["checks"]:
                        mark = "PASS" if check["passed"] else "FAIL"
                        configured = "configured" if check.get("configured") else "not configured"
                        print(f"- {mark} {check['name']} [{check['severity']}, {configured}]: {check['message']}")
                return 0 if report["allowed"] else 1

        if args.cmd == "orchestrate":
            if args.orch_cmd == "plan":
                workers = worker_specs(args.agents, args.capability)
                print(render_plan(workers, args.command, root=board.root, iterations=args.iterations, with_git=args.with_git, verify=args.verify, submit=args.submit), end="")
                return 0
            if args.orch_cmd == "start":
                result = run_local(
                    board,
                    agents=args.agents,
                    command=args.command,
                    capabilities=args.capability,
                    iterations=args.iterations,
                    concurrency=args.concurrency,
                    run_id=args.run_id,
                    with_git=args.with_git,
                    verify=args.verify,
                    submit=args.submit,
                    no_release_on_fail=args.no_release_on_fail,
                    dry_run=args.dry_run,
                )
                if args.json:
                    print(json.dumps(result, ensure_ascii=False, indent=2))
                else:
                    print(f"Run {result['run_id']}: {result['status']}")
                    print(f"Results: {len(result.get('results', []))}")
                    if result.get("failure_count"):
                        print(f"Failures: {result['failure_count']}")
                return 0 if result.get("status") in {"completed", "planned", "stopped"} else 1
            if args.orch_cmd == "status":
                runs = list_runs(board)
                if args.run_id:
                    runs = [run for run in runs if run.get("run_id") == args.run_id]
                    if not runs:
                        raise BoardError(f"Unknown run: {args.run_id}")
                if args.json:
                    print(json.dumps(runs[0] if args.run_id else runs, ensure_ascii=False, indent=2))
                else:
                    if not runs:
                        print("No orchestration runs")
                    for run in runs:
                        print(f"{run.get('run_id')}\t{run.get('status')}\tworkers={len(run.get('agents', []))}\tresults={len(run.get('results', []))}\tstop={run.get('stop_requested')}")
                return 0
            if args.orch_cmd == "stop":
                path = request_stop(board, args.run_id)
                print(f"Stop requested: {path}")
                return 0
            if args.orch_cmd == "resume":
                result = resume_run(board, args.run_id)
                if args.json:
                    print(json.dumps(result, ensure_ascii=False, indent=2))
                else:
                    print(f"Run {result['run_id']}: {result['status']}")
                    print(f"Results: {len(result.get('results', []))}")
                return 0 if result.get("status") in {"completed", "stopped"} else 1

        if args.cmd == "create":
            body = Path(args.body_file).read_text(encoding="utf-8") if args.body_file else None
            task = board.create(
                args.id,
                args.title,
                priority=args.priority,
                body=body,
                depends_on=args.depends_on,
                conflicts_with=args.conflicts_with,
                required_capabilities=args.required_capability,
                affected_areas=args.affected_area,
                verification=args.verification,
            )
            print_task(task, args.json)
            return 0

        if args.cmd == "create-from-template":
            task = board.create_from_template(
                args.id,
                args.title,
                template=args.template,
                priority=args.priority,
                variables=parse_key_values(args.var),
                depends_on=args.depends_on,
                conflicts_with=args.conflicts_with,
                required_capabilities=args.required_capability,
                affected_areas=args.affected_area,
                verification=args.verification,
            )
            print_task(task, args.json)
            return 0

        if args.cmd == "templates":
            if args.name:
                info = board.template_info(args.name)
                print(json.dumps(info, ensure_ascii=False, indent=2) if args.json else f"{info['name']} — {info['description']}\ntype: {info['type']}\ncapabilities: {', '.join(info['required_capabilities'])}")
            else:
                names = board.template_names()
                print(json.dumps(names, ensure_ascii=False, indent=2) if args.json else "\n".join(names))
            return 0

        if args.cmd == "schema":
            print(json.dumps(board.card_schema(), ensure_ascii=False, indent=2))
            return 0

        if args.cmd == "demo-init":
            board.init()
            if args.with_skill:
                install_skill(board.root, force=args.force_skill)
            # Create a tiny Python demo scaffold if it does not exist.
            src = board.root / "src" / "demo_app"
            tests = board.root / "tests"
            src.mkdir(parents=True, exist_ok=True)
            tests.mkdir(parents=True, exist_ok=True)
            init_file = src / "__init__.py"
            if not init_file.exists():
                init_file.write_text("def normalise_name(name: str) -> str:\n    return name.strip().lower()\n", encoding="utf-8")
            test_file = tests / "test_demo_app.py"
            if not test_file.exists():
                test_file.write_text("from src.demo_app import normalise_name\n\ndef test_normalise_name():\n    assert normalise_name(' Alice ') == 'alice'\n", encoding="utf-8")
            created = []
            demo_tasks = [
                ("TASK-DEMO-001", "Add edge-case tests for name normalisation", "test", ["tests/"], ["pytest"]),
                ("TASK-DEMO-002", "Document demo project usage", "docs", ["README.md", "docs/"], ["python -c 'print(1)'"]),
                ("TASK-DEMO-003", "Refactor normalisation helper", "refactor", ["src/demo_app/", "tests/"], ["pytest"]),
                ("TASK-DEMO-004", "Research stricter input validation", "research", ["docs/"], ["python -c 'print(1)'"]),
                ("TASK-DEMO-005", "Add validation for empty names", "feature", ["src/demo_app/", "tests/"], ["pytest"]),
            ][: max(0, args.tasks)]
            for task_id, title, template, areas, verification in demo_tasks:
                try:
                    board.create_from_template(
                        task_id,
                        title,
                        template=template,
                        variables={
                            "context": "Demo task used to validate Agent Kanban with a coding agent.",
                            "specification": "Make a small, safe change and keep it inside affected_areas.",
                            "acceptance": "- [ ] The requested change is implemented.\n- [ ] Verification passes.",
                        },
                        affected_areas=areas,
                        verification=verification,
                    )
                    created.append(task_id)
                except BoardError:
                    pass
            board.write_rendered_board()
            payload = {"board": str(board.board_dir), "created_tasks": created, "skill": str(DEFAULT_SKILL_TARGET)}
            if args.json:
                print(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                print(f"Demo board initialised: {board.board_dir}")
                print(f"Created {len(created)} demo tasks")
                for task_id in created:
                    print(f"- {task_id}")
                print("Next: boardctl agent-instructions --profile codex --agent agent-01")
            return 0

        if args.cmd == "quality":
            report = board.card_quality_by_id(args.id)
            if args.json:
                print(json.dumps(report, ensure_ascii=False, indent=2))
            else:
                print(f"{report['task']} quality: {report['score']}/100")
                for warning in report['warnings']:
                    print(f"- {warning}")
            return 0 if report["score"] >= 70 else 1

        if args.cmd == "list":
            caps = set(args.capability) if args.capability else None
            tasks = board.eligible_tasks(capabilities=caps, agent=args.agent) if args.eligible else board.all_tasks()
            if args.state:
                tasks = [task for task in tasks if task.state == args.state]
            tasks.sort(key=lambda t: (t.state, t.priority_rank, t.id))
            if args.json:
                print(json.dumps([task_record(t) for t in tasks], ensure_ascii=False, indent=2))
            else:
                for task in tasks:
                    print_task(task)
            return 0

        if args.cmd == "next":
            task = board.next_task(
                capabilities=set(args.capability) if args.capability else None,
                agent=args.agent,
            )
            if not task:
                print("No eligible task")
                return 1
            print_task(task, args.json)
            return 0

        if args.cmd == "claim":
            if args.dry_run:
                task = board.get(args.id)
                ok, reason = board.is_eligible(task, capabilities=set(args.capability) if args.capability else None, agent=args.agent)
                payload = {"task": args.id, "would_claim": ok, "reason": reason}
                print(json.dumps(payload, ensure_ascii=False, indent=2) if args.json else ("Would claim" if ok else f"Would not claim: {reason}"))
                return 0 if ok else 1
            task = board.claim(
                args.id,
                args.agent,
                lease_minutes=args.lease_minutes,
                capabilities=set(args.capability) if args.capability else None,
            )
            print_task(task, args.json)
            return 0

        if args.cmd == "claim-next":
            caps = set(args.capability) if args.capability else None
            if args.dry_run:
                task = board.next_task(capabilities=caps, agent=args.agent)
                if not task:
                    print("No eligible task")
                    return 1
                print_task(task, args.json)
                return 0
            task = board.claim_next(
                args.agent,
                lease_minutes=args.lease_minutes,
                capabilities=caps,
            )
            if not task:
                print("No eligible task")
                return 1
            print_task(task, args.json)
            return 0

        if args.cmd == "heartbeat":
            task = board.heartbeat(args.id, args.agent, lease_minutes=args.lease_minutes)
            print_task(task, args.json)
            return 0

        if args.cmd == "verify":
            task = board.record_verification(args.id, agent=args.agent, commands=args.verification_cmd or None, run=not args.no_run)
            print(f"Verification {task.meta.get('verification_status')} for {task.id}")
            return 0 if task.meta.get("verification_status") == "passed" else 1

        if args.cmd == "submit":
            if args.dry_run:
                task = board.get(args.id)
                ok = task.state == "wip" and task.meta.get("owner") == args.agent
                if board.config().require_verification_on_submit and task.meta.get("verification_status") != "passed":
                    ok = False
                print("Would submit" if ok else "Would not submit")
                return 0 if ok else 1
            task = board.submit(args.id, args.agent)
            print_task(task, args.json)
            return 0

        if args.cmd == "accept":
            task = board.accept(args.id, args.reviewer)
            print_task(task, args.json)
            return 0

        if args.cmd == "reject":
            task = board.reject(args.id, args.reviewer, args.reason)
            print_task(task, args.json)
            return 0


        if args.cmd == "review-queue":
            tasks = board.review_queue(reviewer=args.reviewer)
            if args.json:
                print(json.dumps([task_record(t) for t in tasks], ensure_ascii=False, indent=2))
            else:
                for task in tasks:
                    reviewer = task.meta.get("reviewer") or "unassigned"
                    print(f"{task.id}	{task.state}	{reviewer}	{task.title}	{task.path}")
            return 0 if tasks else 1

        if args.cmd == "review-start":
            task = board.review_start(args.id, args.reviewer)
            print_task(task, args.json)
            return 0

        if args.cmd == "review-checklist":
            print(board.review_checklist(args.id), end="")
            return 0

        if args.cmd == "review-comment":
            if args.file:
                text = Path(args.file).read_text(encoding="utf-8")
            elif args.text:
                text = args.text
            else:
                raise BoardError("Pass --text or --file")
            task = board.review_comment(args.id, args.reviewer, text, severity=args.severity, path=args.path)
            print_task(task, args.json)
            return 0

        if args.cmd == "review-approve":
            task = board.review_approve(args.id, args.reviewer, note=args.note, allow_blocking_comments=args.allow_blocking_comments)
            print_task(task, args.json)
            return 0

        if args.cmd == "review-request-changes":
            task = board.review_request_changes(args.id, args.reviewer, args.reason)
            print_task(task, args.json)
            return 0

        if args.cmd == "release":
            if args.dry_run:
                task = board.get(args.id)
                ok = task.state == "wip" and (not args.agent or task.meta.get("owner") == args.agent)
                print("Would release" if ok else "Would not release")
                return 0 if ok else 1
            task = board.release(args.id, args.agent)
            print_task(task, args.json)
            return 0

        if args.cmd == "block":
            if args.dry_run:
                task = board.get(args.id)
                ok = task.state in {"todo", "wip", "review"}
                print("Would block" if ok else "Would not block")
                return 0 if ok else 1
            task = board.block(args.id, args.agent, args.reason)
            print_task(task, args.json)
            return 0

        if args.cmd == "unblock":
            task = board.unblock(args.id, args.actor)
            print_task(task, args.json)
            return 0

        if args.cmd == "fail":
            if args.dry_run:
                task = board.get(args.id)
                ok = task.state != "done"
                print("Would fail" if ok else "Would not fail")
                return 0 if ok else 1
            task = board.fail(args.id, args.actor, args.reason)
            print_task(task, args.json)
            return 0

        if args.cmd == "split":
            data = yaml.safe_load(Path(args.file).read_text(encoding="utf-8")) or {}
            subtasks = data.get("subtasks")
            if not isinstance(subtasks, list):
                raise BoardError("Split file must contain a list named 'subtasks'")
            task = board.split(args.id, args.agent, subtasks)
            print_task(task, args.json)
            return 0

        if args.cmd == "depends":
            result = board.update_dependencies(
                args.id,
                add=args.depends_on,
                remove=args.remove,
                set_to=args.set_to,
                clear=args.clear,
                actor=args.actor,
                dry_run=args.dry_run,
            )
            if args.json:
                print(json.dumps(result, ensure_ascii=False, indent=2))
            else:
                if "after" in result:
                    status = "Would update" if args.dry_run else "Updated"
                    if not result.get("changed"):
                        status = "No dependency changes"
                    print(f"{status}: {result['task']}")
                    print("depends_on:")
                    for dep in result.get("after", []):
                        print(f"- {dep}")
                    if not result.get("after"):
                        print("- <none>")
                    if result.get("added"):
                        print("added: " + ", ".join(result["added"]))
                    if result.get("removed"):
                        print("removed: " + ", ".join(result["removed"]))
                else:
                    print(f"Dependencies for {result['task']}")
                    print("depends_on:")
                    deps = result.get("depends_on", [])
                    if deps:
                        for dep in deps:
                            mark = "done" if dep.get("satisfied") else dep.get("state")
                            print(f"- {dep['id']} [{mark}] {dep.get('title') or ''}".rstrip())
                    else:
                        print("- <none>")
                    dependents = result.get("dependents", [])
                    if dependents:
                        print("dependents:")
                        for item in dependents:
                            print(f"- {item['id']} [{item['state']}] {item['title']}")
            return 0

        if args.cmd == "note":
            if args.file:
                note_text = Path(args.file).read_text(encoding="utf-8")
            elif args.text:
                note_text = args.text
            else:
                raise BoardError("Pass --text or --file")
            task = board.append_note(args.id, args.actor, note_text)
            print_task(task, args.json)
            return 0

        if args.cmd == "context":
            print(board.task_context(args.id, include_done=args.include_done), end="")
            return 0

        if args.cmd == "git-start":
            task = board.git_start(args.id, args.agent, worktree=not args.no_worktree, base=args.base)
            print_task(task, args.json)
            return 0

        if args.cmd == "git-status":
            summary = board.git_summary(args.id)
            if args.json:
                print(json.dumps(summary, ensure_ascii=False, indent=2))
            else:
                print(f"Task: {summary['task']}")
                print(f"Branch: {summary.get('branch')}")
                print(f"Worktree: {summary.get('worktree')}")
                print("Changed files:")
                for path in summary.get("changed_files", []):
                    print(f"- {path}")
                violations = summary["guard"].get("violations", [])
                if violations:
                    print("Violations:")
                    for path in violations:
                        print(f"- {path}")
            return 0

        if args.cmd == "git-guard":
            report = board.git_guard(args.id)
            if args.json:
                print(json.dumps(report, ensure_ascii=False, indent=2))
            else:
                if report["violations"]:
                    print("Diff contains files outside affected_areas:")
                    for path in report["violations"]:
                        print(f"- {path}")
                else:
                    print("Git guard OK")
            return 1 if report["violations"] else 0

        if args.cmd == "git-commit":
            task = board.git_commit(args.id, args.agent, message=args.message, guard=not args.no_guard)
            print_task(task, args.json)
            return 0


        if args.cmd == "github-issue-preview":
            preview = board.github_issue_preview(args.id)
            if args.json:
                print(json.dumps(preview, ensure_ascii=False, indent=2))
            else:
                print(f"Title: {preview['title']}")
                print("Labels: " + ", ".join(preview["labels"]))
                print("\n" + preview["body"])
            return 0

        if args.cmd == "github-issue-create":
            result = board.github_create_issue(args.id, labels=args.label or None, dry_run=args.dry_run)
            print(json.dumps(result, ensure_ascii=False, indent=2) if args.json or args.dry_run else result.get("url", "Issue created"))
            return 0

        if args.cmd == "github-issue-link":
            task = board.github_link_issue(args.id, args.issue, url=args.url, actor=args.actor)
            print_task(task, args.json)
            return 0

        if args.cmd == "github-issue-import":
            result = board.github_import_issue(args.issue, task_id=args.task_id, priority=args.priority, dry_run=args.dry_run)
            if isinstance(result, dict):
                print(json.dumps(result, ensure_ascii=False, indent=2))
            else:
                print_task(result, args.json)
            return 0

        if args.cmd == "github-pr-preview":
            preview = board.github_pr_preview(args.id, title=args.title, draft=args.draft)
            if args.json:
                print(json.dumps(preview, ensure_ascii=False, indent=2))
            else:
                print(f"Title: {preview['title']}")
                print(f"Head: {preview.get('head')}")
                print(f"Draft: {preview.get('draft')}")
                print("\n" + preview["body"])
            return 0

        if args.cmd == "github-pr-create":
            result = board.github_pr_create(args.id, title=args.title, draft=args.draft, dry_run=args.dry_run)
            print(json.dumps(result, ensure_ascii=False, indent=2) if args.json or args.dry_run else result.get("url", "PR created"))
            return 0

        if args.cmd == "github-pr-link":
            task = board.github_link_pr(args.id, args.pr, url=args.url, actor=args.actor)
            print_task(task, args.json)
            return 0

        if args.cmd == "github-status":
            result = board.github_status(args.id, fetch=args.fetch)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0

        if args.cmd == "agent-loop":
            task = board.claim_next(
                args.agent,
                lease_minutes=args.lease_minutes,
                capabilities=set(args.capability) if args.capability else None,
            )
            if not task:
                print("No eligible task")
                return 1
            if args.git_start:
                task = board.git_start(task.id, args.agent, worktree=not args.git_no_worktree)
            command_root = board.root
            workspace = task.meta.get("workspace") if isinstance(task.meta.get("workspace"), dict) else {}
            if workspace.get("worktree"):
                command_root = (board.root / str(workspace["worktree"])).resolve()
            command = args.command.format(
                task=task.id,
                task_file=str(task.path),
                agent=args.agent,
                root=str(command_root),
                worktree=str(command_root),
            )
            proc = subprocess.run(command, cwd=command_root, shell=True, text=True, capture_output=True)
            transcript = []
            transcript.append(f"Command: `{command}`")
            transcript.append(f"Exit code: `{proc.returncode}`")
            if proc.stdout:
                transcript.append("\nStdout:\n```\n" + proc.stdout[-4000:] + "\n```")
            if proc.stderr:
                transcript.append("\nStderr:\n```\n" + proc.stderr[-4000:] + "\n```")
            board.append_note(task.id, args.agent, "\n".join(transcript))
            if proc.returncode != 0:
                if not args.no_release_on_fail:
                    board.release(task.id, args.agent)
                print(f"Command failed for {task.id}")
                return proc.returncode or 1
            if args.git_guard:
                report = board.git_guard(task.id)
                if report["violations"]:
                    if not args.no_release_on_fail:
                        board.release(task.id, args.agent)
                    print("Git guard failed for " + task.id + ": " + ", ".join(report["violations"]))
                    return 1
            if args.verify:
                verified = board.record_verification(task.id, agent=args.agent)
                if verified.meta.get("verification_status") != "passed":
                    if not args.no_release_on_fail:
                        board.release(task.id, args.agent)
                    print(f"Verification failed for {task.id}")
                    return 1
            if args.git_commit:
                task = board.git_commit(task.id, args.agent, guard=args.git_guard)
            if args.submit:
                task = board.submit(task.id, args.agent)
            print_task(task, args.json)
            return 0

        if args.cmd == "backup":
            path = board.backup_board(args.reason)
            print(f"Backup created: {path}")
            return 0

        if args.cmd == "validate-card":
            errors = board.validate_card_by_id(args.id)
            if errors:
                for error in errors:
                    print(f"ERROR: {error}")
                return 1
            print(f"{args.id} OK")
            return 0

        if args.cmd == "doctor":
            report = board.doctor(stale_lock_minutes=args.stale_lock_minutes)
            if args.json:
                print(json.dumps(report, ensure_ascii=False, indent=2))
            else:
                print("Board health: " + ("OK" if report["ok"] else "NEEDS ATTENTION"))
                for key in ["lint_errors", "stale_locks", "expired_wip", "recommendations"]:
                    if report[key]:
                        print(f"\n{key}:")
                        for item in report[key]:
                            print(f"- {item}")
            return 0 if report["ok"] else 1

        if args.cmd == "repair":
            result = board.repair(stale_lock_minutes=args.stale_lock_minutes, rename_cards=args.rename_cards, dry_run=args.dry_run)
            if args.json:
                print(json.dumps(result, ensure_ascii=False, indent=2))
            else:
                if result.get("backup"):
                    print(f"Backup: {result['backup']}")
                if result["actions"]:
                    print("Actions:")
                    for action in result["actions"]:
                        print(f"- {action}")
                else:
                    print("No repair actions")
                if result.get("remaining_lint_errors"):
                    print("Remaining lint errors:")
                    for error in result["remaining_lint_errors"]:
                        print(f"- {error}")
            return 0 if not result.get("remaining_lint_errors") else 1


        if args.cmd == "sim-init":
            created = create_demo_scenario(board, tasks=args.tasks)
            payload = {"created": created, "count": len(created)}
            if args.json:
                print(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                print(f"Created {len(created)} simulator tasks")
                for task_id in created:
                    print(f"- {task_id}")
            return 0

        if args.cmd == "simulate":
            agents = MultiAgentSimulator.default_agents(args.agents)
            simulator = MultiAgentSimulator(
                board,
                agents,
                seed=args.seed,
                auto_review=not args.no_auto_review,
                failure_rate=args.failure_rate,
            )
            report = simulator.run(steps=args.steps)
            if args.json:
                print(json.dumps(report, ensure_ascii=False, indent=2))
            else:
                print("Simulation complete")
                print(f"Total tasks: {report['status']['total']}")
                print("Actions:")
                for action, count in sorted(report["actions"].items()):
                    print(f"- {action}: {count}")
                print("States:")
                for state, count in report["status"]["by_state"].items():
                    print(f"- {state}: {count}")
            return 0

        if args.cmd == "metrics":
            metrics = board_metrics(board)
            if args.json:
                print(json.dumps(metrics, ensure_ascii=False, indent=2))
            else:
                print(f"Total tasks: {metrics['total_tasks']}")
                print(f"Eligible: {metrics['eligible']}")
                print("States:")
                for state, count in metrics["by_state"].items():
                    print(f"- {state}: {count}")
                print("Events:")
                for event, count in sorted(metrics["event_counts"].items()):
                    print(f"- {event}: {count}")
                if metrics["lint_errors"]:
                    print("Lint errors:")
                    for error in metrics["lint_errors"]:
                        print(f"- {error}")
            return 0 if not metrics["lint_errors"] else 1


        if args.cmd == "audit":
            if args.audit_cmd == "governance":
                if args.json:
                    print(json.dumps(governance_report(board), ensure_ascii=False, indent=2))
                else:
                    path = write_governance_report(board, Path(args.output) if args.output else None)
                    print(f"Governance report written: {path}")
                return 0
            if args.audit_cmd == "task":
                bundle = task_audit(board, args.id)
                if args.format == "md":
                    from .audit import render_task_audit_markdown
                    print(render_task_audit_markdown(bundle), end="")
                else:
                    print(json.dumps(bundle, ensure_ascii=False, indent=2))
                return 0
            if args.audit_cmd == "export":
                path = write_task_audit(board, args.id, Path(args.output) if args.output else None, fmt=args.format)
                print(f"Task audit written: {path}")
                return 0

        if args.cmd == "readiness":
            payload = readiness_report(
                board,
                agent=getattr(args, "agent", None),
                capabilities=getattr(args, "capability", []) or [],
                strict=getattr(args, "strict", False),
            )
            if args.readiness_cmd == "check":
                if args.format == "json" or args.json:
                    print(json.dumps(payload, indent=2, ensure_ascii=False))
                elif args.format == "md":
                    print(render_readiness_markdown(payload), end="")
                else:
                    status = "READY" if payload["ready"] else "NOT READY"
                    print(f"{status} - score {payload['score']}/100")
                    print(f"Tasks: {payload['summary']['tasks']} | Eligible: {payload['summary']['eligible']} | Blockers: {payload['summary']['blockers']} | Warnings: {payload['summary']['warnings']}")
                    for item in payload.get("blockers", []):
                        print(f"BLOCKER {item['name']}: {item['message']}")
                    for item in payload.get("warnings", []):
                        print(f"WARNING {item['name']}: {item['message']}")
                    if payload.get("recommendations"):
                        print("Recommendations:")
                        for rec in payload["recommendations"]:
                            print(f"- {rec}")
                return 0 if payload["ready"] else 1
            if args.readiness_cmd == "export":
                path = write_readiness_report(board, payload, Path(args.output) if args.output else None, fmt=args.format)
                print(f"Readiness report written: {path}")
                return 0 if payload["ready"] else 1


        if args.cmd == "runbook":
            if args.runbook_cmd == "checklist":
                if args.format == "json":
                    phases = RUNBOOK_PHASES if args.phase == "all" else [args.phase]
                    from .runbook import CHECKLISTS
                    print(json.dumps({phase: CHECKLISTS[phase] for phase in phases}, ensure_ascii=False, indent=2))
                else:
                    print(render_checklist(args.phase), end="")
                return 0
            if args.runbook_cmd == "generate":
                payload = runbook_payload(board, agent=args.agent, capabilities=args.capability, strict=args.strict)
                if args.print_output:
                    if args.format == "json":
                        print(json.dumps(payload, ensure_ascii=False, indent=2))
                    else:
                        print(render_runbook(payload), end="")
                else:
                    path = write_runbook(board, payload, Path(args.output) if args.output else None, fmt=args.format)
                    print(f"Runbook written: {path}")
                return 0

        if args.cmd == "adoption-kit":
            path = write_adoption_kit(board, Path(args.output) if args.output else None)
            print(f"Adoption kit written: {path}")
            return 0

        if args.cmd == "report":
            if args.json:
                print(json.dumps(observability_report(board), ensure_ascii=False, indent=2))
            else:
                path = write_report(board, Path(args.output) if args.output else None)
                print(f"Report written: {path}")
            return 0

        if args.cmd == "dashboard":
            path = write_dashboard(board, Path(args.output) if args.output else None)
            print(f"Dashboard written: {path}")
            return 0

        if args.cmd == "export":
            path = write_export(board, args.kind, Path(args.output) if args.output else None)
            print(f"Export written: {path}")
            return 0

        if args.cmd == "events":
            from .simulator import load_events
            items = load_events(board)[-args.limit:]
            if args.json:
                print(json.dumps(items, ensure_ascii=False, indent=2))
            else:
                for event in items:
                    print(json.dumps(event, ensure_ascii=False))
            return 0

        if args.cmd == "reconcile":
            changed = board.reconcile()
            if changed:
                print("Recovered: " + ", ".join(changed))
            else:
                print("No changes")
            return 0

        if args.cmd == "lint":
            errors = board.lint()
            if errors:
                for error in errors:
                    print(f"ERROR: {error}")
                return 1
            print("Board OK")
            return 0

        if args.cmd == "render":
            path = board.write_rendered_board()
            print(f"Rendered {path}")
            return 0

        if args.cmd == "graph":
            print(board.mermaid(), end="")
            return 0

        if args.cmd == "status":
            status = board.status()
            if args.json:
                print(json.dumps(status, ensure_ascii=False, indent=2))
            else:
                print(f"Total: {status['total']}")
                print(f"Eligible: {status['eligible']}")
                print(f"Lint errors: {status['lint_errors']}")
                for state, count in status["by_state"].items():
                    print(f"{state}: {count}")
            return 0

        if args.cmd == "show":
            task = board.get(args.id)
            print(task.path.read_text(encoding="utf-8"))
            return 0

    except BoardError as exc:
        print(f"boardctl: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"boardctl: unexpected error: {exc}", file=sys.stderr)
        return 3

    parser.error("Unknown command")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
