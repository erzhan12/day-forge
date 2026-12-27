# 0140 — block history, review fixes

## Why

The review of #447 found two gaps that stable block IDs open: Undo of a swap of two look-alike blocks did nothing, and a drop could overwrite an Undo made during the drag. See [docs/features/0140_PLAN.md](../../../docs/features/0140_PLAN.md).

## What Changes

- A restore is a no-op only if the blocks also keep their places.
- A drop is aborted when the dragged block itself changed.
- The privacy page names every kept detail.

## Capabilities

- `schedules/revisions`, `frontend/undo-and-drag`, `platform/legal-pages`: MODIFIED.

## Impact

No migration, setting or API field.
