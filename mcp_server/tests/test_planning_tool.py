"""get_planning_report: arguments, forwarding and error mapping (feature 0140)."""

from __future__ import annotations

import pytest
import respx

from mcp_server import config
from mcp_server.tests.conftest import call_tool, list_tools, tool_text

AUTH = {"Authorization": "Bearer dfx_planning_value"}


def test_tools_list_includes_get_planning_report(client):
    tools = {t["name"]: t for t in list_tools(client)}
    props = tools["get_planning_report"]["inputSchema"]["properties"]
    assert set(props) == {"date", "days", "format"}
    assert {name: prop["default"] for name, prop in props.items()} == {
        "date": "today",
        "days": 1,
        "format": "markdown",
    }
    assert (props["days"]["minimum"], props["days"]["maximum"]) == (1, 90)


@pytest.mark.parametrize(
    ("arguments", "date", "params"),
    [
        ({}, "today", {"days": "1"}),
        (
            {"date": "2027-01-15", "days": 30, "format": "json"},
            "2027-01-15",
            {"days": "30", "format": "json"},
        ),
    ],
)
@respx.mock
def test_forwards_arguments_and_authorization(client, arguments, date, params):
    route = respx.get(f"{config.api_base()}/api/export/planning/{date}/").respond(200, text="ok")
    result = call_tool(client, "get_planning_report", arguments, headers=AUTH)
    assert result.get("isError") is not True
    assert tool_text(result) == "ok"
    request = route.calls.last.request
    assert dict(request.url.params) == params
    assert request.headers["authorization"] == AUTH["Authorization"]


@pytest.mark.parametrize(
    ("arguments", "headers"),
    [
        ({"date": "2027-1-15"}, AUTH),
        ({"days": 0}, AUTH),
        ({"days": 91}, AUTH),
        ({"format": "yaml"}, AUTH),
        ({}, None),
    ],
)
@respx.mock
def test_a_bad_call_never_reaches_day_forge(client, arguments, headers):
    route = respx.get(url__regex=r".*/api/export/planning/.*").respond(200, text="secret")
    result = call_tool(client, "get_planning_report", arguments, headers=headers)
    assert result.get("isError") is True
    assert route.called is False


@respx.mock
def test_upstream_bodies_never_pass(client):
    respx.get(f"{config.api_base()}/api/export/planning/today/").respond(401, text="INTERNAL")
    result = call_tool(client, "get_planning_report", {}, headers=AUTH)
    assert result.get("isError") is True
    assert "invalid or missing day-forge export token" in tool_text(result)
    assert "INTERNAL" not in tool_text(result)
