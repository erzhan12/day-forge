# 0136 — Copy an unconfirmed chat request

## Why

Discard drops the text of an unconfirmed AI request and, on purpose, does not put it back into the input, so the user has to retype it (#379). See [docs/features/0136_PLAN.md](../../../../docs/features/0136_PLAN.md).

## What Changes

- A "Copy text" button sits next to Discard while an unconfirmed request typed by the user is stored.

## Capabilities

- `frontend/chat-ui`: ADDED copying an unconfirmed request.

## Impact

Frontend only. No API or migration change. Discard itself is unchanged.
