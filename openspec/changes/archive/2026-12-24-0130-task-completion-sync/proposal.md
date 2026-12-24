# 0130 — Shared completion of a linked block and its item

## Why

A block added from a Todoist or Habitica item was linked but not in step with it: completing the block left the item open. See #409 and [docs/features/0130_PLAN.md](../../../../docs/features/0130_PLAN.md). This change covers PR 2.

## What Changes

- Checking or unchecking a linked block completes or reopens its item, also after Undo, a panel tick or an AI chat change.
- A failure keeps the block as it is and shows an error with Retry.
- Ticking a linked item in its panel completes the block.

## Capabilities

- `schedules/task-sync`: ADDED server side of the sync.
- `frontend/external-sources`: ADDED client side; MODIFIED link badge.

## Impact

One additive migration (`schedules.0014`). No new dependency.
