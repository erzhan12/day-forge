# 0126 — Chat input queue

## Why

The composer is disabled while a chat turn is in flight, so several thoughts in a row cannot be captured (issue #230). See [docs/features/0126_PLAN.md](../../../../docs/features/0126_PLAN.md).

## What Changes

- Input during a turn joins an in-memory queue of up to five messages, sent in order.
- The queue pauses on an AI question, a definite failure (Retry, Skip), an unconfirmed result (Recover, Discard) and a full transcript (New chat).
- Clear, page visits, Logout, reload and tab close ask before discarding queued messages.
- A failed reconcile reload can be repeated, so the page no longer stays locked until a full reload.
- The chat endpoint adds `code: "chat_transcript_limit"` to the two whole-transcript 400 errors.

## Capabilities

- `frontend/chat-ui`: ADDED queue, pause, new chat and leaving requirements; MODIFIED reset, Clear, durable request, pending intent, surfaces, composer and mobile requirements.
- `frontend/schedule-page`: MODIFIED reconcile requirement.
- `ai/chat`: MODIFIED transcript validation requirement.

## Impact

Frontend, plus one additive response field. No model, migration or dependency change.
