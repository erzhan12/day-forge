# 0120 — Compact desktop PiP and sticky indicator button

## Why

The Document Picture-in-Picture focus indicator is a 280×60 two-row window, and its header control scrolls away with the schedule. SPEC §12 and §13 (Linear YER-135, GitHub #356) lock a 240×52 one-line pill and a sticky 32×32 icon that stays reachable on desktop. See [docs/features/0120_PLAN.md](../../../docs/features/0120_PLAN.md).

## What Changes

- Request a 240×52 PiP viewport and restyle the active capsule as one line with a 2 px `scaleX` progress bar and Dark 4a tokens.
- Make `DateNavigator` sticky so the header control stays on screen after scroll.
- Replace the text Show/Hide control with a 32×32 picture-in-picture icon, `⌥I` / Alt+I, and hide the control entirely when Document PiP is unavailable.
- Leave the Dark 4a mobile layout (≤ 640 px) unchanged.

## Capabilities

- `frontend/focus-indicator`: MODIFIED active PiP body, open lifecycle, and unsupported-browser control; ADDED compact window size, icon button, and shortcut.
- `frontend/schedule-page`: ADDED sticky desktop date navigator.

## Impact

Frontend only. No backend, API, or migration change. Mobile Schedule (feature 0113) is out of scope.
