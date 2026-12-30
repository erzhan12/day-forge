# frontend/chat-ui Specification

## Purpose
Client behavior of the Schedule page's AI chat. It covers the per-page thread shared by the dock and sidebar, thread resets on date and account changes and the Clear action, how a turn is frozen, stored and sent with one transport retry, recovery and discard of an unconfirmed request, pending-intent answers and cancellation, how responses update the transcript and Undo, error copy, and the choice between dock and sidebar.

## Requirements

### Requirement: One thread per page owner
The chat thread, input, health and request state SHALL belong to the page's schedule owner and be shared by the dock, sidebar and Regenerate button; another owner's thread and late responses SHALL stay separate.
Enforced: frontend/src/composables/useChat.ts::stateFor

#### Scenario: Two owners
- **WHEN** two schedule owners are active
- **THEN** their transcripts and inputs are independent

Tests: frontend/tests/useChat.test.ts::useChat::keeps two active owners' transcripts and input independent, frontend/tests/useChat.test.ts::useChat::keeps a new owner's chat isolated from an old owner's late response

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

### Requirement: Sending a turn
A non-blank trimmed turn SHALL append a user message and POST to the active date's chat endpoint with a new request UUID, the captured revision and the full transcript; with no active date it SHALL show `Chat not initialised — please reload the page.`
Enforced: frontend/src/composables/useChat.ts::useChat

#### Scenario: Request body
- **WHEN** the user sends a turn
- **THEN** the request carries identity, revision and transcript and its URL comes from the active date

Tests: frontend/tests/useChat.test.ts::useChat::sends identity, revision and transcript without reading the browser timezone, frontend/tests/useChat.test.ts::useChat::URL is derived from activeDate, not from any external argument

#### Scenario: No active date
- **WHEN** a turn is submitted before an active date is set
- **THEN** it is refused with the reload message

Tests: frontend/tests/useChat.test.ts::useChat::submitTurn refuses when activeDate is null

#### Scenario: Composer keys
- **WHEN** the user presses Enter, Shift+Enter or submits blank input
- **THEN** Enter sends, Shift+Enter inserts a newline and blank input is ignored

Tests: frontend/tests/CommandBar.test.ts::CommandBar (chat dock)::submits the turn on Enter without Shift, frontend/tests/CommandBar.test.ts::CommandBar (chat dock)::inserts a newline on Shift+Enter without submitting, frontend/tests/CommandBar.test.ts::CommandBar (chat dock)::ignores empty / whitespace-only input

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

### Requirement: Unconfirmed outcome blocks new turns
A success without a receipt matching the request UUID, or an in-progress, unavailable, network or 5xx result, SHALL keep the stored request, mark AI unhealthy, explain that the result is unconfirmed, and block new turns until Recover or Discard.
Enforced: frontend/src/composables/useChat.ts::useChat

#### Scenario: In-progress request
- **WHEN** the server reports the request still in progress
- **THEN** a new turn is blocked and Recover resends without a second user bubble

Tests: frontend/tests/chatRequestRecovery.test.ts::durable chat recovery::keeps an in-progress request, blocks a new turn, and recovers without a second user bubble, frontend/tests/CommandBar.test.ts::CommandBar (chat dock)::shows the unresolved request and recovery control while preventing a new turn or clear

#### Scenario: Remount
- **WHEN** the page remounts with a stored request
- **THEN** the frozen request is restored with its original revision and UUID

Tests: frontend/tests/chatRequestRecovery.test.ts::durable chat recovery::restores the frozen request after remount, preserves the original revision, and adds no invalid Undo, frontend/tests/chatRequestRecovery.test.ts::durable chat recovery::restores a frozen continuation after remount with the same intent and request UUID

#### Scenario: Stored terminal failure
- **WHEN** recovery returns a stored provider failure receipt
- **THEN** it is final and a later retry gets a new request ID

Tests: frontend/tests/chatRequestRecovery.test.ts::durable chat recovery::treats a stored provider failure as final and mints a new ID for an explicit retry, frontend/tests/chatRequestRecovery.test.ts::durable chat recovery::treats a stored unexpected-error 500 receipt as final, unlike a bare 500

### Requirement: Discard an unconfirmed request
Discard SHALL require confirmation warning that the request may already be applied, SHALL forget only the local record without touching the schedule or adding Undo, SHALL drop the unanswered user turn from the transcript, SHALL ignore its late reply and release the spinner, and the next turn SHALL get a new ID.
Enforced: frontend/src/composables/useChat.ts::useChat, frontend/src/components/CommandBar.vue::confirmDiscard

#### Scenario: Confirmed discard
- **WHEN** the user confirms Discard
- **THEN** the stored request is dropped without a schedule change or Undo

Tests: frontend/tests/chatRequestRecovery.test.ts::discarding an unconfirmed request::drops the stored request without touching the schedule, adds no Undo, and mints a new ID for the next turn, frontend/tests/CommandBar.test.ts::CommandBar (chat dock)::discards an unconfirmed request only after an explicit confirmation

#### Scenario: Cancelled confirmation
- **WHEN** the user chooses Keep
- **THEN** the request stays stored

Tests: frontend/tests/CommandBar.test.ts::CommandBar (chat dock)::keeps the request when the discard confirmation is cancelled

#### Scenario: Late reply
- **WHEN** the discarded request's reply arrives
- **THEN** it is ignored and the spinner is released

Tests: frontend/tests/chatRequestRecovery.test.ts::discarding an unconfirmed request::ignores a late response from the discarded request and releases the spinner

#### Scenario: Next turn after discard
- **WHEN** the user sends a turn after Discard
- **THEN** the discarded user turn is not in the transcript and roles still alternate user/assistant

Tests: frontend/tests/chatRequestRecovery.test.ts::discarding an unconfirmed request::removes the unanswered user turn so the next request keeps roles alternating, frontend/tests/chatRequestRecovery.test.ts::discarding an unconfirmed request::never sends two user turns in a row even if the thread ends with an unanswered one

### Requirement: Stored requests cleared at account boundaries
The app root SHALL remove stored chat bodies for other accounts, and all of them on Login, even when the Schedule page is not mounted; a page user or session reset SHALL clear that user's bodies.
Enforced: frontend/src/utils/chatRequestRecovery.ts::retainChatRequestsForUser, frontend/src/composables/scheduleWriteCoordinator.ts::provideScheduleWriteCoordinator

#### Scenario: Logout
- **WHEN** the user logs out with an unresolved request
- **THEN** the stored body is removed and no old-scope retry is sent

Tests: frontend/tests/chatRequestRecovery.test.ts::durable chat recovery::clears unresolved private bodies on Logout and prevents old-scope transport retries, frontend/tests/FocusIndicatorHost.test.ts::FocusIndicatorHost::clears persisted chat recovery bodies on Login even when Schedule is unmounted

### Requirement: Successful reply
A successful reply SHALL append an assistant message whose content is the ask or else the explanation, SHALL register one silent Undo for an applied change, and SHALL attach a result chip only for a full apply listing added, changed and removed blocks, ignoring sort_order-only changes.
Enforced: frontend/src/composables/useChat.ts::appliedResultFromDiff, frontend/src/composables/useChat.ts::useChat

#### Scenario: Applied turn
- **WHEN** the reply applies changes
- **THEN** user and assistant messages are kept and one Undo entry is pushed

Tests: frontend/tests/useChat.test.ts::useChat::happy path: apply turn appends user + assistant, pushes undo, reloads, frontend/tests/useChat.test.ts::useChat::stores only the applied schedule diff for the result chip

#### Scenario: Clarifying question
- **WHEN** the reply asks a question
- **THEN** the ask becomes the message content

Tests: frontend/tests/useChat.test.ts::useChat::clarifying-question turn stores ask in content (not explanation)

#### Scenario: Partial apply with ask
- **WHEN** a partial apply returns an ask
- **THEN** one Undo entry is pushed and the added block IDs are sent with the next turn

Tests: frontend/tests/useChat.test.ts::useChat::partial apply with a server ask pushes one undo entry and preserves the ask, frontend/tests/useChat.test.ts::useChat::sends IDs added before a partial apply ask on the next turn

#### Scenario: Reorder only
- **WHEN** only sort_order changed
- **THEN** no chip change is listed

Tests: frontend/tests/useChat.test.ts::useChat::does not treat a sort_order-only reorder as an applied chip change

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

### Requirement: Failed reply copy
A definite failure SHALL keep the user message and append an assistant error message sent later as `is_error`; a schedule conflict SHALL show the retry message, 503 SHALL show `AI is unavailable — manual editing still works.`, others the server error or `AI chat failed`.
Enforced: frontend/src/composables/useChat.ts::useChat, frontend/src/utils/aiScheduleConflict.ts::SCHEDULE_CHANGED_RETRY_MESSAGE

#### Scenario: Schedule changed
- **WHEN** the reply is `409 schedule_changed`
- **THEN** the retry message is shown and the page reloads without Undo

Tests: frontend/tests/useChat.test.ts::useChat::409 schedule_changed shows retry message, reloads, no undo, apiHealthy true, frontend/tests/useChat.test.ts::useChat::unrelated 409 stays an ordinary error without reload

#### Scenario: Other failure
- **WHEN** the reply fails with an ordinary error
- **THEN** an error message is appended and sent as `is_error` next turn

Tests: frontend/tests/useChat.test.ts::useChat::error path keeps user message and appends synthetic assistant error, frontend/tests/useChat.test.ts::useChat::sends is_error on failure bubbles, frontend/tests/useChat.test.ts::useChat fallback-literal guard::submitTurn surfaces the exact fallback literal on an empty errors map

### Requirement: AI health indicator
A network failure or a 502, 503 or 504 reply SHALL mark AI unhealthy and show an unhealthy status dot; a successful reply or schedule conflict SHALL mark it healthy.
Enforced: frontend/src/composables/useChat.ts::useChat

#### Scenario: Unhealthy
- **WHEN** health is false
- **THEN** the dock renders an unhealthy status dot

Tests: frontend/tests/CommandBar.test.ts::CommandBar (chat dock)::renders an unhealthy status dot when apiHealthy is false

### Requirement: Spinner belongs to the latest request
Only the latest request SHALL clear the processing spinner, so an older reply or rejection cannot end a newer request's spinner.
Enforced: frontend/src/composables/useChat.ts::useChat

#### Scenario: Out-of-order replies
- **WHEN** an older request resolves while a newer one is pending
- **THEN** the newer request keeps the spinner

Tests: frontend/tests/useChat.test.ts::useChat::token-race: old-A resolution must not clear new-B spinner, frontend/tests/useChat.test.ts::useChat::token-race: B-rejecting + A-succeeding still leaves B owning the spinner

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

### Requirement: Mobile privacy hint sits behind the info control
At 640 px and below in Dark 4a the chat panel SHALL replace the privacy line with an ⓘ control that stays on the input row in every state and opens the full text, and SHALL never remove the hint. Desktop and the tablet dock SHALL keep the hint visible before the first keystroke.
Enforced: frontend/src/components/CommandBar.vue::chat-privacy-info, frontend/scripts/playwright/ai-chat-privacy-hint-always-on.mjs::State E

#### Scenario: Rest state
- **WHEN** the mobile panel is idle
- **THEN** ⓘ opens the full privacy text and no hint line is shown

Tests: frontend/tests/CommandBar.test.ts::CommandBar on the phone (feature 0113)::opens the full privacy text in a sheet behind ⓘ and closes it, frontend/tests/CommandBar.test.ts::CommandBar on the phone (feature 0113)::leaves the desktop dock unchanged without the mobile prop

#### Scenario: Focused field
- **WHEN** the mobile field is focused
- **THEN** the chips appear, no extra hint line appears, and ⓘ still opens the full text

Tests: frontend/tests/CommandBar.test.ts::CommandBar on the phone (feature 0113)::shows the chips while the field is focused and keeps ⓘ as the only privacy control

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

#### Scenario: Second attempt while asking
- **WHEN** another visit starts while the page is still asking
- **THEN** it replaces the first: confirming performs only the latest visit, and staying performs neither

Tests: frontend/tests/chatQueue.test.ts::discarding the queue::repeats only the latest visit when a second one arrives while asking, frontend/tests/chatQueue.test.ts::discarding the queue::drops both visits and continues the queue when the user stays after a second one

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

### Requirement: Text of a failed AI call
A 503 with the code `ai_timeout`, `ai_provider_error` or `ai_invalid_reply` SHALL show the server's detail in the chat and for a draft. Any other 503 SHALL show the fixed "AI is unavailable" text.
Enforced: frontend/src/utils/aiFailure.ts::isAiFailureCode, frontend/src/composables/useChat.ts::useChat, frontend/src/composables/useDraft.ts::useDraft

#### Scenario: Failed call
- **WHEN** the reply is a 503 with one of these codes
- **THEN** the server's detail is shown and the request counts as finished

Tests: frontend/tests/chatRequestRecovery.test.ts::treats a stored provider failure as final and mints a new ID for an explicit retry, frontend/tests/useDraft.test.ts::shows the server's text for a failed AI call

#### Scenario: AI not configured
- **WHEN** the reply is a 503 without a code
- **THEN** the fixed text is shown

Tests: frontend/tests/chatRequestRecovery.test.ts::shows the fixed text when the AI is not configured
