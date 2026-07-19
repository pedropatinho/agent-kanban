from __future__ import annotations

from typing import Any

TASK_CARD_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": "https://example.invalid/agent-kanban/task-card.schema.json",
    "title": "Agent Kanban Task Card",
    "type": "object",
    "required": [
        "schema_version", "id", "title", "type", "priority", "depends_on", "conflicts_with",
        "required_capabilities", "affected_areas", "verification", "attempt",
        "created_at", "updated_at",
    ],
    "properties": {
        "schema_version": {"type": ["integer", "string"], "enum": [1, "1"]},
        "id": {"type": "string", "pattern": "^[A-Za-z][A-Za-z0-9_-]*-[A-Za-z0-9_-]+$"},
        "title": {"type": "string", "minLength": 3},
        "type": {"type": "string", "enum": ["task", "composite", "research", "decision", "spike"]},
        "priority": {"type": "string", "enum": ["critical", "high", "medium", "low"]},
        "parent": {"type": ["string", "null"]},
        "depends_on": {"type": "array", "items": {"type": "string"}, "uniqueItems": True},
        "conflicts_with": {"type": "array", "items": {"type": "string"}, "uniqueItems": True},
        "required_capabilities": {"type": "array", "items": {"type": "string"}, "uniqueItems": True},
        "affected_areas": {"type": "array", "items": {"type": "string"}, "uniqueItems": True},
        "verification": {"type": "array", "items": {"type": "string"}},
        "owner": {"type": ["string", "null"]},
        "lease_expires": {"type": ["string", "null"], "format": "date-time"},
        "attempt": {"type": "integer", "minimum": 0},
        "created_at": {"type": "string", "format": "date-time"},
        "updated_at": {"type": "string", "format": "date-time"},
        "children": {"type": "array", "items": {"type": "string"}, "uniqueItems": True},
        "template": {"type": "string"},
        "workspace": {"type": "object"},
    },
    "additionalProperties": True,
}
