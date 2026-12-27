## MODIFIED Requirements

### Requirement: MCP tool catalogue
The MCP server SHALL advertise the tools `ping`, `get_daily_report`, `get_planning_report` and `get_whoop_day`. The last three take `date` (default `today`), the two reports also `format` (enum `markdown`, `json`; default `markdown`), and `get_planning_report` also `days` (1 to 90, default 1). None exposes its request context as an argument.
Enforced: mcp_server/app.py::ping, mcp_server/app.py::get_daily_report, mcp_server/app.py::get_planning_report, mcp_server/app.py::get_whoop_day

#### Scenario: tools/list
- **WHEN** a client calls `tools/list`
- **THEN** `ping`, `get_daily_report`, `get_planning_report` and `get_whoop_day` are listed, `get_daily_report` with `date` and `format` properties, `format` enum `["markdown", "json"]`, and no tool has a `ctx` property

Tests: mcp_server/tests/test_protocol.py::test_tools_list_includes_get_daily_report_with_format_enum, mcp_server/tests/test_whoop_tool.py::test_tools_list_includes_get_whoop_day, mcp_server/tests/test_planning_tool.py::test_tools_list_includes_get_planning_report

#### Scenario: ping
- **WHEN** a client calls the `ping` tool
- **THEN** the result text is `pong` and it is not an error

Tests: mcp_server/tests/test_protocol.py::test_ping_returns_pong

## ADDED Requirements

### Requirement: get_planning_report forwarding and error mapping
`get_planning_report` SHALL validate `date` like `get_daily_report`, forward the caller's `Authorization` header unchanged to `/api/export/planning/<date>/` with `days` and, for JSON, `format=json`, return the body, and map failures to the fixed messages of `get_daily_report`.
Enforced: mcp_server/app.py::get_planning_report, mcp_server/app.py::_forward

#### Scenario: A period as JSON
- **WHEN** the tool is called with a date, `days: 30` and `format: "json"`
- **THEN** the upstream request has `days=30` and `format=json` and the caller's credential

Tests: mcp_server/tests/test_planning_tool.py::test_forwards_arguments_and_authorization

#### Scenario: Bad call
- **WHEN** the date is malformed, `days` is outside 1 to 90, the format is unknown, or there is no `Authorization` header
- **THEN** the tool fails without calling Day Forge

Tests: mcp_server/tests/test_planning_tool.py::test_a_bad_call_never_reaches_day_forge

#### Scenario: Upstream failure
- **WHEN** Day Forge answers with an error
- **THEN** the tool error is a fixed message without the upstream body

Tests: mcp_server/tests/test_planning_tool.py::test_upstream_bodies_never_pass
