# 0134 — Mobile edit sheet checks

## Why

Clearing only the title closed the phone edit sheet without a message, and a time edge resent after a background move could be trimmed to the day window without a warning (#400). See [docs/features/0134_PLAN.md](../../../../docs/features/0134_PLAN.md).

## What Changes

- Saving a blank title always shows the error and keeps the sheet open.
- When times are sent, both edges are checked against the live block, as the server does.

## Capabilities

- `frontend/mobile-schedule`: MODIFIED mobile edit sheet.

## Impact

Frontend only. No API or migration change.
