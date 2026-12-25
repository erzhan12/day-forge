## MODIFIED Requirements

### Requirement: Header indicator icon control
When Document Picture-in-Picture is supported, the desktop header SHALL show a 32x32 picture-in-picture icon button whose styled tooltip and `aria-label` are `Show indicator (⌥I)` or `Hide indicator (⌥I)`, with matching `aria-pressed` and restore `aria-description` and no native `title`; when the API is absent the control SHALL not render.
Enforced: frontend/src/components/ShowIndicatorButton.vue::label

#### Scenario: Closed and open copy
- **WHEN** the PiP is closed or open on a supporting desktop browser
- **THEN** the icon button exposes the matching label, a single tooltip, pressed state and optional restore description

Tests: frontend/tests/ShowIndicatorButton.test.ts::ShowIndicatorButton::shows 'Show indicator' when closed and emits 'open' on click, frontend/tests/ShowIndicatorButton.test.ts::ShowIndicatorButton::shows enabled Hide indicator when open and emits close, frontend/tests/ShowIndicatorButton.test.ts::ShowIndicatorButton::marks the open state with is-on and aria-pressed, frontend/tests/ShowIndicatorButton.test.ts::ShowIndicatorButton::exposes a distinct accessible restore affordance, frontend/tests/ShowIndicatorButton.test.ts::ShowIndicatorButton::has one tooltip: no native title next to the styled one

#### Scenario: Unsupported browser hides the control
- **WHEN** Document Picture-in-Picture is missing
- **THEN** the header control is not rendered and no unsupported label is shown

Tests: frontend/tests/ShowIndicatorButton.test.ts::ShowIndicatorButton::renders nothing when unsupported
