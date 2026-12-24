# 0131 — Send Habitica completions to habit-reward

## Why

A habit done in Habitica has to be marked again in habit-reward. See #414 and [docs/features/0131_PLAN.md](../../../../docs/features/0131_PLAN.md). This change covers PR 1: the sender. Settings and the scheduled worker follow in a separate change, so no pair can be created yet.

## What Changes

- Storage for an encrypted habit-reward API key, pairs of Habitica item and habit ID, and one delivery per pair and date.
- A command that reads the history of paired items and sends new completions.
- A Daily ticked from Day Forge is recorded for the user's today.

## Capabilities

- `integrations/habit-reward`: ADDED.

## Impact

New app `habit_reward_sync` with one additive migration, and the optional setting `HABIT_REWARD_ENCRYPTION_KEY`. No new dependency.
