# ai/chat-intents Specification

## Purpose
A chat turn that ends with a question, or leaves part of a request unresolved, stores a server-owned pending intent. A later turn may continue it only within the saved scope: the missing fields and target choices recorded on the server, not anything the client transcript claims. Intent state, schedule writes and the request receipt commit in one transaction. The request contract is in `ai/chat` and the mutation rules are in `ai/chat-mutations`.

## Requirements

### Requirement: Pending intent reference validation
The system SHALL accept `pending_intent_id`, `pending_intent_version` and `intent_action` only as a canonical UUID, a positive integer version and one of `new`, `continue` or `cancel`, and SHALL reject anything else with 400 `errors.pending_intent` before any write.
Enforced: backend/ai/pending_intents.py::parse_reference, backend/ai/views.py::ai_chat

#### Scenario: Malformed reference
- **WHEN** the id is not a canonical UUID, the version is missing or a boolean, the id is missing, or `cancel` is sent without a reference
- **THEN** the response is 400 and no Schedule row or request claim is created

Tests: backend/tests/test_ai_pending_intents.py::test_invalid_reference_does_not_write

### Requirement: Pending intent creation
The system SHALL store a server-owned pending intent whenever a 200 turn ends with an ask: one open record per owner and schedule, with the source message, question, bounded item scope, accepted block IDs, revision, post-write fingerprint and a fixed 15-minute expiry, returned as `pending_intent`.
Enforced: backend/ai/pending_intents.py::finish, backend/ai/pending_intents.py::validate_items, backend/ai/models.py::PendingIntent

#### Scenario: Question recorded
- **WHEN** a turn returns a clarifying question
- **THEN** a pending intent with version 1 is created and the response carries its id, version, expiry and ask

Tests: backend/tests/test_ai_pending_intents.py::test_question_is_durable_and_replay_does_not_replace_it

#### Scenario: Unresolved work without a model question
- **WHEN** a plan applies part of a request and leaves work unresolved, but the model asked nothing
- **THEN** the response carries a generic pending question, `partial: true`, and an open intent holding the accepted block IDs

Tests: backend/tests/test_ai_pending_intents.py::test_partial_plan_without_model_question_keeps_scope_and_accepted_ids

#### Scenario: Scope stays bounded
- **WHEN** model-proposed pending actions name targets outside the schedule or invalid fields
- **THEN** they are rejected and cannot grant new targets

Tests: backend/tests/test_ai_service_chat.py::TestServerOwnedPendingContext::test_pending_targets_are_owned, backend/tests/test_ai_pending_intents.py::test_target_choices_and_known_fields_are_bounded

### Requirement: Pending intent continuation
The system SHALL let a request referencing an open intent by id and version apply only actions that answer saved missing fields within saved targets, each permission once. Expanded actions return 409 `pending_intent_scope` unless a guard question applies; a stale, expired or changed-context intent returns 409 `pending_intent_stale` before the provider call.
Enforced: backend/ai/pending_intents.py::capture, backend/ai/pending_intents.py::finish

#### Scenario: Answer resolves once
- **WHEN** the user answers the pending question within its scope
- **THEN** the change applies, the intent becomes resolved and a second answer returns 409

Tests: backend/tests/test_ai_pending_intents.py::test_answer_uses_server_scope_and_resolves_once, backend/tests/test_ai_pending_concurrency.py::test_two_processes_answer_one_intent

#### Scenario: Reply widens the scope
- **WHEN** the reply's actions go beyond the saved targets or fields
- **THEN** the response is 409 `pending_intent_scope`, nothing is written and the intent stays open

Tests: backend/tests/test_ai_pending_intents.py::test_expanded_actions_are_rejected_atomically, backend/tests/test_ai_pending_intents.py::test_repeated_question_cannot_expand_target_or_fields, backend/tests/test_ai_relative_guard_recovery.py::test_relative_guard_scope_rejects_expansion, backend/tests/test_ai_relative_guard_recovery.py::test_relative_guard_derived_duration_is_locked

#### Scenario: Stale or foreign intent
- **WHEN** the intent is closed, expired, of another owner or day, has an old version, or the schedule or policy context changed
- **THEN** the response is 409 `pending_intent_stale` without a provider call or rate-limit token, and an outdated intent is marked stale

Tests: backend/tests/test_ai_pending_intents.py::test_stale_or_foreign_scope_does_not_call_provider, backend/tests/test_ai_pending_intents.py::test_gap_change_invalidates_pending_intent, backend/tests/test_ai_pending_intents.py::test_deleted_schedule_is_not_recreated_by_an_old_intent, backend/tests/test_ai_relative_guard_recovery.py::test_relative_guard_scope_rejects_stale_reference

#### Scenario: Follow-up question
- **WHEN** a continuation ends with another question
- **THEN** the same intent's version increases, unanswered siblings are retained, and the expiry is not extended

Tests: backend/tests/test_ai_pending_intents.py::test_ask_only_turn_advances_version_without_extending_expiry, backend/tests/test_ai_pending_intents.py::test_remaining_sibling_is_retained_after_one_answer

#### Scenario: Relative-guard question during a continuation
- **WHEN** a continuation is blocked by the relative-add guard
- **THEN** no permission is consumed, the saved items stay unchanged even if the reply proposes pending work, and a corrected answer applies

Tests: backend/tests/test_ai_relative_guard_recovery.py::test_relative_guard_reask_preserves_multiple_permissions

#### Scenario: Partial multi-add completion
- **WHEN** an answer applies some of several saved adds
- **THEN** the remaining adds stay pending with the accepted block IDs, and replaying an accepted add is rejected atomically

Tests: backend/tests/test_ai_relative_guard_recovery.py::test_relative_guard_multi_add_can_complete_in_parts

### Requirement: Pending intent cancellation
The system SHALL cancel an open intent on `intent_action: "cancel"` without calling the provider, or when the model classifies the reply as `cancel`. Cancellation writes no schedule change and returns "Pending request cancelled." with `pending_intent: null`.
Enforced: backend/ai/pending_intents.py::finish, backend/ai/views.py::ai_chat

#### Scenario: Explicit cancel
- **WHEN** the client sends `intent_action: "cancel"` for the open intent
- **THEN** the intent becomes cancelled, the revision is unchanged and the result replays for the same request id

Tests: backend/tests/test_ai_pending_intents.py::test_explicit_cancel_is_provider_independent_and_replayable

#### Scenario: Free-text cancel with stray actions
- **WHEN** the model classifies a reply as cancel but also returns actions
- **THEN** no actions apply and the intent becomes cancelled

Tests: backend/tests/test_ai_pending_intents.py::test_free_text_cancel_discards_even_incorrect_model_actions

### Requirement: Scope for relative-add guard questions
The system SHALL save one add permission per add the relative-add guard interrupts on a fresh turn: title, category and a derivable duration known, start and end missing. Model and replay-guard questions get none; a model copy of an interrupted add is replaced. Other actions are not saved.
Enforced: backend/ai/pending_intents.py::relative_guard_add_items, backend/ai/pending_intents.py::merge_guard_items, backend/ai/pending_intents.py::finish, backend/ai/views.py::_relative_guard_response

#### Scenario: Interrupted adds become permissions
- **WHEN** the guard asks about one or several executable adds
- **THEN** each becomes a pending permission in action order and an answer naming the anchor applies them

Tests: backend/tests/test_ai_relative_guard_recovery.py::test_fresh_relative_guard_saves_scope_and_accepts_anchor_answer, backend/tests/test_ai_relative_guard_recovery.py::test_fresh_relative_guard_keeps_all_pending_adds

#### Scenario: Duration sources
- **WHEN** an interrupted add has an explicit duration or a positive five-minute interval
- **THEN** that duration is known; otherwise it is missing

Tests: backend/tests/test_ai_relative_guard_recovery.py::test_relative_guard_scope_duration_sources

#### Scenario: Structured siblings
- **WHEN** the model also returns pending work
- **THEN** distinct siblings are kept, and a copy of an interrupted add is dropped unless its known duration differs

Tests: backend/tests/test_ai_relative_guard_recovery.py::test_relative_guard_preserves_structured_pending_sibling, backend/tests/test_ai_relative_guard_recovery.py::test_relative_guard_scope_overflow_is_rejected

#### Scenario: Only adds are saved
- **WHEN** the interrupted turn also removes or updates a block
- **THEN** only the adds are saved, and a reply repeating the other action returns 409

Tests: backend/tests/test_ai_relative_guard_recovery.py::test_relative_guard_mixed_turn_keeps_only_adds

#### Scenario: Other questions keep their scope
- **WHEN** the model asks without pending actions, or the replay guard asks
- **THEN** no executable scope is derived

Tests: backend/tests/test_ai_pending_intents.py::test_old_format_question_has_no_executable_scope, backend/tests/test_ai_relative_guard_recovery.py::test_replay_guard_does_not_seed_relative_scope

#### Scenario: New command during the question
- **WHEN** a bound reply is reinterpreted as a new relative add
- **THEN** the old intent is cancelled and the new one holds only the new command's adds

Tests: backend/tests/test_ai_relative_guard_recovery.py::test_new_command_during_guard_question_gets_its_own_scope

### Requirement: Guard question before scope rejection
The system SHALL answer a continuation that fails the scope check with the relative-add guard's question when the guard has one and every reply action is an add matching the title and category of a distinct saved add whose start and end are missing. The scope, expiry and schedule stay unchanged; every other reply keeps the 409.
Enforced: backend/ai/pending_intents.py::finish, backend/ai/pending_intents.py::probe_allowed, backend/ai/views.py::_relative_guard_probe_sync

#### Scenario: Untimed answer after an anchor reply
- **WHEN** the user names the anchor and the model returns an untimed add
- **THEN** the response asks for a start time after that anchor, nothing is written and the version advances

Tests: backend/tests/test_ai_relative_guard_recovery.py::test_relative_guard_untimed_answer_gets_time_question

#### Scenario: Guard has no question
- **WHEN** the guard is silent for the reply, the replay guard flags it, or the schedule context changed
- **THEN** the 409 stands, the intent stays open and nothing is applied

Tests: backend/tests/test_ai_relative_guard_recovery.py::test_scope_failure_without_guard_question_stays_409, backend/tests/test_ai_relative_guard_recovery.py::test_probe_fallbacks_keep_scope_409_on_replay_hit, backend/tests/test_ai_relative_guard_recovery.py::test_probe_fallbacks_keep_scope_409_on_changed_context

#### Scenario: Reply outside the identity gate
- **WHEN** the scope is empty, the reply names an unsaved title, carries a non-add action, or the saved add already has a start
- **THEN** the guard is not consulted and the 409 stands

Tests: backend/tests/test_ai_relative_guard_recovery.py::test_probe_is_not_consulted_for_unscoped_replies

#### Scenario: Untimed independent sibling
- **WHEN** a continuation times the related add but leaves an independent sibling untimed
- **THEN** the 409 stands until every pending add is timed

Tests: backend/tests/test_ai_relative_guard_recovery.py::test_relative_guard_untimed_independent_sibling_stays_409

### Requirement: Confirmation replies to a pending question
The system SHALL treat a short confirmation such as "yes", "ok", "sure", "anyway" or "add anyway", including one-typo variants, answering an open intent as a continuation, never a new command. When every saved item is an add with known title, category, start and end, it SHALL apply them from the saved scope without a provider call or rate-limit token.
Enforced: backend/ai/views.py::ai_chat, backend/ai/confirmation.py::is_confirmation, backend/ai/confirmation.py::confirmed_pending_adds

#### Scenario: Complete proposal applies without the provider
- **WHEN** the saved add only awaits confirmation and the user replies "add anyway" or "add anywhay"
- **THEN** the add is written once, the intent resolves, no provider is called, and the explanation notes a past start or a missing default gap

Tests: backend/tests/test_ai_pending_intents.py::test_confirmation_applies_complete_pending_add_without_provider, backend/tests/test_ai_confirmation.py::test_complete_pending_add_becomes_executable, backend/tests/test_ai_confirmation.py::test_past_start_and_missing_gap_are_soft_notes, backend/tests/test_ai_pending_intents.py::test_repeated_confirmation_after_the_intent_is_consumed

#### Scenario: Weak words need a pair
- **WHEN** the reply is a lone "go", "fine", "ahead" or "равно"
- **THEN** it is not a confirmation and goes to the provider as an ordinary reply, while "go ahead" and "всё равно" confirm

Tests: backend/tests/test_ai_pending_intents.py::test_lone_weak_word_does_not_apply_a_complete_proposal, backend/tests/test_ai_pending_intents.py::test_confirming_pair_applies_a_complete_proposal, backend/tests/test_ai_confirmation.py::test_not_confirmations

#### Scenario: Proposal with a contradictory duration
- **WHEN** a newly saved add has a start and end that disagree with its duration
- **THEN** the interval is kept, the duration is dropped and a confirmation applies the interval; a continuation never drops a saved duration

Tests: backend/tests/test_ai_pending_intents.py::test_confirmation_applies_the_interval_of_an_inconsistent_proposal, backend/tests/test_ai_pending_intents.py::test_continuation_keeps_a_locked_duration

#### Scenario: Confirmation is never a new command
- **WHEN** a confirmation answers a question whose saved items still need the provider and the model labels it `new`
- **THEN** the provider is called once and the saved scope decides what applies

Tests: backend/tests/test_ai_pending_intents.py::test_confirmation_is_never_restarted_as_a_new_command, backend/tests/test_ai_pending_intents.py::test_confirmation_of_incomplete_scope_makes_one_provider_call, backend/tests/test_ai_pending_intents.py::test_new_command_during_confirmation_question_is_still_new

#### Scenario: Question without saved scope
- **WHEN** a confirmation answers an old-format question with no saved items
- **THEN** the reply is judged as a fresh turn that kept the saved context, under the replay and relative-add guards

Tests: backend/tests/test_ai_pending_intents.py::test_confirmation_of_old_format_question_is_a_fresh_turn_with_context

#### Scenario: Confirmed add is rejected
- **WHEN** the planner rejects a confirmed add, for example for a conflict
- **THEN** nothing is written, the explanation says so, and the add stays pending with its title, category and duration locked and only its placement open

Tests: backend/tests/test_ai_pending_intents.py::test_confirmation_of_conflicting_pending_add_writes_nothing

#### Scenario: Some confirmed adds are rejected
- **WHEN** a confirmed proposal holds several adds and the planner rejects some of them
- **THEN** the explanation names only the adds that were written, and each rejected add stays pending with only its placement open

Tests: backend/tests/test_ai_pending_intents.py::test_confirmed_adds_explanation_names_only_applied_adds, backend/tests/test_ai_pending_intents.py::test_confirmed_adds_explanation_skips_a_rejected_first_add

#### Scenario: Confirmed add breaks a relative request
- **WHEN** the confirmed add answers a relative request such as "add Vocal after Gym" and its saved times break that relation
- **THEN** the relative-add guard asks for a time, nothing is written, no provider is called, and every add stays pending with only its placement open and the duration of its confirmed interval

Tests: backend/tests/test_ai_pending_intents.py::test_confirmed_relative_add_that_breaks_the_relation_asks, backend/tests/test_ai_pending_intents.py::test_confirmed_relative_add_that_keeps_the_relation_applies, backend/tests/test_ai_pending_intents.py::test_guard_blocked_confirmation_reopens_every_add, backend/tests/test_ai_pending_intents.py::test_reopened_duration_comes_from_the_confirmed_interval

#### Scenario: Confirmed add without one anchor
- **WHEN** the confirmed add answers a request without one anchor, such as "add Vocal after the workout" or "add Vocal after Gym and before Lunch"
- **THEN** the confirmation settles a relation whose anchor names no block, so the saved times apply; a relation naming one block is still checked, and one naming several blocks still asks which block

Tests: backend/tests/test_ai_pending_intents.py::test_confirmed_proposal_without_one_anchor_applies_its_times, backend/tests/test_ai_pending_intents.py::test_confirmed_proposal_with_an_ambiguous_anchor_still_asks, backend/tests/test_ai_relative_add_guard.py::test_confirmed_two_relation_proposal_checks_each_resolved_anchor

#### Scenario: Side question keeps the pending question
- **WHEN** a `read` reply answers a side question during an open intent
- **THEN** the intent stays open and the response repeats its saved question

Tests: backend/tests/test_ai_pending_intents.py::test_read_keeps_the_original_pending_question

### Requirement: Questions about a task item
A pending intent opened by a source turn SHALL store the item's provider and ID and only its one add. The answer that creates the block SHALL link it to the item. Cancelling or a new command MUST drop the item. The relative-add guard SHALL ignore the button's own message and still check the user's replies.
Enforced: backend/ai/models.py::PendingIntent, backend/ai/source_task.py::without_source_text, backend/ai/views.py::ai_chat

#### Scenario: Answer creates the block
- **WHEN** the add conflicts with a block and the user answers with a free time
- **THEN** the block is added at that time and linked to the item

Tests: backend/tests/test_ai_source_task.py::test_a_conflict_asks_and_the_answer_links_the_block

#### Scenario: Cancel or new command
- **WHEN** the user cancels the question or sends an unrelated command
- **THEN** no later block is linked to the item

Tests: backend/tests/test_ai_source_task.py::test_cancel_or_a_new_command_drops_the_link

#### Scenario: Reply with a relation
- **WHEN** the reply places the item relative to another block
- **THEN** the relative-add guard checks it as for any add

Tests: backend/tests/test_ai_source_task.py::test_a_reply_with_a_relation_is_still_checked

### Requirement: Open duration of a saved add
When an add finds no free slot, or a source turn's add is not placed, the system SHALL save its duration (25 minutes when none was given) as both known and missing. The answer MAY keep it or name another one, with a time or alone. Follow-up questions keep the duration open.
Enforced: backend/ai/pending_intents.py::unresolved_items, backend/ai/pending_intents.py::matching_item, backend/ai/pending_intents.py::refine_question

#### Scenario: Another duration with a time
- **WHEN** no slot fits and the answer adds the same title at 15:00-15:15
- **THEN** the block is added with that length and linked to the item of a source turn

Tests: backend/tests/test_ai_source_task.py::test_no_slot_answer_may_name_another_duration, backend/tests/test_ai_source_task.py::test_a_conflict_answer_may_name_another_duration

#### Scenario: Another duration alone
- **WHEN** the answer names only a shorter duration
- **THEN** a free slot is searched again, and if none fits one add stays pending with the new duration

Tests: backend/tests/test_ai_source_task.py::test_a_shorter_duration_alone_searches_again_and_keeps_one_question

#### Scenario: Another block
- **WHEN** the answer adds another title or a second block
- **THEN** the response is 409 `pending_intent_scope`

Tests: backend/tests/test_ai_source_task.py::test_no_slot_answer_cannot_add_something_else

### Requirement: Saved category of an answered add
When an answer to a pending question is one add that names a saved add by title but with another category, the system SHALL use the saved category and replace the model's text with "Added <title>.".
Enforced: backend/ai/pending_intents.py::keep_saved_category, backend/ai/views.py::ai_chat

#### Scenario: Model changes the category
- **WHEN** the reply repeats the saved title with another category
- **THEN** the block is added with the saved category

Tests: backend/tests/test_ai_source_task.py::test_no_slot_answer_may_name_another_duration, backend/tests/test_ai_relative_guard_recovery.py::test_relative_guard_answer_keeps_the_saved_category

### Requirement: Unchanged boundary in an answer
When a saved question about one block misses only its start or only its end and the only saved field is the other boundary, a single answer that repeats just that boundary SHALL change that end alone, without checking the kept one as new. The response text says which end changed.
Enforced: backend/ai/pending_intents.py::keep_current_boundary, backend/ai/views.py::ai_chat

#### Scenario: Only the start changes
- **WHEN** the chat asked when the block should end and the answer gives only the saved start
- **THEN** the start changes and the current end stays, for move, resize and update

Tests: backend/tests/test_ai_pending_intents.py::test_start_only_answer_keeps_the_current_end, backend/tests/test_ai_pending_intents.py::test_start_only_answer_also_settles_an_open_duration, backend/tests/test_ai_pending_intents.py::test_the_kept_end_is_not_checked_as_a_new_one, backend/tests/test_ai_pending_intents.py::test_kept_boundary_that_cannot_apply_says_so

#### Scenario: Only the end changes
- **WHEN** the chat asked for the start and the answer gives only the saved end
- **THEN** the end changes and the current start stays

Tests: backend/tests/test_ai_pending_intents.py::test_end_only_answer_keeps_the_current_start

#### Scenario: Another change
- **WHEN** the answer has another time, another field or another block
- **THEN** the response is 409 `pending_intent_scope`

Tests: backend/tests/test_ai_pending_intents.py::test_kept_boundary_does_not_widen_the_scope, backend/tests/test_ai_pending_intents.py::test_kept_boundary_ignores_another_block
