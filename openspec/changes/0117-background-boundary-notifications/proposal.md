# 0117 — Background block boundary notifications

## Why

Block start/end sound and desktop notifications only run on the Schedule page while today is selected. They piggyback a 60 s `setInterval` sampler. Chrome background throttling delays ticks; gaps above `MAX_COALESCE_GAP_MINUTES` (5) drop boundaries. Notification prefs do not resync across tabs.

## What Changes

- App-level boundary notification host (any authenticated page) with today’s block list published from Schedule.
- Precise `setTimeout` alarm to the next boundary, rescheduled on block changes, clock ticks, focus, and visibility.
- Wake catch-up grace (10 min) for alarm and visibility samples; multi-hour clamp unchanged.
- Shared reactive notification-pref stores with `storage` event resync.
- Tests for late throttled ticks, dedupe, and cross-tab prefs.

## Capabilities

- `frontend/focus-indicator`: MODIFY boundary detection, scheduling, and app-level delivery requirements.

## Impact

Frontend only. No backend change.