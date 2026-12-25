# 0137 — WHOOP refresh lock outlasts token saving

## Why

Saving a rotated WHOOP token can take about 15.3 s under SQLite contention. The refresh lock could expire first, so a second request sent the old refresh token and reported a false reconnect (#385). See [docs/features/0137_PLAN.md](../../../../docs/features/0137_PLAN.md).

## What Changes

- The refresh lock lives for the provider timeout plus a 20 s save budget (30 s by default, was 15 s).
- Other requests still wait up to the provider timeout plus 5 s, then fail as transient.

## Capabilities

- `integrations/whoop`: MODIFIED single-flight token refresh.

## Impact

Backend only. No API, migration, package or setting change.
