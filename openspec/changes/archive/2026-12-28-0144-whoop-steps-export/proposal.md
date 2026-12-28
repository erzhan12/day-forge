# 0144 — WHOOP step count as JSON

## Why

An external bot routine needs the day's WHOOP steps to complete a habit in habit-reward. The WHOOP export returns only a Markdown summary without steps (#458). Design and trade-offs: [docs/features/0144_PLAN.md](../../../../docs/features/0144_PLAN.md).

## What Changes

- `GET /api/export/whoop/<date>/?format=json` returns the day's step count with the ID, state and assigned date of its WHOOP cycle.
- An unsupported `format` is refused with 400; it was ignored before.
- The Markdown summary, its WHOOP calls and the MCP tool stay the same.

## Capabilities

- `integrations/whoop`: MODIFIED export route, ADDED step selection and null handling.

## Impact

Backend route, WHOOP client and day mapping; the text of the privacy page and the token panel. No migration, package, setting or OAuth scope change.
