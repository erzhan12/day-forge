## MODIFIED Requirements

### Requirement: Privacy policy disclosures
The privacy page MUST name the CalDAV, Todoist, Habitica and Google Calendar integrations, state that credentials are encrypted at rest, disclose AI egress and verbatim logging, carry the Google Limited Use statement and scopes, and cover revocation and deletion.
Enforced: backend/templates/legal/privacy.html::Limited Use

#### Scenario: Integrations and credentials
- **WHEN** the privacy page is fetched
- **THEN** it names all four integrations and says `encrypted at rest`

Tests: backend/tests/test_legal_pages.py::TestPrivacyDisclosures::test_names_every_stored_credential_integration, backend/tests/test_legal_pages.py::TestPrivacyDisclosures::test_states_credentials_are_encrypted_at_rest

#### Scenario: AI egress and logging
- **WHEN** the privacy page is fetched
- **THEN** it discloses the prior conversation and server-built summary sent by chat, that clearing the thread keeps server records, draft generation, generic labels for imported event titles, and that AI messages are logged verbatim

Tests: backend/tests/test_legal_pages.py::TestPrivacyDisclosures::test_discloses_transcript_and_pending_summary_egress, backend/tests/test_legal_pages.py::TestPrivacyDisclosures::test_discloses_draft_history_egress, backend/tests/test_legal_pages.py::TestPrivacyDisclosures::test_discloses_imported_title_redaction_and_schedule_metadata, backend/tests/test_legal_pages.py::TestPrivacyDisclosures::test_states_ai_messages_are_logged_verbatim

#### Scenario: Google data use
- **WHEN** the privacy page is fetched
- **THEN** it cites the Google API Services User Data Policy and Limited Use, lists `calendar.readonly` and `userinfo.email`, and links Google account permissions for revocation

Tests: backend/tests/test_legal_pages.py::TestPrivacyDisclosures::test_carries_the_google_limited_use_disclosure, backend/tests/test_legal_pages.py::TestPrivacyDisclosures::test_declares_google_scopes_and_read_only_access, backend/tests/test_legal_pages.py::TestPrivacyDisclosures::test_explains_how_to_revoke_google_access

#### Scenario: Retention and cache window
- **WHEN** the privacy page is fetched
- **THEN** it has a `Retention and deletion` section and says events are cached `five minutes by default`, matching the 300-second CalDAV and Google cache defaults

Tests: backend/tests/test_legal_pages.py::TestPrivacyDisclosures::test_covers_deletion, backend/tests/test_legal_pages.py::TestPrivacyDisclosures::test_cache_window_prose_matches_the_settings_it_describes

#### Scenario: Task titles
- **WHEN** the privacy page is fetched
- **THEN** it says that task text stays out of AI prompts until the user adds a task to the day, and that adding it sends the title to the AI provider

Tests: backend/tests/test_legal_pages.py::TestPrivacyDisclosures::test_discloses_task_title_egress_on_add_to_day
