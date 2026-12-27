# 0141 — block IDs in Undo stay unique

## Why

Review findings of #447 were deferred to #448. After a rebuild of the block table SQLite can give a deleted block's ID to a new one; Undo then fails or changes the wrong block. See [docs/features/0141_PLAN.md](../../../../docs/features/0141_PLAN.md).

## What Changes

- Every `migrate` raises the block ID counter to the highest ID in the history.
- A restore inserts the blocks with a known ID first.
- The spec names the existing no-op of a restore without proofs.

## Capabilities

- `schedules/revisions`: ADDED unique block IDs; MODIFIED restore identity and change history.

## Impact

Backend only. No migration, package or setting.
