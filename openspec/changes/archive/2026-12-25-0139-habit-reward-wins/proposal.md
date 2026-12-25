# 0139 — show habit-reward wins

## Why

habit-reward answers a completion with the result of its reward draw, and Day Forge drops it (#444). See [docs/features/0139_PLAN.md](../../../docs/features/0139_PLAN.md).

## What Changes

- The result is stored with the delivery; an unknown one stays unknown.
- The Habitica panel lists the results of the viewed day, and Settings adds the result to each pair's last line.

## Capabilities

- `integrations/habit-reward`: ADDED reward result, MODIFIED visible state.
- `frontend/external-sources`: ADDED habit-reward results of the day.

## Impact

One additive migration (`habit_reward_sync` 0003), two API fields, the privacy page. No package, setting or extra request.
