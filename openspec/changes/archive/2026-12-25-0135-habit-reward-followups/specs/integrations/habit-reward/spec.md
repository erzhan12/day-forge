## ADDED Requirements

### Requirement: Limits per user
A user SHALL have at most 100 pairs. Listing the items and creating a pair read Habitica live and SHALL share a limit of 120 reads an hour per user.
Enforced: backend/habit_reward_sync/views.py::links, backend/habit_reward_sync/views.py::_read_items

#### Scenario: Too many pairs
- **WHEN** a user with 100 pairs adds another
- **THEN** the answer is 409 and nothing is stored

Tests: backend/tests/test_habit_reward_views.py::TestLinks::test_number_of_pairs_is_limited

#### Scenario: Too many reads
- **WHEN** the hour's reads are used up
- **THEN** both endpoints answer 429 without asking Habitica

Tests: backend/tests/test_habit_reward_views.py::TestItems::test_live_reads_share_one_limit

## MODIFIED Requirements

### Requirement: Pair management
A user SHALL pair a Habitica Daily, or a Habit with "+", that their account has now, with a positive habit ID. An item and a habit ID SHALL each have at most one pair per user. New and resumed pairs SHALL count from that moment. Users MUST NOT reach each other's pairs.
Enforced: backend/habit_reward_sync/views.py::links, backend/habit_reward_sync/views.py::resume_link, backend/habit_reward_sync/views.py::link_detail, backend/habitica_sync/service.py::fetch_pairable_items

#### Scenario: Choice of items
- **WHEN** the items are listed
- **THEN** group tasks and Habits without "+" are left out

Tests: backend/tests/test_habit_reward_views.py::TestItems::test_lists_own_dailies_and_habits_with_plus

#### Scenario: Create
- **WHEN** the user pairs an item in Settings
- **THEN** the page first says that a completion cannot be undone and saves only after the confirmation

Tests: backend/tests/test_habit_reward_views.py::TestLinks::test_pairs_an_item_from_now_on, frontend/tests/HabitRewardPanel.test.ts::HabitRewardPanel::creates a pair only after its confirmation

#### Scenario: Duplicate
- **WHEN** the item or the habit ID already has a pair
- **THEN** the answer is 409 and nothing is stored

Tests: backend/tests/test_habit_reward_views.py::TestLinks::test_item_and_habit_have_one_pair_each

#### Scenario: Resume
- **WHEN** a paused pair is resumed
- **THEN** it counts from now and what it missed is not sent

Tests: backend/tests/test_habit_reward_views.py::TestLinks::test_resume_starts_from_now, backend/tests/test_habit_reward_views.py::TestLinks::test_resume_of_a_paused_pair_needs_habitica

#### Scenario: Resume an active pair
- **WHEN** a pair that is not paused is resumed
- **THEN** it does not change, also without Habitica

Tests: backend/tests/test_habit_reward_views.py::TestLinks::test_resume_leaves_an_active_pair_alone

#### Scenario: Resume while the feature is off
- **WHEN** the server has no encryption key
- **THEN** the answer is 503 and the pair stays paused

Tests: backend/tests/test_habit_reward_views.py::TestLinks::test_resume_is_refused_while_disabled

#### Scenario: Another user's pair
- **WHEN** a user names a pair that is not theirs
- **THEN** it does not change

Tests: backend/tests/test_habit_reward_views.py::TestLinks::test_another_users_pair_is_out_of_reach
