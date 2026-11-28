# 0114 — Mobile current-time indicator (SPEC 11.4)

## Why

The phone list (0113) is archived but shows no sign of "now": a user cannot see which block is under way or how long is left. SPEC section 11.4 defines the current-time indicator for the phone list in three exclusive modes, plus autoscroll and a `Now` button.

## What Changes

- Today only, on the Dark 4a phone list at 640 px and below; every minute from `useNowMinutes`; "now" belongs to the half-open `[start, end)` range of a row.
- Mode A (this change, stage 1): inside a block, the elapsed share is filled with the category colour at 18% over `#232428`, a 2 px bottom bar in the full colour sits on a `#34363B` track, `Xm left` (13 px / 600 `#E5E7EB`) sits right-aligned before ×, and the border stays neutral. Time and duration read `#D1D5DB` on an uncompleted current block. A completed block keeps the tick and strikethrough. A block without a category colour uses `#9CA3AF`.
- Mode B (stage 2): inside a free row, `Free now · 25m left` and a dashed `#FD7562` border.
- Mode C (stage 2): between rows, a 20 px Now line with a time capsule.
- Autoscroll to the top third on opening today and a `Now ↓` / `Now ↑` button (stage 3).
- Close-out, browser pass and archive (stage 4).

## Capabilities

- `frontend/mobile-schedule`: ADDED "Mobile current block progress" (stage 1), "Mobile current free row" and "Mobile Now line" (stage 2); MODIFIED "Mobile list layout" (the Now line is no longer excluded). Autoscroll adds its requirement in the stage that implements it, so no requirement is written without an enforcing anchor.

## Impact

Frontend only, Dark 4a at 640 px and below. No backend, API or migration change. The desktop timeline, the focus indicator and `NowLine` are untouched.
