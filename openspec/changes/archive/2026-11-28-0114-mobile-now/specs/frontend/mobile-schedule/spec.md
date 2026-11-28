## ADDED Requirements

### Requirement: Mobile current block progress
On today's Dark 4a phone list, the block whose half-open `[start, end)` range holds the clock SHALL show its elapsed share filled with the category colour at 18% over `#232428`, a 2 px bottom bar in that colour on a `#34363B` track, and `Xm left` (whole minutes, at least 1m) before ×, with a neutral border. The tick and strikethrough SHALL stay.
Enforced: frontend/src/utils/mobileNow.ts::mobileBlockProgress, frontend/src/components/MobileBlockRow.vue::now-progress

#### Scenario: Inside a block
- **WHEN** the clock is 16:35 and Lunch Walk runs 16:05–17:05
- **THEN** only Lunch Walk shows the 50% fill, the bar and `30m left`, and at 17:05 the next block takes over

Tests: frontend/tests/MobileNow.test.ts::current block row on the phone (feature 0114, SPEC 11.4 mode A)::marks only the current block with the elapsed share, category colour, bar and 'Xm left', frontend/tests/MobileNow.test.ts::current block row on the phone (feature 0114, SPEC 11.4 mode A)::follows the minute tick and hands over to the next block at the exact end, frontend/tests/MobileNow.test.ts::mobileBlockProgress (feature 0114)::reports whole minutes left and the elapsed share, half-open [start, end)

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

### Requirement: Mobile current free row
On today's Dark 4a phone list, the free row whose half-open `[start, end)` range holds the clock SHALL read `Free now · 25m left` (whole minutes, at least 1m) with its range, a dashed `#FD7562` border and the usual +, and no Now line. Coral SHALL colour that border only.
Enforced: frontend/src/components/MobileGapRow.vue::mobile-gap-row--now, frontend/src/utils/mobileNow.ts::resolveMobileNow

#### Scenario: Inside a free row
- **WHEN** the clock is 15:10 and a free row spans 14:20–16:05
- **THEN** only that row reads `Free now · 55m left` with `14:20–16:05`, and tapping it still offers its range to the Add Block form

Tests: frontend/tests/MobileNow.test.ts::free row and Now line on the phone (feature 0114, SPEC 11.4 modes B and C)::shows 'Free now · 55m left' with the range on the free row that holds now, and nothing else, frontend/tests/MobileNow.test.ts::free row and Now line on the phone (feature 0114, SPEC 11.4 modes B and C)::keeps the free row tappable while it is current

#### Scenario: Exact end of a row
- **WHEN** the clock reaches the end of a block that is followed by a free row
- **THEN** the free row takes over at that minute and its remainder ticks each minute

Tests: frontend/tests/MobileNow.test.ts::free row and Now line on the phone (feature 0114, SPEC 11.4 modes B and C)::moves from a block to the free row at the exact end and ticks the remainder, frontend/tests/MobileNow.test.ts::resolveMobileNow (feature 0114, SPEC 11.4 modes A to C)::hands the exact end of a row to the next row, never to a line

### Requirement: Mobile Now line
On today's Dark 4a phone list, when no block and no free row holds the clock, a 20 px row SHALL be inserted in time order with a 2 px `#FD7562` line across the list and, on its left, a capsule with the time (12px/600 `#17181A` on `#FD7562`). It SHALL never appear together with the block or free row marks.
Enforced: frontend/src/components/MobileNowLine.vue::mobile-now-line, frontend/src/utils/mobileNow.ts::resolveMobileNow

#### Scenario: Between rows
- **WHEN** the clock is before the first row or after the last row
- **THEN** one Now line with the time capsule sits first or last, and no block or free row is marked

Tests: frontend/tests/MobileNow.test.ts::free row and Now line on the phone (feature 0114, SPEC 11.4 modes B and C)::draws a 20px Now line with a time capsule only when no row holds now, in time order, frontend/tests/MobileNow.test.ts::resolveMobileNow (feature 0114, SPEC 11.4 modes A to C)::puts the line first before the window and last after it

#### Scenario: Exactly one mode
- **WHEN** the clock is inside a block, inside a free row or outside every row
- **THEN** exactly one of the block progress, the free row mark and the Now line shows, and none shows off-today

Tests: frontend/tests/MobileNow.test.ts::resolveMobileNow (feature 0114, SPEC 11.4 modes A to C)::gives exactly one mode: block, free row or line, frontend/tests/MobileNow.test.ts::free row and Now line on the phone (feature 0114, SPEC 11.4 modes B and C)::draws no line and no free-row state off-today, and no line in a block or free row

### Requirement: Mobile autoscroll to now
When today opens on the Dark 4a phone list, and when it is opened again, the page SHALL scroll the current block, free row or Now line into the upper third of the area between the header and the chat dock, unless it is already there. The minute tick SHALL not scroll, and other days SHALL not. Under `prefers-reduced-motion: reduce` the scroll SHALL be instant.
Enforced: frontend/src/components/TimelineMobile.vue::scrollToNow, frontend/src/utils/mobileNowScroll.ts::upperThirdDelta

#### Scenario: Opening today
- **WHEN** today opens with the current row below the upper third, then the minute ticks
- **THEN** the page scrolls once so the row sits in the upper third, and not again on the tick

Tests: frontend/tests/MobileNowScroll.test.ts::autoscroll to now on the phone list (feature 0114, SPEC 11.4)::scrolls the current row into the upper third when today opens, frontend/tests/MobileNowScroll.test.ts::autoscroll to now on the phone list (feature 0114, SPEC 11.4)::does not scroll again on the minute tick, but does when today is opened again, frontend/tests/MobileNowScroll.test.ts::mobileNowScroll geometry (feature 0114, SPEC 11.4)::scrolls by zero when already in the upper third and otherwise centres the element in it

#### Scenario: Already in place or not today
- **WHEN** the current row is already in the upper third, or the day is not today
- **THEN** the page does not move

Tests: frontend/tests/MobileNowScroll.test.ts::autoscroll to now on the phone list (feature 0114, SPEC 11.4)::does not move when the current row is already in the upper third, frontend/tests/MobileNowScroll.test.ts::autoscroll to now on the phone list (feature 0114, SPEC 11.4)::does nothing off-today

#### Scenario: Reduced motion
- **WHEN** the user prefers reduced motion
- **THEN** the scroll is instant

Tests: frontend/tests/MobileNowScroll.test.ts::autoscroll to now on the phone list (feature 0114, SPEC 11.4)::scrolls instantly under prefers-reduced-motion

### Requirement: Mobile Now button
On today's Dark 4a phone list, when the current row is fully outside the area between the header and the chat dock, a centred `Now ↓` (row below) or `Now ↑` (row above) button SHALL sit 16 px above the dock, visually 32 px with a 44 px tap target, and tapping it SHALL scroll the row into the upper third. It SHALL be hidden while the chat field has focus.
Enforced: frontend/src/components/MobileNowButton.vue::mobile-now-button, frontend/src/components/TimelineMobile.vue::direction

#### Scenario: Row scrolled away
- **WHEN** the user scrolls so the current row leaves the visible area, then taps the button
- **THEN** the button reads `Now ↓` or `Now ↑` by direction, vanishes when the row shows again, and the tap scrolls the row into the upper third

Tests: frontend/tests/MobileNowScroll.test.ts::Now button on the phone list (feature 0114, SPEC 11.4)::says Now ↓ when the current row is below and Now ↑ when it is above, and follows scrolling, frontend/tests/MobileNowScroll.test.ts::Now button on the phone list (feature 0114, SPEC 11.4)::scrolls the current row into the upper third when tapped, frontend/tests/MobileNowScroll.test.ts::mobileNowScroll geometry (feature 0114, SPEC 11.4)::calls an element above, below or visible against the area between header and dock

#### Scenario: Nothing to return to
- **WHEN** the current row is visible, or the day is not today
- **THEN** no button shows

Tests: frontend/tests/MobileNowScroll.test.ts::Now button on the phone list (feature 0114, SPEC 11.4)::shows nothing while the current row is visible, frontend/tests/MobileNowScroll.test.ts::Now button on the phone list (feature 0114, SPEC 11.4)::is not there off-today or on a day without a current row marker

## MODIFIED Requirements

### Requirement: Mobile list layout
At 640 px and below in Dark 4a the Schedule page SHALL render the day as one column of fixed-height rows in time order (block 52 px, free row 48 px, 8 px gap) with no hour axis and no time scale, one free row per gap including the edge gaps, and no row for touching blocks.
Enforced: frontend/src/components/TimelineMobile.vue::timeline-mobile, frontend/src/utils/mobileRows.ts::buildMobileRows, frontend/src/pages/Schedule.vue::TimelineMobile

#### Scenario: Rows of the day
- **WHEN** a day has blocks with gaps before, between and after them
- **THEN** each block and each gap is one row, in order, and the trailing gap is not split at the clock

Tests: frontend/tests/MobileList.test.ts::buildMobileRows (feature 0113)::lists edge and inner gaps in time order and none between touching blocks, frontend/tests/MobileList.test.ts::buildMobileRows (feature 0113)::returns one whole free row for an empty day, frontend/tests/MobileList.test.ts::TimelineMobile (feature 0113)::renders a block row per block and a free row per gap, with no axis or now line

#### Scenario: Only Dark 4a on a phone
- **WHEN** the theme is classic or the viewport is wider than 640 px
- **THEN** the existing timeline renders instead

Tests: frontend/tests/Schedule.test.ts::Schedule.vue Dark 4a mobile header (0113)::renders the phone list instead of the stacked timeline only in Dark 4a at 640px and below

#### Scenario: Short block
- **WHEN** a 5-minute block is on the day
- **THEN** it renders as a full 52 px row with start time, `5m` and × visible and no end time

Tests: frontend/tests/MobileList.test.ts::TimelineMobile (feature 0113)::shows start time, duration and ×, and no end time, for a 5-minute block
