# 0132 — One tooltip on the focus indicator button

## Why

The header icon has both a styled tooltip and a native `title`, so hovering it shows the same text twice (#420, YER-177). See [docs/features/0132_PLAN.md](../../../../docs/features/0132_PLAN.md).

## What Changes

- Remove the native `title` from the button. The styled tooltip and `aria-label` keep the same copy.

## Capabilities

- `frontend/focus-indicator`: MODIFIED header indicator icon control.

## Impact

Frontend only. No backend, API, or migration change.
