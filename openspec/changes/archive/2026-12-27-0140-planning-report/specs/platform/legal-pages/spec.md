## ADDED Requirements

### Requirement: Export token disclosure
The privacy page MUST say what the holder of an export token can read, including an assistant connected through MCP, and that this covers the titles and times of deleted blocks.
Enforced: backend/templates/legal/privacy.html::export token

#### Scenario: Deleted titles through the token
- **WHEN** the privacy page is fetched
- **THEN** it says that the holder of the token can read the planning report with deleted blocks

Tests: backend/tests/test_legal_pages.py::TestPrivacyDisclosures::test_discloses_what_the_export_token_can_read
