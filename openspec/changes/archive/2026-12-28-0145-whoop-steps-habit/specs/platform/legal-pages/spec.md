# platform/legal-pages Delta

## MODIFIED Requirements

### Requirement: habit-reward disclosure
The privacy page MUST name the stored habit-reward key and say that Habitica's completion history is read in the background and that the habit ID and date are sent to habit-reward. It MUST also say what a WHOOP step goal reads, stores and sends.
Enforced: backend/templates/legal/privacy.html::habit-reward

#### Scenario: Background sending
- **WHEN** the privacy page is fetched
- **THEN** it says what habit-reward receives and that this also happens while Day Forge is closed

Tests: backend/tests/test_legal_pages.py::TestPrivacyDisclosures::test_states_what_habit_reward_receives_and_when

#### Scenario: Step goal
- **WHEN** the privacy page is fetched
- **THEN** it says that with a step goal the server reads WHOOP by itself, stores the dates and never sends the number of steps

Tests: backend/tests/test_legal_pages.py::TestPrivacyDisclosures::test_states_what_a_step_goal_reads_stores_and_sends
