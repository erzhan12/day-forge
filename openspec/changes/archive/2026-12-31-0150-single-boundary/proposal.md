# 0150 — change only the start or end of a block in chat

## Why

"Change the start of Busy to 15:35" made the model ask for the end, and "change only the start" was then refused as outside the pending request (#480). See [docs/features/0150_PLAN.md](../../../docs/features/0150_PLAN.md).

## What Changes

- The prompt says that changing one boundary is a `resize` with that field and needs no question.
- An answer that repeats the saved boundary keeps the block's other one.

## Capabilities

- `ai/chat-intents`: ADDED unchanged boundary in an answer.

## Impact

Backend only. No migrations, packages or settings.
