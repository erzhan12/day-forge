# 0118 — Mobile motion system (SPEC 11.5)

## Why

Features `0113-mobile-schedule` and `0114-mobile-now` shipped the Dark 4a phone layout at 640 px and below. SPEC §11.5 defines motion tokens, per-element transitions, `prefers-reduced-motion`, and touch gestures. Issue #350 tracks the full system; this change implements **part 1** (CSS motion without swipe gestures or touch-drag reorder).

## What changes (part 1)

- Motion tokens (`--ease-*`, `--duration-*`, `--press-scale`) scoped to Dark 4a at `max-width: 640px`; desktop unchanged.
- Non-gesture transitions: Undo toast, bottom sheets (drawer vs ⓘ text timing), gear menu, press scale, FAB hide/show, chat chip-row expand, current-block `scaleX` progress, Now button, list row enter/leave, title tooltip, checkbox colour, static Free-now border.
- Full `prefers-reduced-motion: reduce` handling per §11.5.

## Part 2 (deferred in this change)

- Swipe-to-dismiss on toast and sheets (1:1 tracking, 40% / 0.11 px/ms thresholds, 200 ms snap-back, rubber-band).
- Touch-drag reorder (400 ms long-press, lift, neighbour shift, settle).

## Capabilities

- `frontend/mobile-schedule`: ADDED motion requirements; MODIFIED sheet/toast/FAB/chat/current-block requirements.
- `frontend/undo-and-drag`: MODIFIED mobile Undo toast motion (no enter replay on repeated undo).

## Impact

Frontend only, Dark 4a at 640 px and below. No new npm dependencies.