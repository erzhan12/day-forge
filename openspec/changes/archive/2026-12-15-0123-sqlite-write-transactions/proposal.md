# 0123 — SQLite write transactions outside the schedule executor

## Why

Read-then-write transactions outside the schedule mutation executor (integration connects, OAuth callbacks, token persistence, the travel-rule swap) start with SQLite's deferred `BEGIN`. When another connection commits between their first read and first write, the write fails at once with `database is locked` and the request returns 500 (issue #223). See [docs/features/0123_PLAN.md](../../../docs/features/0123_PLAN.md).

## What Changes

- `common.db.write_transaction()` starts the outermost transaction with `BEGIN IMMEDIATE` on SQLite, so a competing writer waits for the busy timeout instead of failing.
- The integration connect views, the Google and WHOOP callbacks and token persistence, and the shared reorder swap use it.
- The SQLite busy timeout is set explicitly to 5 seconds.

## Capabilities

- `schedules/revisions`: ADDED writer reservation for transactions outside the executor.

## Impact

Backend only. No API shape, model or migration change. Read-only transactions are unchanged.
