# 0122 — Chat confirmations and explicit times (YER-230)

## Why

On 07.12 at about 20:07 the chat asked three questions instead of adding "English at 20:05–20:30" next to Music, then refused the user's "add anyway". The model treated a past start and a missing default gap as blockers, a confirmation typo ("add anywhay") was restarted as a new command and became a block titled "anyway", and the replay guard counted English[3] as an earlier apply of English[4]. See [docs/features/0122_PLAN.md](../../../docs/features/0122_PLAN.md).

## What Changes

- A short confirmation ("yes", "ok", "sure", "anyway", "add anyway", one-typo variants) during an open pending question is never restarted as a new command. A saved proposal that only awaits confirmation is applied from the server-owned scope without a provider call.
- An explicit time or range is applied: a past start or a missing default gap is a soft note in `explanation`, not a question (prompt rule 13).
- The replay guard uses the preceding ask as evidence for a confirmation, accepts the exact numbered title that ask named even without `applied_add_block_ids`, and rejects a title made only of confirmation words.
- A statement plus one question in `explanation` is promoted to `ask`; a question with pending work labelled `read` keeps its ask; a `read` reply during a pending question repeats the saved question.

## Capabilities

- `ai/chat`: MODIFIED question recovery and intent decision field.
- `ai/chat-intents`: ADDED confirmation replies to a pending question.
- `ai/chat-mutations`: MODIFIED replay guard around asks and errors; ADDED explicit times are applied.

## Impact

Backend chat only (`backend/ai/`). No API shape, model or migration change. The response for a server-confirmed add has the usual chat envelope.
