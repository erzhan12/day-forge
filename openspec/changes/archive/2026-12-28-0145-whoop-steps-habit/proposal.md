# 0145 — habit-reward completion from WHOOP steps

## Why

A daily step goal should complete a habit in habit-reward without an external bot (#461). Day Forge already reads WHOOP steps (0144) and sends completions to habit-reward (0131). Design and trade-offs: [docs/features/0145_PLAN.md](../../../../docs/features/0145_PLAN.md).

## What Changes

- A user can pair one WHOOP step goal with a habit ID in Settings.
- The habit-reward worker reads the steps of today and yesterday and sends the day once the goal is reached.
- The dates on which the goal was reached are stored and sent. The number of steps is not. This is an exception to the WHOOP retention rule, approved by the owner.

## Capabilities

- `integrations/habit-reward`: ADDED step goal, its privacy, failures and settings; MODIFIED careful sending and failures.
- `integrations/whoop`: ADDED settled steps; MODIFIED data retention.
- `platform/legal-pages`: MODIFIED habit-reward disclosure.

## Impact

One additive migration, the worker, the habit-reward API and its Settings section, the privacy page. No package, setting, secret or OAuth scope change.
