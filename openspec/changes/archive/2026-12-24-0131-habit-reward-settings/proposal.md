# 0131 — Settings and worker for habit-reward

## Why

The sender from [0131-habit-reward-delivery](../2026-12-24-0131-habit-reward-delivery/proposal.md) has no way to create pairs and nothing runs it. See #414 and [docs/features/0131_PLAN.md](../../../../docs/features/0131_PLAN.md). This change covers PR 2.

## What Changes

- Settings section and API for the habit-reward key and the pairs.
- A production service that runs the sender every 5 minutes.
- A hint to open Habitica while it still shows the previous day.
- Privacy page: what is stored and sent.

## Capabilities

- `integrations/habit-reward`: ADDED.
- `platform/legal-pages`: ADDED.
- `frontend/external-sources`: ADDED.

## Impact

One additive migration (two nullable columns), one more container on the server (memory limit 200 MB). No new dependency.
