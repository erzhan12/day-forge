# Design

## Approach

Lift sound and desktop boundary channels to `FocusIndicatorHost` via `useBlockBoundaryNotificationsHost`. Schedule publishes today's canonical blocks when `date === todayDate`. The host runs one `useNowMinutes` clock for today, two detector channels, and `useBlockBoundaryAlarm` (`setTimeout` to the next boundary minute). Wake paths (`visibilitychange`, `focus`, alarm) call `tick()` plus `resample(BOUNDARY_WAKE_CATCHUP_GRACE_MINUTES)` with a one-shot prev override when `lastSeen === now`.

Notification prefs use module-level shared refs with `storage` resync.

No service worker — delivery requires an open app window.

## Limits

- Today's blocks are absent until Schedule on today has been visited (or retains a prior publish).
- Fully quit app / closed window cannot alert without push/SW.
- Background `AudioContext` may still suspend until user gesture; sounds best-effort in background.