# 0127 — Edit time and category in the mobile edit sheet

## Why

On the phone the edit sheet changes only the title, so a block's length or category cannot be edited by hand (issue #333). See [docs/features/0127_PLAN.md](../../../../docs/features/0127_PLAN.md).

## What Changes

- The sheet edits title, start, end and category in one save; moving Start keeps the length.
- Overlaps and times outside the day window show an error and write nothing.
- A saved edit, a rename included, shows a `Block updated · Undo` toast.

## Capabilities

- `frontend/mobile-schedule`: MODIFIED edit sheet and block row requirements.
- `frontend/undo-and-drag`: MODIFIED mobile Undo toast requirement.

## Impact

Frontend only. No API, model, migration or dependency change.
