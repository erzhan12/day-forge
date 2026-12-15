## ADDED Requirements

### Requirement: Compact PiP window size
The PiP open request SHALL ask for a 240 by 52 inner viewport via `PIP_WIDTH` and `PIP_HEIGHT`.
Enforced: frontend/src/composables/useFocusIndicator.ts::PIP_WIDTH

#### Scenario: Requested size
- **WHEN** the user opens the focus indicator
- **THEN** `requestWindow` is called with width 240 and height 52

Tests: frontend/tests/useFocusIndicator.test.ts::useFocusIndicator::requests a 240x52 window from PIP_WIDTH and PIP_HEIGHT

### Requirement: Header indicator icon control
When Document Picture-in-Picture is supported, the desktop header SHALL show a 32x32 picture-in-picture icon button whose `title` and `aria-label` are `Show indicator (⌥I)` or `Hide indicator (⌥I)`, with matching `aria-pressed` and restore `aria-description`; when the API is absent the control SHALL not render.
Enforced: frontend/src/components/ShowIndicatorButton.vue::label

#### Scenario: Closed and open copy
- **WHEN** the PiP is closed or open on a supporting desktop browser
- **THEN** the icon button exposes the matching label, title, pressed state and optional restore description

Tests: frontend/tests/ShowIndicatorButton.test.ts::ShowIndicatorButton::shows 'Show indicator' when closed and emits 'open' on click, frontend/tests/ShowIndicatorButton.test.ts::ShowIndicatorButton::shows enabled Hide indicator when open and emits close, frontend/tests/ShowIndicatorButton.test.ts::ShowIndicatorButton::marks the open state with is-on and aria-pressed, frontend/tests/ShowIndicatorButton.test.ts::ShowIndicatorButton::exposes a distinct accessible restore affordance

#### Scenario: Unsupported browser hides the control
- **WHEN** Document Picture-in-Picture is missing
- **THEN** the header control is not rendered and no unsupported label is shown

Tests: frontend/tests/ShowIndicatorButton.test.ts::ShowIndicatorButton::renders nothing when unsupported

### Requirement: Indicator keyboard shortcut
Alt+I without Meta or Ctrl SHALL toggle the focus indicator with the same action as the header button and SHALL be ignored while focus is in an input, textarea, select or contenteditable field. Ctrl+Shift+I SHALL not toggle it.
Enforced: frontend/src/components/ShowIndicatorButton.vue::handleKeydown

#### Scenario: Toggle when focus is not in a field
- **WHEN** the user presses Alt+I outside a text field and the API is supported
- **THEN** the indicator opens or closes as a click on the header button would

Tests: frontend/tests/ShowIndicatorButton.test.ts::ShowIndicatorButton::toggles on Alt+I when focus is not in a field

#### Scenario: Ignored in text fields
- **WHEN** focus is in an input, textarea or contenteditable node
- **THEN** Alt+I does not toggle the indicator

Tests: frontend/tests/ShowIndicatorButton.test.ts::ShowIndicatorButton::ignores Alt+I while focus is in a text field

## MODIFIED Requirements

### Requirement: Active PiP body
In the active state the PiP view SHALL show a one-line capsule with the block title (`Untitled` when empty), the timeline's remaining-time copy that is never truncated, and a 2px bottom progressbar whose rail and fill use the block's category colour or `#9CA3AF`, with fill progress applied through `scaleX` rather than `width`.
Enforced: frontend/src/components/FocusIndicatorView.vue::accentColor, frontend/src/components/FocusIndicatorView.vue::remainingLabelFor

#### Scenario: Active block shown
- **WHEN** the indicator is active
- **THEN** the body shows the title and remaining minutes and a progressbar carrying the elapsed percent

Tests: frontend/tests/FocusIndicatorView.test.ts::FocusIndicatorView — active state::shows the block title and the timeline's remaining-minutes copy, frontend/tests/FocusIndicatorView.test.ts::FocusIndicatorView — active state::renders an accessible progressbar carrying the elapsed percent

#### Scenario: Category colour
- **WHEN** the active block's category has a colour
- **THEN** the rail and fill use that colour and repaint when only the colour changes

Tests: frontend/tests/FocusIndicatorView.test.ts::FocusIndicatorView — active state::paints the rail and the fill in the category colour, frontend/tests/scheduleFocusIndicator.test.ts::Schedule.vue focus indicator::repaints the rail when only the category's colour changes

### Requirement: PiP open lifecycle
The client SHALL open the PiP only when Document Picture-in-Picture is supported, as a single 240x52 window, ignoring opens while one is open or pending, and SHALL inject its own styles and mount a live view.
Enforced: frontend/src/composables/useFocusIndicator.ts::useFocusIndicator

#### Scenario: Unsupported browser
- **WHEN** the API is absent
- **THEN** open is a no-op and the header Show indicator control is not rendered

Tests: frontend/tests/useFocusIndicator.test.ts::useFocusIndicator::reports supported=false and open() is a non-throwing no-op when the API is absent, frontend/tests/ShowIndicatorButton.test.ts::ShowIndicatorButton::renders nothing when unsupported

#### Scenario: Double click
- **WHEN** open is called again while the first request is pending
- **THEN** only one window is requested

Tests: frontend/tests/useFocusIndicator.test.ts::useFocusIndicator::open() creates exactly one window; a second call while pending does not re-request

#### Scenario: Live repaint
- **WHEN** the reactive indicator source changes
- **THEN** the open PiP repaints

Tests: frontend/tests/useFocusIndicator.test.ts::useFocusIndicator::keeps the PiP view live: aria-valuenow updates when the reactive source changes, frontend/tests/useFocusIndicator.test.ts::useFocusIndicator::injects the view layout stylesheet into the PiP document (not only html/body chrome)
