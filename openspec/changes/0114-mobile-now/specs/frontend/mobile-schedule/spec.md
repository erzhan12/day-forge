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
