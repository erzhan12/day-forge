# 0123 — SQLite write transactions tasks

## Implementation
- [x] Failing tests: deferred snapshot failure, Todoist reconnect with an independent commit, `BEGIN IMMEDIATE` per site
- [x] `common.db.write_transaction()`
- [x] Integration connects, Google/WHOOP callbacks and token persistence, reorder swap
- [x] Explicit SQLite busy timeout
- [x] `docs/features/0123_PLAN.md`, OpenSpec delta, `.claude/rules/schedule-writes.md` note; archive before merge

## Verification
- [x] `make check`
- [x] `make frontend-build`
