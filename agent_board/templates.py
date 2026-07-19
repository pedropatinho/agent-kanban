from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class TaskTemplate:
    name: str
    description: str
    type: str
    required_capabilities: tuple[str, ...]
    body: str
    verification: tuple[str, ...] = ()


DEFAULT_ACCEPTANCE = "- [ ] The change satisfies the specification.\n- [ ] Validation evidence is recorded.\n- [ ] The task scope was respected."

TEMPLATES: dict[str, TaskTemplate] = {
    "feature": TaskTemplate(
        name="feature",
        description="Small new feature or vertical product slice.",
        type="task",
        required_capabilities=("backend",),
        body="""## Context

{context}

## Specification

{specification}

## Acceptance criteria

{acceptance}

## Out of scope

{out_of_scope}

## Implementation notes

{implementation_notes}
""",
    ),
    "bugfix": TaskTemplate(
        name="bugfix",
        description="Defect fix with reproduction steps, suspected cause, and regression test.",
        type="task",
        required_capabilities=("debugging",),
        body="""## Sintoma

{symptom}

## Reproduction steps

{reproduction}

## Suspected cause

{suspected_cause}

## Expected fix

{specification}

## Acceptance criteria

{acceptance}

## Regression test

{regression_test}

## Out of scope

{out_of_scope}
""",
    ),
    "test": TaskTemplate(
        name="test",
        description="Add or improve test coverage without changing production behaviour.",
        type="task",
        required_capabilities=("testing",),
        body="""## Objective

{context}

## Behaviour to cover

{specification}

## Acceptance criteria

{acceptance}

## Constraints

- [ ] Do not change production behaviour, except where necessary for injection or observability.
- [ ] Keep tests deterministic.

## Out of scope

{out_of_scope}
""",
        verification=("pytest",),
    ),
    "docs": TaskTemplate(
        name="docs",
        description="Documentation change with a verifiable outcome.",
        type="task",
        required_capabilities=("documentation",),
        body="""## Target audience

{audience}

## Context

{context}

## Required documentation change

{specification}

## Acceptance criteria

{acceptance}

## Out of scope

{out_of_scope}
""",
    ),
    "refactor": TaskTemplate(
        name="refactor",
        description="Refactor with no observable functional change.",
        type="task",
        required_capabilities=("refactoring",),
        body="""## Context

{context}

## Technical problem

{technical_problem}

## Expected refactor

{specification}

## Functional invariants

- [ ] Public behaviour is preserved.
- [ ] Existing tests continue to pass.

## Acceptance criteria

{acceptance}

## Out of scope

{out_of_scope}
""",
    ),
    "research": TaskTemplate(
        name="research",
        description="Exploratory task that produces a decision, plan, or decomposition.",
        type="research",
        required_capabilities=("analysis",),
        body="""## Question

{question}

## Context

{context}

## Expected output

{specification}

## Acceptance criteria

{acceptance}

## Constraints

{constraints}

## Out of scope

{out_of_scope}
""",
    ),
}


DEFAULT_VARS: dict[str, str] = {
    "context": "Describe the context needed for an agent to execute the task without ambiguity.",
    "specification": "Describe the expected outcome in a verifiable way.",
    "acceptance": DEFAULT_ACCEPTANCE,
    "out_of_scope": "- [ ] Changes not explicitly mentioned in this card.",
    "implementation_notes": "Record decisions, risks, or points of attention.",
    "symptom": "Describe the observed behaviour.",
    "reproduction": "1. ...\n2. ...\n3. ...",
    "suspected_cause": "Describe the suspected cause or write `unknown`.",
    "regression_test": "- [ ] There is a test that fails before the fix and passes after it.",
    "audience": "Documentation readers.",
    "technical_problem": "Describe the technical debt or coupling to reduce.",
    "question": "State the question to answer.",
    "constraints": "List relevant constraints.",
}


def render_template(name: str, variables: dict[str, str] | None = None) -> tuple[dict[str, Any], str]:
    try:
        template = TEMPLATES[name]
    except KeyError as exc:
        raise KeyError(f"Unknown template: {name}") from exc
    values = dict(DEFAULT_VARS)
    values.update(variables or {})
    meta = {
        "type": template.type,
        "required_capabilities": list(template.required_capabilities),
        "verification": list(template.verification),
        "template": name,
    }
    return meta, template.body.format(**values)
