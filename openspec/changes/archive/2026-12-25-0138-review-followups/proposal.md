# 0138 — small review follow-ups

## Why

Small findings from the reviews of #438, #436 and #407 were deferred to #439, #437 and #408. See [docs/features/0138_PLAN.md](../../../../docs/features/0138_PLAN.md).

## What Changes

- A habit-reward pair that is a duplicate or over the limit of 100 is refused before the live Habitica read.
- Scenarios for two existing behaviors: the 5-minute period includes the run's duration, and an expired mark stays expired.

## Capabilities

- `integrations/habit-reward`: MODIFIED careful sending, pair management, scheduled runs, limits per user.

## Impact

Backend only. No migration, package or setting. The backup, WHOOP test and restore runbook items do not change specified behavior.
