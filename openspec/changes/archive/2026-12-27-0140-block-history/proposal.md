# 0140 — block change history

## Why

Nothing records how a plan changes, and Undo replaces every block of the day, so IDs and `created_at` cannot be trusted (#446). See [docs/features/0140_PLAN.md](../../../docs/features/0140_PLAN.md), part 1.

## What Changes

- Every accepted block change is recorded with its source, time and values before and after.
- Undo keeps the ID and creation time of blocks.
- The privacy page discloses the history.

## Capabilities

- `schedules/revisions`: ADDED block change history and identity through Undo, MODIFIED restore.
- `platform/legal-pages`: ADDED change history disclosure.

## Impact

One additive migration (`schedules` 0015). No package, setting or API field.
