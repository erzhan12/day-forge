# Delta: frontend/focus-indicator

## ADDED Requirements

### Requirement: App-level boundary delivery
The application root SHALL run block start/end sound and desktop notifications on any authenticated page using today's schedule blocks published from the Schedule page, not only while Schedule is mounted.
Enforced: frontend/src/composables/useBlockBoundaryNotificationsHost.ts::provideBlockBoundaryNotificationsHost, frontend/src/components/FocusIndicatorHost.vue::provideBlockBoundaryNotificationsHost

#### Scenario: Notifications on Settings with published today blocks
- **WHEN** the user enabled notifications, visited Schedule on today, then navigates to Settings
- **THEN** boundary notifications still fire at block start and end

#### Scenario: Midnight rollover
- **WHEN** the civil date advances past midnight and the published date is still yesterday
- **THEN** the host supplies no blocks until today is published again

Tests: frontend/tests/useBlockBoundaryNotificationsHost.test.ts::useBlockBoundaryNotificationsHost::returns published blocks only while nowDate matches published date

### Requirement: Precise boundary alarm
The host SHALL schedule a `setTimeout` to the next block boundary minute and reschedule after each alarm, schedule change, clock tick, focus, and visibility.
Enforced: frontend/src/composables/useBlockBoundaryAlarm.ts::useBlockBoundaryAlarm

#### Scenario: Background alarm
- **WHEN** the PWA window is in the background and the next boundary arrives
- **THEN** the alarm callback runs and boundaries fire once

### Requirement: Wake catch-up grace
Alarm and focus or visibility catch-up samples SHALL use a ten-minute grace window so throttled background timers do not drop recent boundaries; multi-hour stale replay rules SHALL remain unchanged.
Enforced: frontend/src/composables/useBlockBoundaryDetector.ts::BOUNDARY_WAKE_CATCHUP_GRACE_MINUTES

#### Scenario: Throttled tick within ten minutes
- **WHEN** the clock jumps more than five but at most ten minutes ahead of the last sample and `resample` runs with wake grace
- **THEN** a boundary in that window fires once

Tests: frontend/tests/useBlockBoundaryDetector.test.ts::useBlockBoundaryDetector::25. resample with wake grace replays a boundary within ten minutes after throttling

### Requirement: Cross-tab notification prefs
Sound and desktop notification enabled flags SHALL resync across tabs via the `storage` event.
Enforced: frontend/src/stores/soundNotificationPrefs.ts::useSoundNotificationPrefs

#### Scenario: Remote toggle
- **WHEN** another tab writes the sound notification storage key
- **THEN** this tab's enabled ref updates without remount

Tests: frontend/tests/soundNotificationPrefs.test.ts::soundNotificationPrefs::resyncs enabled from a storage event in another tab