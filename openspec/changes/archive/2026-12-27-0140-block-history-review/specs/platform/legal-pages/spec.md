## MODIFIED Requirements

### Requirement: Change history disclosure
The privacy page MUST say that block changes are recorded, and that the recorded details of deleted and edited blocks stay in that history until the account is deleted.
Enforced: backend/templates/legal/privacy.html::change history

#### Scenario: Deleted blocks
- **WHEN** the privacy page is fetched
- **THEN** it describes the change history and does not promise that deleting a block erases it from the database

Tests: backend/tests/test_legal_pages.py::TestPrivacyDisclosures::test_discloses_the_block_change_history
