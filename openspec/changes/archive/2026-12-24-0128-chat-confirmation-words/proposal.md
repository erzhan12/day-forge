# 0128 — Tighten AI chat confirmations

## Why

A lone "go", "fine", "ahead" or "равно" counts as a yes and can apply a saved proposal (YER-232). A proposal whose duration contradicts its interval rejects every "yes" with 409 (found while checking YER-254). See [docs/features/0128_PLAN.md](../../../../docs/features/0128_PLAN.md).

## What Changes

- Those four words confirm only in a pair such as "go ahead" or "всё равно", or beside a real confirmation.
- A newly saved add with a contradictory duration keeps its interval and drops the duration.
- A reopened confirmed add takes its duration from the confirmed interval.
- Tests for several confirmed adds (YER-251) and for provider calls and rate-limit tokens (YER-232).

## Capabilities

- `ai/chat-intents`: MODIFIED confirmation requirement.
- `ai/chat-mutations`: MODIFIED replay guard requirement.

## Impact

Backend chat only. No model, migration, frontend or dependency change.
