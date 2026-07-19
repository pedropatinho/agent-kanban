---
id: TASK-GOOD-BUGFIX
title: Fix refresh token rotation
type: task
priority: high
parent: null
depends_on: []
conflicts_with: []
required_capabilities:
  - debugging
owner: null
lease_expires: null
attempt: 0
created_at: 2026-07-18T10:00:00Z
updated_at: 2026-07-18T10:00:00Z
affected_areas:
  - src/auth/
  - tests/auth/
verification:
  - uv run pytest tests/auth
verification_status: null
---

## Symptom

Token refresh fails after the access token expires, even when the refresh token is still valid.

## Reproduction steps

1. Log in.
2. Wait for the access token to expire.
3. Call the refresh endpoint with a valid refresh token.

## Suspected cause

Validation reuses the access-token path and rejects expired tokens too early.

## Expected fix

Separate access-token validation from refresh-token validation.

## Acceptance criteria

- [ ] Valid refresh tokens issue a new access token.
- [ ] Expired refresh tokens are rejected.
- [ ] A regression test exists.

## Regression test

- [ ] The test fails before the fix and passes afterwards.

## Out of scope

- Changing the login endpoint.
- Adding session management.
