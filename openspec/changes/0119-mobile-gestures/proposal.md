# 0119 — Mobile gestures (SPEC 11.5, part 2)

## Why

Change `0118-mobile-motion` shipped tokens and non-gesture motion (PR #362). Issue #350 part 2 covers swipe-to-dismiss on the Undo toast and bottom sheets, plus touch-drag block reorder on the Dark 4a phone list.

## What changes

- Shared swipe thresholds (40% travel, 0.11 px/ms velocity, 200 ms `--ease-out` snap-back; sheet rubber-band 0.2).
- Toast and sheet 1:1 vertical tracking with overlay opacity linked to sheet progress.
- Mobile list drag: 400 ms handle long-press (8 px cancel), lift, neighbour `translateY`, 200 ms `--ease-in-out` settle; commits via existing `reorder_blocks`.
- `prefers-reduced-motion`: 1:1 finger tracking preserved; snap/settle instant or crossfade per §11.5.

## Capabilities

- `frontend/mobile-schedule`: MODIFIED bottom sheet and mobile block row requirements for gestures and touch-drag.
- `frontend/undo-and-drag`: MODIFIED mobile Undo toast swipe dismiss.

## Impact

Frontend only, Dark 4a at `max-width: 640px`. No new dependencies.

Refs #350 (completes gesture scope with part 1).