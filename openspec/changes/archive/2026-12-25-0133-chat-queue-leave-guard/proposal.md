# 0133 — Chat queue leave guard follow-ups

## Why

Older browsers do not ask before a reload or tab close unless `event.returnValue` is set, so queued chat messages can be lost without a warning. What happens on a second leave attempt while the dialog is open was not specified (#398). See [docs/features/0133_PLAN.md](../../../../docs/features/0133_PLAN.md).

## What Changes

- The unload handler also sets `event.returnValue`.
- The latest leave attempt wins; this is the existing behavior, now specified and tested.

## Capabilities

- `frontend/chat-ui`: MODIFIED leaving with queued messages.

## Impact

Frontend behavior only. The backend gets a comment. No API or migration change.
