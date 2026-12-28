# 0146 — Habitica Daily health

## Why

Habitica rates every Daily with a `value` and counts its `streak`, and Day Forge drops both (#462). See [docs/features/0146_PLAN.md](../../../docs/features/0146_PLAN.md).

## What Changes

- The Habitica tasks response has `value` and `streak` for Dailies.
- The Habitica panel marks a Daily with a rail in the colour of its value tier, shows its streak, and names both in hidden text and a tooltip.

## Capabilities

- `integrations/habitica`: MODIFIED task shape, ADDED Daily health fields.
- `frontend/external-sources`: ADDED Daily health and streak.

## Impact

Two API fields and eight colour tokens. No migration, package, setting or extra request.
