## ADDED Requirements

### Requirement: Writer reservation outside the executor
The system SHALL start a read-then-write transaction outside the schedule executor with `BEGIN IMMEDIATE` on SQLite, so a competing writer waits for the busy timeout instead of failing on a stale snapshot. Nested, it SHALL be a savepoint. Read-only transactions MUST keep a deferred `BEGIN`.
Enforced: backend/common/db.py::write_transaction, backend/day_forge/settings.py::DATABASES

#### Scenario: Independent commit during a reconnect
- **WHEN** another connection tries to commit while a Todoist reconnect is between its read and its write
- **THEN** that connection gets `database is locked`, and the reconnect returns 200 and stores the new token

Tests: backend/tests/test_write_transaction_sqlite.py::test_todoist_connect_survives_an_independent_commit_mid_transaction, backend/tests/test_write_transaction_sqlite.py::test_deferred_atomic_fails_but_write_transaction_keeps_the_writer

#### Scenario: Every converted site begins immediate
- **WHEN** an integration connect, a Google or WHOOP callback or token persist, or a travel-rule swap writes
- **THEN** its transaction starts with `BEGIN IMMEDIATE`

Tests: backend/tests/test_write_transaction_sqlite.py::test_caldav_connect_begins_immediate, backend/tests/test_write_transaction_sqlite.py::test_todoist_connect_begins_immediate, backend/tests/test_write_transaction_sqlite.py::test_habitica_connect_begins_immediate, backend/tests/test_write_transaction_sqlite.py::test_google_callback_begins_immediate, backend/tests/test_write_transaction_sqlite.py::test_google_token_persist_begins_immediate, backend/tests/test_write_transaction_sqlite.py::test_whoop_callback_begins_immediate, backend/tests/test_write_transaction_sqlite.py::test_whoop_token_persist_begins_immediate, backend/tests/test_write_transaction_sqlite.py::test_travel_rule_swap_begins_immediate

#### Scenario: Nested inside an existing transaction
- **WHEN** `write_transaction()` runs inside an atomic block
- **THEN** it opens a savepoint and issues no second `BEGIN`

Tests: backend/tests/test_write_transaction_sqlite.py::test_write_transaction_nests_as_a_savepoint, backend/tests/test_write_transaction_sqlite.py::test_write_transaction_restores_mode_when_begin_fails
