# 0121 — Schedule page is private and not stored (issue #347)

## Why

The Schedule page and its Inertia partial reloads had no `Cache-Control` header, so a browser or the back-forward cache could show a stale day after another device changed it. Feature 0115 deferred this header.

## What Changes

- `schedule_view` sets `Cache-Control: private, no-store` on every response it returns (200 HTML, 200 Inertia JSON, 400, 503).
- The cross-device freshness smoke script uses the server-local date instead of a fixed one.

## Capabilities

- `schedules/schedule-page`: ADDED requirement for private, non-stored page responses.

## Impact

Backend view header only. No API shape, model or migration change. Design: `docs/features/0121_PLAN.md`.
