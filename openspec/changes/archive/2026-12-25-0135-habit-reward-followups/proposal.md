# 0135 — habit-reward sync follow-ups

## Why

Small findings from the reviews of feature 0131 were deferred to #416. See [docs/features/0135_PLAN.md](../../../../docs/features/0135_PLAN.md).

## What Changes

- Live reads of the Habitica item list are limited to 120 an hour per user.
- Resuming an active pair changes nothing and needs no Habitica account; resuming is refused while the feature is off.
- The scheduled run starts every 5 minutes including its own duration, and the interval is no longer configurable. An expired mark stays expired. The specified behavior is the same.

## Capabilities

- `integrations/habit-reward`: ADDED limits per user, MODIFIED pair management.

## Impact

Backend only. `HABIT_REWARD_INTERVAL_SECONDS`, which no deployment sets, is removed. No migration.
