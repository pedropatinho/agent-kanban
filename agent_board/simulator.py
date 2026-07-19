from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
import json
import random

from .board import Board, STATES
from .errors import BoardError


DEFAULT_CAPABILITIES = ["backend", "frontend", "test", "docs", "security"]


@dataclass
class SimAgent:
    id: str
    capabilities: set[str] = field(default_factory=set)


@dataclass
class SimulationEvent:
    step: int
    agent: str
    action: str
    task: str | None = None
    detail: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "step": self.step,
            "agent": self.agent,
            "action": self.action,
            "task": self.task,
            "detail": self.detail,
        }


class MultiAgentSimulator:
    """A small deterministic simulator for stress-testing board mechanics.

    The simulator is intentionally conservative: it uses the public Board API
    rather than directly editing cards. It is therefore useful as an integration
    test for eligibility, WIP limits, review flow and dependency unblocking.
    """

    def __init__(
        self,
        board: Board,
        agents: list[SimAgent],
        *,
        seed: int = 1,
        auto_review: bool = True,
        failure_rate: float = 0.0,
    ):
        self.board = board
        self.agents = agents
        self.rng = random.Random(seed)
        self.auto_review = auto_review
        self.failure_rate = max(0.0, min(1.0, failure_rate))
        self.events: list[SimulationEvent] = []

    @classmethod
    def default_agents(cls, count: int) -> list[SimAgent]:
        agents: list[SimAgent] = []
        for i in range(1, count + 1):
            caps = {DEFAULT_CAPABILITIES[(i - 1) % len(DEFAULT_CAPABILITIES)]}
            # Every second agent can handle tests/docs too, which increases
            # eligibility variety without making every agent identical.
            if i % 2 == 0:
                caps.add("test")
            if i % 3 == 0:
                caps.add("docs")
            agents.append(SimAgent(id=f"sim-agent-{i:02d}", capabilities=caps))
        return agents

    def run(self, steps: int = 50) -> dict[str, Any]:
        for step in range(1, steps + 1):
            progressed = False
            for agent in self.agents:
                progressed = self._tick_agent(step, agent) or progressed
            self.board.unblock_waiting()
            if not progressed and not self._has_agent_eligible_work():
                self.events.append(SimulationEvent(step, "simulator", "idle", detail="no eligible work for configured agents"))
                break
        return self.report()

    def _has_agent_eligible_work(self) -> bool:
        for agent in self.agents:
            if self.board.eligible_tasks(capabilities=agent.capabilities, agent=agent.id):
                return True
        return False

    def _tick_agent(self, step: int, agent: SimAgent) -> bool:
        # Finish existing WIP first.
        wip = [t for t in self.board.all_tasks() if t.state == "wip" and t.meta.get("owner") == agent.id]
        if wip:
            task = sorted(wip, key=lambda t: t.id)[0]
            if self.rng.random() < self.failure_rate:
                self.board.release(task.id, agent.id)
                self.events.append(SimulationEvent(step, agent.id, "release", task.id, "simulated failure"))
                return True
            self.board.record_verification(task.id, agent=agent.id, commands=["simulated-verification"], run=False)
            self.board.submit(task.id, agent.id)
            self.events.append(SimulationEvent(step, agent.id, "submit", task.id))
            return True

        # Review one submitted task if configured. Reviewers are simulated as the
        # same pool of agents but with a different actor string.
        if self.auto_review:
            reviewable = sorted(self.board.review_queue(), key=lambda t: (t.priority_rank, t.id))
            if reviewable:
                task = reviewable[0]
                self.board.review_approve(task.id, reviewer=f"{agent.id}-reviewer", note="Simulated approval", allow_blocking_comments=True)
                self.events.append(SimulationEvent(step, agent.id, "approve", task.id))
                return True

        # Claim new work.
        task = self.board.claim_next(agent.id, capabilities=agent.capabilities)
        if task:
            self.events.append(SimulationEvent(step, agent.id, "claim", task.id))
            return True
        self.events.append(SimulationEvent(step, agent.id, "wait", detail="no eligible task for capabilities"))
        return False

    def report(self) -> dict[str, Any]:
        status = self.board.status()
        actions: dict[str, int] = {}
        per_agent: dict[str, dict[str, int]] = {}
        for event in self.events:
            actions[event.action] = actions.get(event.action, 0) + 1
            per_agent.setdefault(event.agent, {})[event.action] = per_agent.setdefault(event.agent, {}).get(event.action, 0) + 1
        return {
            "status": status,
            "actions": actions,
            "per_agent": per_agent,
            "events": [event.as_dict() for event in self.events],
        }


def create_demo_scenario(board: Board, *, tasks: int = 12) -> list[str]:
    """Create a deterministic board scenario for simulator demos."""
    board.init()
    created: list[str] = []
    for i in range(1, tasks + 1):
        task_id = f"SIM-{i:04d}"
        if task_id in board.by_id():
            continue
        cap = DEFAULT_CAPABILITIES[(i - 1) % len(DEFAULT_CAPABILITIES)]
        depends_on: list[str] = []
        if i > 3 and i % 3 == 0:
            depends_on = [f"SIM-{i-2:04d}"]
        affected = [f"src/module_{(i - 1) % 4}/"]
        board.create(
            task_id,
            f"Simulated task {i}",
            priority="high" if i % 5 == 0 else "medium",
            required_capabilities=[cap],
            affected_areas=affected,
            depends_on=depends_on,
            verification=["true"],
            body=(
                "## Context\n\n"
                "Synthetic simulator task.\n\n"
                "## Specification\n\n"
                f"Exercise capability `{cap}` and affected area `{affected[0]}`.\n\n"
                "## Acceptance criteria\n\n"
                "- [ ] Simulated verification passes.\n"
            ),
        )
        created.append(task_id)
    return created


def load_events(board: Board) -> list[dict[str, Any]]:
    board.ensure()
    if not board.events_path.exists():
        return []
    events: list[dict[str, Any]] = []
    for line in board.events_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            events.append({"event": "invalid_event_line", "raw": line})
    return events


def board_metrics(board: Board) -> dict[str, Any]:
    tasks = board.all_tasks()
    events = load_events(board)
    by_state = {state: 0 for state in STATES}
    priorities: dict[str, int] = {}
    owners: dict[str, int] = {}
    verification = {"passed": 0, "failed": 0, "missing": 0}
    for task in tasks:
        by_state[task.state] += 1
        priority = str(task.meta.get("priority", "medium"))
        priorities[priority] = priorities.get(priority, 0) + 1
        owner = task.meta.get("owner")
        if owner:
            owners[str(owner)] = owners.get(str(owner), 0) + 1
        status = task.meta.get("verification_status")
        if status == "passed":
            verification["passed"] += 1
        elif status == "failed":
            verification["failed"] += 1
        else:
            verification["missing"] += 1

    event_counts: dict[str, int] = {}
    actor_counts: dict[str, int] = {}
    for event in events:
        name = str(event.get("event", "unknown"))
        event_counts[name] = event_counts.get(name, 0) + 1
        actor = event.get("actor")
        if actor:
            actor_counts[str(actor)] = actor_counts.get(str(actor), 0) + 1

    return {
        "total_tasks": len(tasks),
        "by_state": by_state,
        "priorities": priorities,
        "owners": owners,
        "verification": verification,
        "eligible": len(board.eligible_tasks()),
        "lint_errors": board.lint(),
        "event_counts": event_counts,
        "actor_counts": actor_counts,
    }
