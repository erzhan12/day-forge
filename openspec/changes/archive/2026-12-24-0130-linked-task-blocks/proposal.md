# 0130 — Add Habitica and Todoist items to the day as linked blocks

## Why

Items in the Todoist and Habitica panels cannot be planned into the day without typing them again, and the resulting block knows nothing about its item. See #409 and [docs/features/0130_PLAN.md](../../../../docs/features/0130_PLAN.md). This change covers PR 1: the link and the button. Shared completion follows in a separate change.

## What Changes

- A button on each item sends its title to the AI chat and creates one block linked to the item.
- The day carries its links beside the blocks; Undo keeps them.
- A chat turn from the button can apply one add and nothing else.
- Linked blocks show a provider badge.
- The privacy page says that adding an item sends its title to the AI provider.

## Capabilities

- `schedules/blocks`: ADDED task links.
- `schedules/revisions`: MODIFIED signed restore provenance.
- `ai/chat`: ADDED source turns.
- `ai/chat-intents`: ADDED questions about a task item.
- `frontend/external-sources`: ADDED the button and the badge.
- `platform/legal-pages`: MODIFIED privacy disclosures.

## Impact

Two additive migrations (`schedules.0013`, `ai.0011`). No new dependency.
