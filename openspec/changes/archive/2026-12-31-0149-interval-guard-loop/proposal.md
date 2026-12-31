# 0149 — chat question loop on "до 2100"

## Why

"до 2100" was read as "before a block", so the chat asked which block, again and again (#479). See [docs/features/0149_PLAN.md](../../../docs/features/0149_PLAN.md).

## What Changes

- A clock without a colon after a relation word is a time.
- "до" after a start time is the end of an interval.
- A repeated "which block?" question says what answers it.

## Capabilities

- `ai/chat-mutations`: MODIFIED relative add guard.

## Impact

Backend only. No migrations, packages or settings.
