## MODIFIED Requirements

### Requirement: Login input rejection
The system MUST re-render the Login page with `non_field: "Invalid request body."` and without calling authentication when a JSON login body is malformed, not an object, or has a non-string `username` or `password`; failed authentication SHALL render `non_field: "Invalid credentials"`.
Enforced: backend/schedules/views.py::login_view, backend/common/http.py::parse_json_object

#### Scenario: Non-object or malformed JSON
- **WHEN** the JSON body is a list, number, string, boolean, null, undecodable bytes, or holds a value the shared parser refuses
- **THEN** the Login page renders with `Invalid request body.`, no session is created and authentication is not attempted

Tests: backend/tests/test_views.py::TestLoginInputValidation::test_non_object_json_rejected_before_authentication, backend/tests/test_views.py::TestLoginInputValidation::test_invalid_json_retains_login_error

#### Scenario: Non-string credential
- **WHEN** `username` or `password` is null, a list, an object, a number or a boolean
- **THEN** the Login page renders with `Invalid request body.` and authentication is not attempted

Tests: backend/tests/test_views.py::TestLoginInputValidation::test_non_string_credentials_rejected_before_authentication

#### Scenario: Missing, empty or wrong credentials
- **WHEN** credentials are missing, empty strings or wrong
- **THEN** authentication runs with empty-string defaults and the Login page renders with `Invalid credentials` and no session

Tests: backend/tests/test_views.py::TestLoginInputValidation::test_missing_or_empty_strings_retain_invalid_credentials, backend/tests/test_views.py::TestLoginView::test_post_invalid_credentials

### Requirement: Shared JSON object parser
The shared parser SHALL return either an object or an error response: a body over 100,000 bytes gets 413 `errors.body` before decoding, an undecodable body, an integer outside 64 bits, a lone surrogate or nesting too deep to decode gets 400 `Invalid JSON.`, and a non-object root gets 400 `Request body must be a JSON object.` under the caller's error field.
Enforced: backend/common/http.py::parse_json_object, backend/common/http.py::reject_oversized_body

#### Scenario: Malformed or non-object body
- **WHEN** the body is empty, whitespace, truncated, invalid UTF-8, a JSON array, null, boolean, number or string, or an object with a lone surrogate in a key or value, an integer outside 64 bits or nesting too deep to decode
- **THEN** the result is a 400 with `{"errors": {"body": ...}}` naming invalid JSON or a non-object

Tests: backend/tests/test_http_json.py::test_parser_rejects_malformed_or_non_object_body, backend/tests/test_http_json.py::test_parser_rejects_nesting_too_deep_to_decode

#### Scenario: Emoji and 64-bit limits
- **WHEN** an object holds a paired surrogate escape and the smallest and largest 64-bit integers
- **THEN** it is accepted, with the pair decoded to one character

Tests: backend/tests/test_http_json.py::test_parser_keeps_emoji_and_64_bit_integers

#### Scenario: Wrong value in any endpoint
- **WHEN** any part of a valid body of an `/api/` write endpoint is replaced by a wrong JSON value and the external provider accepts the request
- **THEN** the response is never a 5xx

Tests: backend/tests/test_api_json_types.py::test_wrong_json_never_gives_500, backend/tests/test_api_json_types.py::test_every_write_endpoint_is_listed

#### Scenario: Size limit
- **WHEN** a valid object is exactly 100,000 bytes, or invalid bytes exceed the limit with `error_field="detail"`
- **THEN** the first is accepted and the second gets 413 `{"errors": {"body": "Request body too large."}}`

Tests: backend/tests/test_http_json.py::test_body_limit_includes_boundary_and_precedes_decode

#### Scenario: Empty body allowed by the caller
- **WHEN** `allow_empty` is set and the body is exactly empty, or only whitespace
- **THEN** the first yields `{}` and the second still gets 400

Tests: backend/tests/test_http_json.py::test_parser_accepts_empty_body_only_when_enabled

#### Scenario: Caller response factory
- **WHEN** a caller passes a response factory that adds `Cache-Control: private, no-store`
- **THEN** the parser's error response carries that header

Tests: backend/tests/test_http_json.py::test_parser_uses_custom_response_factory_for_errors
