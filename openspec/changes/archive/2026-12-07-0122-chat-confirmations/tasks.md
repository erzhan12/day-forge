# 0122 — chat confirmations tasks

## Implementation
- [x] Failing tests: replay guard dialogue, pending confirmation, 20:07 explicit and untimed adds, two-sentence ask, dialogue fixtures
- [x] `ai/confirmation.py`: confirmation recogniser, complete-proposal adds, soft notes
- [x] View: server-confirmed apply, no "new" restart for a confirmation
- [x] Replay guard: ask text for confirmations, exact numbered title, confirmation-word titles
- [x] Pending intents: reopen placement of a rejected confirmed add; `read` repeats the saved question
- [x] Service: two-sentence recovery; `read` with pending work keeps the ask
- [x] Prompt rule 13
- [x] `docs/features/0122_PLAN.md`, OpenSpec delta; archive before merge

## Verification
- [x] `make check`
- [x] `make frontend-build`
