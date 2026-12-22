## ADDED Requirements

### Requirement: Queued messages
Input submitted while a chat turn is in flight SHALL join an in-memory queue of at most five messages. The page SHALL send them in order, one at a time, as ordinary turns with their own request ID, current revision, full transcript and Undo entry, also while the sidebar is collapsed.
Enforced: frontend/src/composables/useChat.ts::useChat, frontend/src/composables/useSchedulePageController.ts::useSchedulePageController, frontend/src/composables/useChat.ts::MAX_QUEUED_TURNS

#### Scenario: Several messages in a row
- **WHEN** the user submits messages while a turn is in flight
- **THEN** each is sent after the previous turn completes, with the replies so far in its transcript

Tests: frontend/tests/chatQueue.test.ts::chat message queue::queues input during a turn and sends it in order, one at a time, with the full transcript

#### Scenario: Undo per message
- **WHEN** queued messages change the schedule
- **THEN** each has its own Undo entry in one continuous revision chain

Tests: frontend/tests/chatQueue.test.ts::chat message queue::registers one Undo entry per message, in a continuous revision chain

#### Scenario: Queue full or message removed
- **WHEN** five messages wait and the user submits another, or removes one
- **THEN** the extra text stays in the field with a hint, and only the chosen message is removed

Tests: frontend/tests/chatQueue.test.ts::chat message queue::holds at most five waiting messages, frontend/tests/CommandBar.test.ts::CommandBar message queue (feature 0126)::keeps the text and explains a full queue, frontend/tests/CommandBar.test.ts::CommandBar message queue (feature 0126)::lists queued messages in order and removes the chosen one

#### Scenario: Schedule busy
- **WHEN** another write holds the schedule when the next message is due
- **THEN** the message waits and is not lost

Tests: frontend/tests/chatQueue.test.ts::chat message queue::waits for a manual save without losing the message

### Requirement: Queue pauses on a question
An open AI question SHALL hold the queue. Text started after the question SHALL be sent at once as its answer; text started before it and suggestion chips SHALL join the queue. The queue SHALL resume once a turn ends without a question.
Enforced: frontend/src/composables/useChat.ts::useChat

#### Scenario: Answer
- **WHEN** the user answers while messages are queued
- **THEN** the answer is sent ahead of the queue, and the queue resumes when no question remains

Tests: frontend/tests/chatQueue.test.ts::queue pause on a question::sends the answer ahead of the queue and resumes after it, frontend/tests/chatQueue.test.ts::queue pause on a question::resumes after Cancel clarification

#### Scenario: Text started before the question
- **WHEN** the question arrives while the field holds text, or the user selects a chip
- **THEN** the text is queued, and the composer says so

Tests: frontend/tests/chatQueue.test.ts::queue pause on a question::queues text started before the question, and a chip, instead of answering, frontend/tests/chatQueue.test.ts::queue pause on a question::marks the draft again when the server repeats the same question, frontend/tests/CommandBar.test.ts::CommandBar message queue (feature 0126)::says that text started before the question will be queued

### Requirement: Queue pauses on a failure
A definite failure SHALL hold the queue and offer Retry, and Skip when messages wait. Retry SHALL send the original text and intent action under a new request ID without a second user message; Skip SHALL drop the failed exchange. New text SHALL join a waiting queue, or be sent at once when nothing waits.
Enforced: frontend/src/composables/useChat.ts::useChat, frontend/src/components/CommandBar.vue::chat-retry

#### Scenario: Retry
- **WHEN** the user chooses Retry
- **THEN** one user message remains and the queue continues after a successful turn

Tests: frontend/tests/chatQueue.test.ts::queue pause on a failure::retries with one user message and then continues, frontend/tests/chatQueue.test.ts::queue pause on a failure::retries a failed cancellation as a cancellation, frontend/tests/chatQueue.test.ts::queue pause on a failure::does not lose the message when Retry is pressed during a manual save

#### Scenario: Skip
- **WHEN** the user chooses Skip
- **THEN** the failed exchange leaves the transcript and the next message is sent

Tests: frontend/tests/chatQueue.test.ts::queue pause on a failure::skips a rejected message and drops it from the transcript, frontend/tests/CommandBar.test.ts::CommandBar message queue (feature 0126)::offers Retry and Skip after an error, and only Retry when nothing waits

#### Scenario: Nothing queued
- **WHEN** a turn fails with an empty queue and the user submits new text
- **THEN** the new text is sent at once

Tests: frontend/tests/chatQueue.test.ts::queue pause on a failure::sends new text at once when nothing is queued, and forgets the failure

#### Scenario: Unconfirmed result
- **WHEN** the result of a turn is unknown
- **THEN** Recover and Discard are offered instead, and the queue continues after either

Tests: frontend/tests/chatQueue.test.ts::unconfirmed result::resumes after Recover, frontend/tests/chatQueue.test.ts::unconfirmed result::resumes after Discard, frontend/tests/chatQueue.test.ts::unconfirmed result::retries the original text after Recover returns a stored failure

### Requirement: Full transcript offers a new chat
When the server answers `chat_transcript_limit`, the client SHALL hold the queue and offer New chat, which empties the thread, keeps the queue and a saved question, and sends the failed message first.
Enforced: frontend/src/composables/useChat.ts::useChat, frontend/src/components/CommandBar.vue::chat-new-thread

#### Scenario: New chat
- **WHEN** the user chooses New chat
- **THEN** the failed message starts the new thread and the queue follows

Tests: frontend/tests/chatQueue.test.ts::transcript limit::New chat clears the history, resends the message, and keeps the queue, frontend/tests/CommandBar.test.ts::CommandBar message queue (feature 0126)::offers only New chat when the transcript is full

#### Scenario: Failed answer
- **WHEN** the failed message answered a saved question
- **THEN** it is sent again as that answer

Tests: frontend/tests/chatQueue.test.ts::transcript limit::keeps the saved question when the message was its answer

### Requirement: Leaving with queued messages
With queued messages, the page SHALL ask before an Inertia visit or Logout, hold the queue while asking, and discard it before leaving. A reload or tab close SHALL trigger the browser confirmation. Partial reloads SHALL never be stopped.
Enforced: frontend/src/composables/useSchedulePageController.ts::useSchedulePageController, frontend/src/pages/Schedule.vue::logout

#### Scenario: Confirmed visit
- **WHEN** the user confirms leaving
- **THEN** the queue is emptied, nothing more is sent, and the same visit is repeated

Tests: frontend/tests/chatQueue.test.ts::discarding the queue::stops a visit, holds the queue, and repeats the visit after confirmation

#### Scenario: Cancelled visit
- **WHEN** the user stays
- **THEN** the queue continues

Tests: frontend/tests/chatQueue.test.ts::discarding the queue::continues the queue when the user stays

#### Scenario: Background reload
- **WHEN** the page reloads part of its data
- **THEN** the reload is not stopped

Tests: frontend/tests/chatQueue.test.ts::discarding the queue::never stops a partial reload or a prefetch

#### Scenario: Reload or tab close
- **WHEN** the browser is about to unload the page
- **THEN** it asks only while messages wait

Tests: frontend/tests/chatQueue.test.ts::discarding the queue::asks the browser to confirm a reload only while messages wait

## MODIFIED Requirements

### Requirement: Thread resets on scope change
Changing the active date SHALL clear messages, the pending ask and intent, the error, the message queue and the spinner while keeping the typed input; a user or session reset SHALL also clear the input and health; the same date SHALL be a no-op.
Enforced: frontend/src/composables/useChat.ts::useChat, frontend/src/composables/useChat.ts::clearSessionState

#### Scenario: Date change
- **WHEN** the page moves to another date
- **THEN** the thread and queue are cleared, an in-flight reply for the old date is dropped, and nothing more is sent

Tests: frontend/tests/useChat.test.ts::useChat::setActiveDate::clears thread on date change, frontend/tests/useChat.test.ts::useChat::setActiveDate::stale in-flight turn dropped on date change, frontend/tests/chatQueue.test.ts::discarding the queue::sends nothing to either day after a date change

#### Scenario: Same date
- **WHEN** the active date is set to its current value
- **THEN** nothing is cleared

Tests: frontend/tests/useChat.test.ts::useChat::setActiveDate::is a no-op when called with the same date (token does NOT advance)

### Requirement: Clear the thread
Clear SHALL reset messages, the pending ask, the error and the message queue and drop any in-flight reply while keeping the date and typed input; it SHALL be hidden for an empty thread and disabled for an unresolved request that is not in flight. With queued messages it SHALL ask first.
Enforced: frontend/src/composables/useChat.ts::clearThreadState, frontend/src/components/CommandBar.vue::requestClear

#### Scenario: Clear with messages
- **WHEN** the user clicks Clear
- **THEN** the transcript is emptied and the input kept

Tests: frontend/tests/useChat.test.ts::useChat::clearThread (logical cancel)::resets messages, pendingAsk, lastError; preserves activeDate and draftInput, frontend/tests/CommandBar.test.ts::CommandBar (chat dock)::Clear button calls clearThread when the thread has messages

#### Scenario: Clear during a request
- **WHEN** Clear runs while a reply is pending
- **THEN** the reply is dropped when it arrives and no queued message is sent

Tests: frontend/tests/useChat.test.ts::useChat::clearThread (logical cancel)::cancels in-flight turn: resolved response is dropped, frontend/tests/useChat.test.ts::useChat::clearThread (logical cancel)::cancels in-flight turn: rejected response also dropped, frontend/tests/chatQueue.test.ts::discarding the queue::sends nothing after Clear, even when the old reply arrives late

#### Scenario: Empty or unresolved
- **WHEN** the thread is empty or an unresolved request waits for recovery
- **THEN** Clear is hidden or disabled

Tests: frontend/tests/CommandBar.test.ts::CommandBar (chat dock)::Clear button is hidden when the thread is empty, frontend/tests/CommandBar.test.ts::CommandBar (chat dock)::clear button is disabled for an unresolved request that is no longer in flight

#### Scenario: Clear with queued messages
- **WHEN** the user clicks Clear while messages are queued
- **THEN** a dialog states how many will be discarded, and the queue is held until the user decides

Tests: frontend/tests/CommandBar.test.ts::CommandBar message queue (feature 0126)::asks before Clear discards the queue and holds the queue meanwhile

### Requirement: Frozen durable request
Before sending, the client SHALL store the frozen request body in sessionStorage per user and date, SHALL refuse to send and keep the message for Retry if it cannot, and SHALL retry the same body at most once immediately, never after a logical clear.
Enforced: frontend/src/utils/chatRequestRecovery.ts::storeChatRequest, frontend/src/composables/useChat.ts::useChat

#### Scenario: Storage unavailable
- **WHEN** sessionStorage rejects the write
- **THEN** nothing is sent and the message stays available through Retry

Tests: frontend/tests/chatRequestRecovery.test.ts::durable chat recovery::refuses to send if recovery storage is unavailable and keeps the message for Retry

#### Scenario: Clear before retry
- **WHEN** the thread is cleared after a failed transport attempt
- **THEN** no automatic retry is sent

Tests: frontend/tests/chatRequestRecovery.test.ts::durable chat recovery::does not issue an automatic transport retry after a logical clear

### Requirement: Pending intent
The client SHALL keep a well-formed server pending intent, send its ID, version and action with the next turn, offer an explicit cancel sent as a new request without Undo, and drop the intent and its question on `pending_intent_stale` or a schedule conflict.
Enforced: frontend/src/composables/useChat.ts::useChat

#### Scenario: Answering an intent
- **WHEN** the user answers a pending intent
- **THEN** the turn is bound to that intent's ID and version

Tests: frontend/tests/useChat.test.ts::useChat::binds answers to the server intent and advances its independent version

#### Scenario: Cancel
- **WHEN** the user cancels a pending intent
- **THEN** a cancellation request is sent without registering Undo

Tests: frontend/tests/useChat.test.ts::useChat::sends explicit cancellation as a new durable request without registering Undo, frontend/tests/CommandBar.test.ts::CommandBar (chat dock)::exposes cancellation for a saved intent and disables it during transport

#### Scenario: Stale intent
- **WHEN** the server reports the intent stale
- **THEN** the intent is dropped and the error stays visible

Tests: frontend/tests/useChat.test.ts::useChat::drops a stale intent but preserves the user's visible error, frontend/tests/chatQueue.test.ts::queue pause on a failure::drops the question with its intent after a schedule conflict

### Requirement: Dock and sidebar surfaces
A wide viewport SHALL show the collapsible chat sidebar with all messages and a narrow one the dock with the latest four, ignoring a stored collapse; switching SHALL swap surfaces, and an unsent draft SHALL survive collapse and remount. The collapsed rail SHALL mark queued messages and a chat that needs the user.
Enforced: frontend/src/pages/Schedule.vue::isWide, frontend/src/components/CommandBar.vue::visibleMessages

#### Scenario: Viewport switch
- **WHEN** the viewport changes from narrow to wide
- **THEN** the dock unmounts and the sidebar mounts

Tests: frontend/tests/Schedule.test.ts::Schedule.vue chat surface routing (feature 0008)::flipping the matchMedia listener from narrow to wide unmounts CommandBar and mounts ChatSidebar, frontend/tests/Schedule.test.ts::Schedule.vue chat surface routing (feature 0008)::narrow viewport ignores persisted sidebar=false (precedence rule)

#### Scenario: Message caps
- **WHEN** the thread has many messages
- **THEN** the dock shows the latest four and the sidebar all

Tests: frontend/tests/CommandBar.test.ts::CommandBar (chat dock)::variant=dock caps visible messages at 4 (latest only), frontend/tests/CommandBar.test.ts::CommandBar (chat dock)::variant=sidebar shows all messages (no cap)

#### Scenario: Draft survives
- **WHEN** the sidebar collapses and expands or the composer remounts
- **THEN** the unsent draft is kept

Tests: frontend/tests/ChatSidebar.test.ts::ChatSidebar — toggle behavior::preserves an unsent draft when collapsed and expanded, frontend/tests/CommandBar.test.ts::CommandBar (chat dock)::preserves an unsent draft across CommandBar remounts

#### Scenario: Collapsed rail
- **WHEN** the sidebar is collapsed while messages wait or the chat has a question, a failure or an unconfirmed request
- **THEN** the rail shows the queue length or an attention mark

Tests: frontend/tests/ChatSidebar.test.ts::ChatSidebar — collapsed rail marker (feature 0126)::shows the queue length, then a marker when the chat needs the user

### Requirement: Composer availability and shortcuts
The composer SHALL stay usable while a chat request is in flight, SHALL disable input while an unresolved request is stored or another write holds the schedule, SHALL focus on `/` pressed outside form fields, and SHALL clear and blur on Escape.
Enforced: frontend/src/components/CommandBar.vue::inputDisabled, frontend/src/components/CommandBar.vue::handleGlobalKeydown

#### Scenario: Processing or disabled
- **WHEN** a request is processing or the schedule is disabled
- **THEN** submit queues the text, or the textarea is disabled

Tests: frontend/tests/CommandBar.test.ts::CommandBar (chat dock)::accepts submit while isProcessing and clears the field once queued, frontend/tests/CommandBar.test.ts::CommandBar (chat dock)::disables the textarea when scheduleDisabled is provided as true

#### Scenario: Keyboard
- **WHEN** the user presses `/` outside a field or Escape in the composer
- **THEN** the composer focuses or clears and blurs

Tests: frontend/tests/CommandBar.test.ts::CommandBar (chat dock)::focuses the textarea on '/' when focus is outside form fields, frontend/tests/CommandBar.test.ts::CommandBar (chat dock)::clears input and blurs on Escape

#### Scenario: Suggestion chip
- **WHEN** the user selects a suggestion chip with an unsent draft in the field
- **THEN** the chip text is submitted as a command and the draft is kept

Tests: frontend/tests/CommandBar.test.ts::CommandBar (chat dock)::configurable suggestions (%s)::keeps an unsent draft when a suggestion is selected

### Requirement: Mobile chat panel
At 640 px and below in Dark 4a the chat dock SHALL rest as one 52 px row (ⓘ, a 16 px field, a 36 px send button muted and `aria-disabled` while empty), show a row of 32 px chips only while the field is focused, ride above the keyboard, and keep an open AI question and a failed turn visible at rest.
Enforced: frontend/src/components/CommandBar.vue::command-bar--mobile, frontend/src/components/ChatResultChip.vue::chat-result-chip--mobile, frontend/src/pages/Schedule.vue::mobileLayout

#### Scenario: Rest and send
- **WHEN** the panel is idle and text is typed
- **THEN** only the row shows and send turns coral and submits through the normal path

Tests: frontend/tests/CommandBar.test.ts::CommandBar on the phone (feature 0113)::rests as one row: no hint, chips or thread; ⓘ, field and a muted send, frontend/tests/CommandBar.test.ts::CommandBar on the phone (feature 0113)::enables send only with text and submits through the same path, frontend/tests/CommandBar.test.ts::CommandBar on the phone (feature 0113)::keeps an open AI question visible at rest, and Clear while focused

#### Scenario: Chip tap keeps the row
- **WHEN** a chip is tapped while the field is focused
- **THEN** the pointer-down is cancelled so focus stays, and the chip text is sent

Tests: frontend/tests/CommandBar.test.ts::CommandBar on the phone (feature 0113)::keeps the row while focus moves to a chip, and sends the chip text, frontend/tests/Schedule.test.ts::Schedule.vue Dark 4a mobile header (0113)::gives the phone the one-row chat dock and keeps the other layouts on the old dock

#### Scenario: Queue on the phone
- **WHEN** messages are queued
- **THEN** the resting panel shows only their count, and the focused panel lists them with remove buttons

Tests: frontend/tests/CommandBar.test.ts::CommandBar message queue (feature 0126)::shows only a count on the phone at rest and the list while focused
