## ADDED Requirements

### Requirement: Mobile motion tokens
At 640 px and below in Dark 4a the Schedule page SHALL expose SPEC 11.5 motion tokens (`--ease-out`, `--ease-drawer`, `--duration-toast`, `--duration-drawer`, `--press-scale`, and the other duration tokens) on the root scope and SHALL NOT change motion on wider viewports or other themes.
Enforced: frontend/src/styles/mobile-motion.css::mobile-motion

#### Scenario: Token presence
- **WHEN** the viewport is at most 640 px and the theme is Dark 4a
- **THEN** easing and duration custom properties are available for mobile components

Tests: frontend/tests/MobileMotion.test.ts::mobile motion tokens (feature 0118)::defines easing and duration tokens scoped to Dark 4a at 640px

### Requirement: Mobile motion reduced preference
At 640 px and below in Dark 4a, when `prefers-reduced-motion: reduce` is set, decorative transforms SHALL downgrade to opacity crossfades of `--duration-fast` or to instant updates as listed in SPEC 11.5; scroll-to-now SHALL be instant; current-block continuous `scaleX` SHALL not run.
Enforced: frontend/src/styles/mobile-motion.css::prefers-reduced-motion: reduce

#### Scenario: Reduced transforms
- **WHEN** reduced motion is preferred on the phone list
- **THEN** toast, sheets, gear menu, FAB, chat chips and list rows do not translate or scale on enter and exit

Tests: frontend/tests/MobileMotion.test.ts::mobile motion tokens (feature 0118)::downgrades decorative transforms to opacity under prefers-reduced-motion

## MODIFIED Requirements

### Requirement: Mobile bottom sheet
Every mobile sheet SHALL be a modal dialog named by its title, fixed to the bottom with the safe area, lifted above the on-screen keyboard, closing on Escape, backdrop and Close, with focus in and back, and SHALL lock page scroll until the last overlay closes. Add and edit forms SHALL open and close with `--duration-drawer` (500 ms) `--ease-drawer` on `translateY` and matching overlay opacity; the ⓘ privacy text sheet SHALL use `--duration-sheet` (400 ms). Under `prefers-reduced-motion: reduce`, sheets SHALL crossfade opacity only.
Enforced: frontend/src/components/BottomSheetFrame.vue::bottom-sheet, frontend/src/composables/useBodyScrollLock.ts::useBodyScrollLock

#### Scenario: Open and close
- **WHEN** a sheet opens and then closes
- **THEN** the page does not scroll behind it and prior overflow values return, scroll locks, focus moves in and back, Escape and backdrop close it, it lifts with the keyboard, and the drawer animates per SPEC 11.5

Tests: frontend/tests/MobileSheets.test.ts::BottomSheet and scroll lock (feature 0113)::locks page scroll while open and restores the prior values, frontend/tests/MobileSheets.test.ts::BottomSheet and scroll lock (feature 0113)::labels the dialog by its title, focuses in, closes on Escape and backdrop, frontend/tests/MobileSheets.test.ts::BottomSheet and scroll lock (feature 0113)::lifts the sheet above the keyboard by the visual viewport inset

### Requirement: Mobile current block progress
On today's Dark 4a phone list, the block whose half-open `[start, end)` range holds the clock SHALL show its elapsed share filled with the category colour at 18% over `#232428` via compositor `transform: scaleX()` (not `width`), a 2 px bottom bar scaled the same way on a `#34363B` track, and `Xm left` (whole minutes, at least 1m) before ×, with a neutral border. Progress SHALL advance linearly in real time until the slot ends and SHALL retarget without a run-up from zero when the slot changes; under reduced motion it SHALL snap on each minute or visibility return. The tick and strikethrough SHALL stay.
Enforced: frontend/src/composables/useMobileLinearScaleX.ts::useMobileLinearScaleX, frontend/src/components/MobileBlockRow.vue::now-fill

#### Scenario: Inside a block
- **WHEN** the clock is 16:35 and Lunch Walk runs 16:05–17:05
- **THEN** only Lunch Walk shows the 50% fill, the bar and `30m left`, and at 17:05 the next block takes over

Tests: frontend/tests/MobileNow.test.ts::current block row on the phone (feature 0114, SPEC 11.4 mode A)::marks only the current block with the elapsed share, category colour, bar and 'Xm left', frontend/tests/MobileNow.test.ts::current block row on the phone (feature 0114, SPEC 11.4 mode A)::follows the minute tick and hands over to the next block at the exact end, frontend/tests/MobileMotion.test.ts::mobile motion tokens (feature 0118)::uses scaleX for current-block progress, not width percent fill

#### Scenario: Title and label order
- **WHEN** the current block has a long title
- **THEN** `Xm left` follows the title and precedes ×, so the title is what ellipsizes

Tests: frontend/tests/MobileNow.test.ts::current block row on the phone (feature 0114, SPEC 11.4 mode A)::places 'Xm left' after the title and before ×, so the title is what ellipsizes

#### Scenario: Completed current block
- **WHEN** a completed block still holds the clock
- **THEN** it keeps the tick and strikethrough and also shows the fill, the bar and `Xm left`

Tests: frontend/tests/MobileNow.test.ts::current block row on the phone (feature 0114, SPEC 11.4 mode A)::keeps the tick and strikethrough on a completed block that still holds now

#### Scenario: No category colour
- **WHEN** a current block has no category
- **THEN** its fill and bar use `#9CA3AF`

Tests: frontend/tests/MobileNow.test.ts::current block row on the phone (feature 0114, SPEC 11.4 mode A)::falls back to #9CA3AF when the block has no category colour

#### Scenario: Today only
- **WHEN** the day is not today, or the clock is in a free gap
- **THEN** no block shows progress

Tests: frontend/tests/MobileNow.test.ts::current block row on the phone (feature 0114, SPEC 11.4 mode A)::shows nothing off-today or without a clock, frontend/tests/Schedule.test.ts::Schedule.vue Dark 4a mobile header (0113)::shows the current block's progress on today's phone list only, and ticks each minute (0114)

### Requirement: Mobile FAB
At 640 px and below in Dark 4a the dashed Add Block bar SHALL be replaced by a 56 px coral FAB 16 px from the right and 16 px above the chat panel with the safe area, opening the add form in a bottom sheet. The FAB SHALL hide with `opacity` and `scale(0.95)` while the chat field is focused (show `200ms`, hide `160ms`), support press scale on `:active`, and set `pointer-events: none` while hidden.
Enforced: frontend/src/components/MobileFab.vue::mobile-fab

#### Scenario: FAB
- **WHEN** the FAB is tapped
- **THEN** the add form opens in a sheet with the default range and the bar is absent

Tests: frontend/tests/MobileSheets.test.ts::MobileFab (feature 0113)::is a labelled button that emits click, and honours disabled, frontend/tests/MobileSheets.test.ts::AddBlockForm on the phone (feature 0113)::opens the same defaults as the bar for a FAB request with no range