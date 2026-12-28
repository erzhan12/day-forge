# 0143 — fixes from the prompt audit

## Why

Anthropic reports a declined, cut-off or off-schema reply with HTTP 200 and a `stop_reason`. The client ignored it and used the text. See [docs/features/0143_PLAN.md](../../../../docs/features/0143_PLAN.md).

## What Changes

- Such a reply raises `AIProviderError`; only the stop reason and the model are logged.

## Capabilities

- `ai/config`: ADDED unusable Anthropic replies.

## Impact

Backend only, and only when Anthropic is the selected provider. The prompt and instruction edits of the same PR change no specified behavior.
