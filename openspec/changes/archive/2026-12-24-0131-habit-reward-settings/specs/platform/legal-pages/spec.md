## ADDED Requirements

### Requirement: habit-reward disclosure
The privacy page MUST name the stored habit-reward key and say that Habitica's completion history is read in the background and that the habit ID and date are sent to habit-reward.
Enforced: backend/templates/legal/privacy.html::habit-reward

#### Scenario: Background sending
- **WHEN** the privacy page is fetched
- **THEN** it says what habit-reward receives and that this also happens while Day Forge is closed

Tests: backend/tests/test_legal_pages.py::TestPrivacyDisclosures::test_states_what_habit_reward_receives_and_when
