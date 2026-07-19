# Task Authoring

This guide explains how to write task cards that coding agents can execute without guessing intent.

## Principles

A good card should include:

- enough context to understand the problem;
- a verifiable specification;
- acceptance criteria with checkboxes;
- `affected_areas` to constrain the diff;
- `verification` commands whenever possible;
- explicit dependencies in `depends_on`.

Avoid vague cards such as "improve auth" or "clean up tests". Prefer cards with a narrow outcome and clear evidence of completion.

## Available templates

Included templates:

- `feature`
- `bugfix`
- `test`
- `docs`
- `refactor`
- `research`

List them with:

```bash
boardctl templates
boardctl templates bugfix
```

## Create from a template

```bash
boardctl create-from-template TASK-0100 "Fix refresh token rotation" \
  --template bugfix \
  --var 'symptom=A valid refresh token is rejected after the access token expires.' \
  --var 'reproduction=1. Log in\n2. Wait for the access token to expire\n3. Call the refresh endpoint' \
  --var 'specification=Valid refresh tokens must issue a new access token.' \
  --affected-area src/auth/ \
  --affected-area tests/auth/ \
  --verification 'uv run pytest tests/auth'
```

## Schema validation

```bash
boardctl schema > task-card.schema.json
boardctl validate-card TASK-0100
```

The `schema` command exports JSON Schema for integration with editors, CI, or external tooling.

## Card quality

```bash
boardctl quality TASK-0100
```

The score is heuristic. It does not replace human review, but it helps detect cards that are too vague, lack acceptance criteria, omit affected areas, or have no verification command.
