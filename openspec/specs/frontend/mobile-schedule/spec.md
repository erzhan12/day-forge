# frontend/mobile-schedule Specification

## Purpose
Client behavior of the Schedule page on a phone: Dark 4a at 640 px and below. It covers the breakpoint and page shell, the mobile header and gear menu, the fixed-height block list with free rows, block row behavior, the bottom sheets (Add block, edit, Calendars), the FAB, and the chat panel's rest and focused states. Wider screens and other themes keep their existing layouts.

## Requirements

### Requirement: Mobile breakpoint
The frontend SHALL expose `useIsMobile`, true when the viewport matches `(max-width: 640px)` and following changes, and the mobile layout SHALL apply only when that flag and the Dark 4a layout are both on. `useViewport` and its 1024 px `isWide` SHALL be unaffected.
Enforced: frontend/src/composables/useViewport.ts::useIsMobile

#### Scenario: Boundary at 640 px
- **WHEN** the viewport is 640 px wide, then 641 px
- **THEN** `isMobile` is true, then false

Tests: frontend/tests/useViewport.test.ts::useIsMobile (feature 0113)::treats 640px as inclusive and 641px as not mobile, frontend/tests/useViewport.test.ts::useIsMobile (feature 0113)::initial isMobile mirrors matches and follows change events

#### Scenario: Wide flag untouched
- **WHEN** `useViewport` is called
- **THEN** it queries only `(min-width: 1024px)` and registers its own listener

Tests: frontend/tests/useViewport.test.ts::useIsMobile (feature 0113)::leaves useViewport isWide on its own 1024px query

### Requirement: Mobile page shell
The page SHALL use `viewport-fit=cover` and `interactive-widget=resizes-content`, and at 640 px and below in Dark 4a SHALL size the shell with `100dvh` (100vh fallback) on the `#17181A` background. Other themes SHALL keep their appearance by padding the body with the system safe-area insets.
Enforced: backend/templates/base.html::viewport-fit=cover, frontend/src/app.css::--app-height

#### Scenario: Shell scaffold
- **WHEN** a phone with a notch opens any page
- **THEN** content stays inside the safe area and Dark 4a at 640 px and below fills `100dvh`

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

### Requirement: Mobile free row
A free row SHALL show `Free · 1h 45m`, its range and a visible +, and tapping it SHALL offer the gap's 5-minute-grid range to the Add Block form; a gap with no 5-minute slot, or a disabled schedule, SHALL ignore the tap.
Enforced: frontend/src/components/MobileGapRow.vue::mobile-gap-row

#### Scenario: Label and tap
- **WHEN** a free row is tapped
- **THEN** it emits the snapped start and end, and tiny or disabled gaps emit nothing

Tests: frontend/tests/MobileList.test.ts::TimelineMobile (feature 0113)::labels free rows with duration and range, frontend/tests/MobileList.test.ts::TimelineMobile (feature 0113)::emits the grid-snapped range when a free row is tapped, and ignores tiny or disabled gaps

### Requirement: Mobile block row behavior
A mobile block row SHALL complete through the shared completion queue with the global `.df-checkbox`, delete on the × tap with no dialog and with an Undo entry, open the edit sheet on a tap outside its controls, and SHALL support touch-drag reorder from the grip after a 400 ms long-press when movement before threshold stays within 8 px.
Enforced: frontend/src/components/TimeBlock.vue::onDeleteClick, frontend/src/components/MobileBlockRow.vue::mobile-block-row

#### Scenario: Complete
- **WHEN** the checkbox is toggled
- **THEN** the completion write goes through `updateBlock`

Tests: frontend/tests/MobileList.test.ts::TimelineMobile (feature 0113)::completes through the shared completion queue

#### Scenario: Delete without a dialog
- **WHEN** × is tapped
- **THEN** the block is deleted at once and an Undo entry is pushed; a failure shows a floating alert

Tests: frontend/tests/MobileList.test.ts::TimelineMobile (feature 0113)::deletes on the × tap without a confirmation dialog and registers Undo, frontend/tests/MobileList.test.ts::TimelineMobile (feature 0113)::floats a delete failure instead of growing the 52 px row

#### Scenario: Inert grip
- **WHEN** the grip is pressed
- **THEN** no desktop timeline drag starts

Tests: frontend/tests/MobileList.test.ts::TimelineMobile (feature 0113)::does not start desktop drag from the grip on pointerdown

### Requirement: Mobile FAB
At 640 px and below in Dark 4a the dashed Add Block bar SHALL be replaced by a 56 px coral FAB 16 px from the right and 16 px above the chat panel with the safe area, opening the add form in a bottom sheet, hidden while the chat field is focused.
Enforced: frontend/src/components/MobileFab.vue::mobile-fab, frontend/src/pages/Schedule.vue::handleFab

#### Scenario: FAB
- **WHEN** the FAB is tapped
- **THEN** the add form opens in a sheet with the default range and the bar is absent

Tests: frontend/tests/MobileSheets.test.ts::MobileFab (feature 0113)::is a labelled button that emits click, and honours disabled, frontend/tests/MobileSheets.test.ts::AddBlockForm on the phone (feature 0113)::opens the same defaults as the bar for a FAB request with no range

### Requirement: Mobile header and menu
At 640 px and below in Dark 4a the header SHALL be one 56 px row: previous, a centered `Fri, Nov 27`, next, and a gear opening a modal menu (Settings, View analytics, Calendars, Log out). It SHALL NOT show Undo, Show indicator, Today, Regenerate draft, the draft badge or the time-zone banner.
Enforced: frontend/src/components/MobileHeader.vue::mobile-header, frontend/src/pages/Schedule.vue::mobileLayout

#### Scenario: Header contents
- **WHEN** the mobile Schedule page renders
- **THEN** it shows the short date and arrows, and none of the desktop-only controls

Tests: frontend/tests/MobileHeader.test.ts::MobileHeader (feature 0113)::shows the short date and nothing from the desktop header, frontend/tests/Schedule.test.ts::Schedule.vue Dark 4a mobile header (0113)::swaps the date navigator for the mobile header and drops the desktop-only controls, frontend/tests/date.test.ts::formatMobileHeaderDate (feature 0113)::formats %s as %s without year or full weekday

#### Scenario: Day arrows
- **WHEN** next or previous is tapped
- **THEN** the page visits the adjacent civil day

Tests: frontend/tests/MobileHeader.test.ts::MobileHeader (feature 0113)::moves one civil day with the arrows, across a month end

#### Scenario: Menu contents and logout
- **WHEN** the gear is tapped and Log out is chosen
- **THEN** the menu lists its items and the session ends through the page logout

Tests: frontend/tests/MobileHeader.test.ts::MobileHeader (feature 0113)::opens a menu with Settings, View analytics, Calendars and Log out, frontend/tests/MobileHeader.test.ts::MobileHeader (feature 0113)::omits View analytics and Calendars when they do not apply, frontend/tests/Schedule.test.ts::Schedule.vue Dark 4a mobile header (0113)::logs out from the menu

#### Scenario: Focus and dismissal
- **WHEN** the menu opens, Tab is pressed at its ends, then Escape
- **THEN** focus moves in, wraps inside the menu, and returns to the gear on close

Tests: frontend/tests/MobileHeader.test.ts::MobileHeader (feature 0113)::moves focus into the menu, wraps Tab, and closes on Escape with focus back on the gear, frontend/tests/MobileHeader.test.ts::MobileHeader (feature 0113)::closes on a backdrop tap

#### Scenario: Other layouts unchanged
- **WHEN** the theme is classic or the viewport is wider than 640 px
- **THEN** the desktop date navigator and its controls render

Tests: frontend/tests/Schedule.test.ts::Schedule.vue Dark 4a mobile header (0113)::keeps the desktop header in classic and in Dark 4a above 640px

### Requirement: Mobile Calendars sheet
On mobile the calendar panel SHALL not render under the timeline; the Calendars menu item SHALL open it in a modal sheet whose Add to schedule closes the sheet, and calendar polling SHALL stay as at widths below 1024 px.
Enforced: frontend/src/components/MobileCalendarsSheet.vue::BottomSheet, frontend/src/pages/Schedule.vue::mobileCalendarsOpen

#### Scenario: Open and close
- **WHEN** Calendars is chosen and then Escape pressed
- **THEN** the panel shows inside the sheet, polling stays active, and focus returns to the gear

Tests: frontend/tests/Schedule.test.ts::Schedule.vue Dark 4a mobile header (0113)::moves the calendar panel into the gear menu's Calendars sheet and keeps polling

### Requirement: Mobile bottom sheet
Every mobile sheet SHALL be a modal dialog named by its title, fixed to the bottom with the safe area, lifted above the on-screen keyboard, closing on Escape, backdrop and Close, with focus in and back, and SHALL lock page scroll until the last overlay closes.
Enforced: frontend/src/components/BottomSheetFrame.vue::bottom-sheet, frontend/src/composables/useBodyScrollLock.ts::useBodyScrollLock

#### Scenario: Open and close
- **WHEN** a sheet opens and then closes
- **THEN** the page does not scroll behind it and prior overflow values return

Tests: frontend/tests/MobileSheets.test.ts::BottomSheet and scroll lock (feature 0113)::locks page scroll while open and restores the prior values, frontend/tests/MobileSheets.test.ts::BottomSheet and scroll lock (feature 0113)::labels the dialog by its title, focuses in, closes on Escape and backdrop, frontend/tests/MobileSheets.test.ts::BottomSheet and scroll lock (feature 0113)::lifts the sheet above the keyboard by the visual viewport inset

### Requirement: Mobile edit sheet
Tapping a block row outside its checkbox, handle and × SHALL open a bottom sheet that edits title, start, end and category and saves the changed fields in one write. Moving Start SHALL move End to keep the length. An overlap, a blank title, or a changed time off the 5-minute grid or outside the day window, SHALL show an error and change nothing.
Enforced: frontend/src/components/EditBlockSheet.vue::timeProblem, frontend/src/components/MobileBlockRow.vue::EditBlockSheet

#### Scenario: Rename
- **WHEN** the row is tapped and a new title is saved
- **THEN** only the title is sent through the page writer and an Undo entry is registered

Tests: frontend/tests/MobileList.test.ts::TimelineMobile (feature 0113)::opens the edit sheet on a tap of the row, not of its controls, frontend/tests/MobileList.test.ts::TimelineMobile (feature 0113)::renames from the sheet through updateBlock and registers Undo

#### Scenario: Move and recategorize
- **WHEN** Start and Category are changed and saved
- **THEN** End has followed Start, and times and category go out in one write with one Undo entry

Tests: frontend/tests/MobileList.test.ts::edit sheet time and category (feature 0127)::moves End with Start and saves times and category in one write, frontend/tests/MobileList.test.ts::edit sheet time and category (feature 0127)::changes End alone and keeps the new length for the next Start change

#### Scenario: Rejected times
- **WHEN** the new time overlaps a block, ends before it starts, or leaves the day window
- **THEN** the sheet stays open with the reason and the schedule is unchanged

Tests: frontend/tests/MobileList.test.ts::edit sheet time and category (feature 0127)::keeps the sheet open with the server's reason on an overlap, frontend/tests/MobileList.test.ts::edit sheet time and category (feature 0127)::explains a bad time before any write, frontend/tests/MobileList.test.ts::edit sheet time and category (feature 0127)::checks a resent edge against the block that moved under the open sheet

#### Scenario: Untouched fields
- **WHEN** the block moves in the background while the sheet is open and only its category is saved
- **THEN** no time is sent, so the newer time survives

Tests: frontend/tests/MobileList.test.ts::edit sheet time and category (feature 0127)::does not write back times that changed under the open sheet, frontend/tests/MobileList.test.ts::edit sheet time and category (feature 0127)::renames an imported off-grid block outside the window

#### Scenario: Blank title
- **WHEN** the title is cleared and saved, with or without other edits
- **THEN** the sheet stays open with "Title cannot be empty." and nothing is written

Tests: frontend/tests/MobileList.test.ts::TimelineMobile (feature 0113)::keeps the sheet open with an alert when only the title is cleared, frontend/tests/MobileList.test.ts::edit sheet time and category (feature 0127)::does not drop other edits when the title is blank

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
