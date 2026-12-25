## ADDED Requirements

### Requirement: Copy an unconfirmed request
While an unconfirmed request typed by the user is stored, the chat SHALL offer to copy its exact text, also during the Discard confirmation, without changing the request or the input. Generated requests ("Add to day", Cancel clarification) SHALL NOT offer it. Success SHALL be reported only after the clipboard accepts the text.
Enforced: frontend/src/composables/useChat.ts::typedRequestText, frontend/src/components/CommandBar.vue::copyRequest

#### Scenario: Copied
- **WHEN** the user presses Copy text
- **THEN** the exact text is on the clipboard, "Copied" shows for 2 seconds, and the request and input are unchanged

Tests: frontend/tests/CommandBar.test.ts::CommandBar (chat dock)::copying an unconfirmed request::copies the exact text and keeps the request and the input

#### Scenario: Availability
- **WHEN** the Discard confirmation is open or the schedule is busy
- **THEN** the button stays; it is absent in flight, with no stored request, and for a generated request

Tests: frontend/tests/CommandBar.test.ts::CommandBar (chat dock)::copying an unconfirmed request::stays available while the discard confirmation is open and the schedule is busy, frontend/tests/CommandBar.test.ts::CommandBar (chat dock)::copying an unconfirmed request::is hidden in flight, without a stored request, and for a generated request

#### Scenario: Clipboard unavailable
- **WHEN** the clipboard is missing or rejects the text
- **THEN** only the request text is selected and a hint to copy it manually stays until the next copy or a changed request

Tests: frontend/tests/CommandBar.test.ts::CommandBar (chat dock)::copying an unconfirmed request::selects only the request text when the clipboard is %s

#### Scenario: Late clipboard answer
- **WHEN** the clipboard answers after the request or date changed, after a newer click, or after unmount
- **THEN** the answer shows nothing

Tests: frontend/tests/CommandBar.test.ts::CommandBar (chat dock)::copying an unconfirmed request::ignores a late clipboard answer after the request changes, frontend/tests/CommandBar.test.ts::CommandBar (chat dock)::copying an unconfirmed request::follows only the latest click and stops on unmount
