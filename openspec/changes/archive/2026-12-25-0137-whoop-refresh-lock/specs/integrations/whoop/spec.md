## MODIFIED Requirements

### Requirement: WHOOP token refresh is single-flight
At most one refresh per WHOOP account SHALL run at a time, behind a shared-cache lock that outlasts the slowest save. The holder SHALL persist the rotated refresh token immediately; other requests SHALL wait for the stored token and fail as transient (502) if none appears.
Enforced: backend/whoop_sync/service.py::ensure_access_token, backend/whoop_sync/service.py::_wait_for_refresh

#### Scenario: Concurrent requests with an expired token
- **WHEN** two requests need a refresh at the same time
- **THEN** WHOOP's token endpoint is called once and both requests use the stored new token

Tests: backend/tests/test_whoop_sync_tokens.py::test_concurrent_requests_refresh_once_on_separate_sqlite_connections, backend/tests/test_whoop_sync_tokens.py::TestWaiter::test_waiter_picks_up_the_token_the_holder_stores, backend/tests/test_whoop_sync_tokens.py::TestWaiter::test_waiter_times_out_as_transient_not_reconnect

#### Scenario: Refresh rejected
- **WHEN** the refresh is rejected and no fresher token is stored
- **THEN** the export reports that WHOOP must be reconnected (409)

Tests: backend/tests/test_whoop_sync_tokens.py::TestLockHolder::test_rejected_refresh_without_fresher_token_requires_reconnect, backend/tests/test_whoop_export_api.py::TestErrors::test_rejected_refresh_is_409

#### Scenario: Slow save under database contention
- **WHEN** saving the rotated token waits for the database on several attempts and another request needs a refresh
- **THEN** the lock, held for up to the provider timeout plus 20 seconds, is still taken, the old refresh token is not sent again, and both requests use the stored new token

Tests: backend/tests/test_whoop_sync_tokens.py::test_slow_save_keeps_a_second_request_off_the_old_refresh_token, backend/tests/test_whoop_sync_tokens.py::TestPersistUnderContention::test_exhausted_attempts_fit_the_lock_budget

#### Scenario: Waiting request gives up
- **WHEN** no new token is stored within the provider timeout plus 5 seconds
- **THEN** the waiting request fails as transient, not as reconnect required

Tests: backend/tests/test_whoop_sync_tokens.py::TestWaiter::test_waiter_gives_up_before_the_lock_expires
