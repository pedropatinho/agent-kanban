from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any
import re

import yaml

FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", re.DOTALL)


@dataclass
class Task:
    path: Path
    state: str
    meta: dict[str, Any]
    body: str

    @property
    def id(self) -> str:
        return str(self.meta["id"])

    @property
    def title(self) -> str:
        return str(self.meta.get("title", self.id))

    @property
    def priority_rank(self) -> int:
        order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
        return order.get(str(self.meta.get("priority", "medium")).lower(), 2)

    @property
    def depends_on(self) -> list[str]:
        value = self.meta.get("depends_on") or []
        return [str(v) for v in value]

    @property
    def conflicts_with(self) -> list[str]:
        value = self.meta.get("conflicts_with") or []
        return [str(v) for v in value]


def parse_task(path: Path, state: str) -> Task:
    text = path.read_text(encoding="utf-8")
    match = FRONTMATTER_RE.match(text)
    if not match:
        raise ValueError(f"Task {path} is missing YAML frontmatter")
    meta_text, body = match.groups()
    meta = yaml.safe_load(meta_text) or {}
    if "id" not in meta:
        raise ValueError(f"Task {path} is missing required field: id")
    return Task(path=path, state=state, meta=meta, body=body)


def serialise_task(task: Task) -> str:
    meta_text = yaml.safe_dump(task.meta, sort_keys=False, allow_unicode=True).strip()
    body = task.body.lstrip("\n")
    return f"---\n{meta_text}\n---\n\n{body}"


def write_task(task: Task) -> None:
    task.path.write_text(serialise_task(task), encoding="utf-8")
