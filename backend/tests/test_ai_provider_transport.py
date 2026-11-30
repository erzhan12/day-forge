"""HTTP wire assertions for run_chat and run_draft through resolved LLM config.

OpenRouter uses respx against ``LLM_BASE_URL``. Anthropic uses ``httpx2.MockTransport``
because the Anthropic SDK speaks httpx2, not httpx.
"""

from __future__ import annotations

import datetime
import json
from types import SimpleNamespace

import httpx
import httpx2
import pytest
import respx
from ai import service
from ai.llm_config import get_llm_provider_config
from ai.models import LlmProviderConfig
from ai.providers import anthropic as anthropic_module
from ai.service import AIProviderError, AITimeoutError
from ai.service import run_chat as _async_run_chat
from ai.service import run_draft as _async_run_draft
from anthropic import AsyncAnthropic
from asgiref.sync import async_to_sync
from schedules.models import Schedule
from schedules.window import DEFAULT_WINDOW
from templates_mgr.models import Template

pytestmark = pytest.mark.django_db


def run_draft(*args, **kwargs):
    return async_to_sync(_async_run_draft)(*args, **kwargs)


def run_chat(*args, **kwargs):
    return async_to_sync(_async_run_chat)(*args, **kwargs)


def _chat_completion_body(content: str) -> dict:
    return {
        "id": "chatcmpl-test",
        "object": "chat.completion",
        "created": 1,
        "model": "test-model",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
    }


def _anthropic_message_body(text: str) -> dict:
    return {
        "id": "msg_test",
        "type": "message",
        "role": "assistant",
        "content": [{"type": "text", "text": text}],
        "model": "claude-sonnet-4-20250514",
        "stop_reason": "end_turn",
        "usage": {"input_tokens": 1, "output_tokens": 2},
    }


def _draft_result_json() -> str:
    return json.dumps(
        {
            "actions": [
                {
                    "type": "add",
                    "title": "Block",
                    "start_time": "09:00",
                    "end_time": "10:00",
                    "category": "work",
                }
            ],
            "explanation": "wire ok",
        }
    )


def _chat_result_json() -> str:
    return json.dumps(
        {
            "actions": [],
            "explanation": "ok",
            "ask": None,
            "intent_decision": "new",
        }
    )


@pytest.fixture(autouse=True)
def _clear_llm_client_caches():
    service._clients_by_loop.clear()
    service._completion_clients_by_loop.clear()
    anthropic_module._clients_by_loop.clear()


@pytest.fixture
def openrouter_base(monkeypatch, settings):
    base = "https://openrouter-wire.test/v1"
    monkeypatch.setattr(settings, "LLM_API_KEY", "sk-test")
    monkeypatch.setattr(settings, "LLM_BASE_URL", base)
    return base


@pytest.fixture
def draft_fixtures(user):
    schedule = Schedule.objects.create(user=user, date=datetime.date(2026, 5, 4))
    template = Template.objects.create(user=user, name="WD", type="weekday", blocks=[])
    return schedule, template


@pytest.fixture
def chat_schedule():
    return SimpleNamespace(
        date=datetime.date(2026, 4, 18),
        _categories=[],
        _schedule_window=DEFAULT_WINDOW,
        _default_block_gap_minutes=10,
    )


@pytest.fixture
def anthropic_wire(monkeypatch):
    """Capture Anthropic Messages API JSON bodies via httpx2 mock transport."""
    bodies: list[dict] = []
    response_json = {"text": _draft_result_json(), "status": 200}

    def handler(request: httpx2.Request) -> httpx2.Response:
        bodies.append(json.loads(request.content))
        if response_json["status"] != 200:
            return httpx2.Response(
                response_json["status"],
                json={
                    "type": "error",
                    "error": {"type": "authentication_error", "message": "bad key"},
                },
            )
        return httpx2.Response(
            200,
            json=_anthropic_message_body(response_json["text"]),
        )

    original = AsyncAnthropic

    def _construct(**kwargs):
        transport = httpx2.MockTransport(handler)
        kwargs["http_client"] = httpx2.AsyncClient(transport=transport)
        return original(**kwargs)

    monkeypatch.setattr(anthropic_module, "AsyncAnthropic", _construct)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")

    class Controls:
        def set_response(self, *, text: str | None = None, status: int = 200):
            if text is not None:
                response_json["text"] = text
            response_json["status"] = status

    return bodies, Controls()


class TestOpenRouterDraftTransport:
    @respx.mock
    def test_admin_model_timeout_max_tokens_on_wire(
        self, openrouter_base, draft_fixtures, monkeypatch
    ):
        row = get_llm_provider_config()
        row.draft_model = "admin-draft-wire"
        row.draft_request_timeout = 44.0
        row.draft_max_tokens = 1200
        row.save()
        route = respx.post(f"{openrouter_base}/chat/completions").respond(
            200, json=_chat_completion_body(_draft_result_json())
        )
        schedule, template = draft_fixtures
        run_draft(schedule, template, [], [], datetime.datetime(2026, 5, 4, 8, 0))
        body = json.loads(route.calls[0].request.content.decode())
        assert body["model"] == "admin-draft-wire"
        assert body["max_tokens"] == 1200
        assert body["temperature"] == 0
        assert body["response_format"] == {"type": "json_object"}
        assert "reasoning" not in body

    @respx.mock
    def test_reasoning_effort_on_wire(self, openrouter_base, draft_fixtures):
        row = get_llm_provider_config()
        row.reasoning_effort = LlmProviderConfig.ReasoningEffort.MEDIUM
        row.save()
        route = respx.post(f"{openrouter_base}/chat/completions").respond(
            200, json=_chat_completion_body(_draft_result_json())
        )
        schedule, template = draft_fixtures
        run_draft(schedule, template, [], [], datetime.datetime(2026, 5, 4, 8, 0))
        body = json.loads(route.calls[0].request.content.decode())
        assert body["reasoning"] == {"effort": "medium"}

    @respx.mock
    def test_timeout_maps_to_ai_timeout(self, openrouter_base, draft_fixtures):
        respx.post(f"{openrouter_base}/chat/completions").mock(
            side_effect=httpx.TimeoutException("timed out")
        )
        schedule, template = draft_fixtures
        with pytest.raises(AITimeoutError):
            run_draft(schedule, template, [], [], datetime.datetime(2026, 5, 4, 8, 0))

    @respx.mock
    def test_api_error_maps_to_provider_error(self, openrouter_base, draft_fixtures):
        respx.post(f"{openrouter_base}/chat/completions").respond(
            401, json={"error": {"message": "bad key"}}
        )
        schedule, template = draft_fixtures
        with pytest.raises(AIProviderError):
            run_draft(schedule, template, [], [], datetime.datetime(2026, 5, 4, 8, 0))


class TestOpenRouterChatTransport:
    @respx.mock
    def test_admin_chat_model_on_wire(self, openrouter_base, chat_schedule, monkeypatch):
        monkeypatch.setenv("LLM_MODEL", "env-chat-ignored")
        row = get_llm_provider_config()
        row.chat_model = "admin-chat-wire"
        row.save()
        route = respx.post(f"{openrouter_base}/chat/completions").respond(
            200, json=_chat_completion_body(_chat_result_json())
        )
        run_chat(
            [{"role": "user", "content": "add Gym"}],
            chat_schedule,
            [],
            [],
            datetime.datetime(2026, 4, 18, 9, 0),
        )
        body = json.loads(route.calls[0].request.content.decode())
        assert body["model"] == "admin-chat-wire"
        assert "reasoning" not in body

    @respx.mock
    def test_admin_chat_timeout_and_max_tokens_on_wire(self, openrouter_base, chat_schedule):
        row = get_llm_provider_config()
        row.chat_request_timeout = 17.0
        row.chat_max_tokens = 333
        row.save()
        route = respx.post(f"{openrouter_base}/chat/completions").respond(
            200, json=_chat_completion_body(_chat_result_json())
        )
        run_chat(
            [{"role": "user", "content": "add Gym"}],
            chat_schedule,
            [],
            [],
            datetime.datetime(2026, 4, 18, 9, 0),
        )
        body = json.loads(route.calls[0].request.content.decode())
        assert body["max_tokens"] == 333

    @respx.mock
    def test_timeout_maps_to_ai_timeout(self, openrouter_base, chat_schedule):
        respx.post(f"{openrouter_base}/chat/completions").mock(
            side_effect=httpx.ReadTimeout("slow")
        )
        with pytest.raises(AITimeoutError):
            run_chat(
                [{"role": "user", "content": "hi"}],
                chat_schedule,
                [],
                [],
                datetime.datetime(2026, 4, 18, 9, 0),
            )


class TestAnthropicDraftTransport:
    def test_model_max_tokens_and_no_temperature_on_wire(
        self, anthropic_wire, draft_fixtures
    ):
        bodies, _controls = anthropic_wire
        row = get_llm_provider_config()
        row.llm_provider = LlmProviderConfig.Provider.ANTHROPIC
        row.draft_model = "claude-wire-draft"
        row.draft_max_tokens = 640
        row.save()
        schedule, template = draft_fixtures
        run_draft(schedule, template, [], [], datetime.datetime(2026, 5, 4, 8, 0))
        body = bodies[0]
        assert body["model"] == "claude-wire-draft"
        assert body["max_tokens"] == 640
        assert "temperature" not in body
        assert "output_config" not in body

    def test_output_config_effort_on_wire(self, anthropic_wire, draft_fixtures):
        bodies, _controls = anthropic_wire
        row = get_llm_provider_config()
        row.llm_provider = LlmProviderConfig.Provider.ANTHROPIC
        row.reasoning_effort = LlmProviderConfig.ReasoningEffort.LOW
        row.save()
        schedule, template = draft_fixtures
        run_draft(schedule, template, [], [], datetime.datetime(2026, 5, 4, 8, 0))
        body = bodies[0]
        assert body["output_config"] == {"effort": "low"}
        assert "temperature" not in body

    def test_timeout_maps_to_ai_timeout(self, monkeypatch, draft_fixtures):
        def _timeout_handler(_request: httpx2.Request) -> httpx2.Response:
            raise httpx2.ReadTimeout("timed out")

        original = AsyncAnthropic

        def _construct(**kwargs):
            transport = httpx2.MockTransport(_timeout_handler)
            kwargs["http_client"] = httpx2.AsyncClient(transport=transport)
            return original(**kwargs)

        monkeypatch.setattr(anthropic_module, "AsyncAnthropic", _construct)
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
        row = get_llm_provider_config()
        row.llm_provider = LlmProviderConfig.Provider.ANTHROPIC
        row.save()
        schedule, template = draft_fixtures
        with pytest.raises(AITimeoutError):
            run_draft(schedule, template, [], [], datetime.datetime(2026, 5, 4, 8, 0))

    def test_api_error_maps_to_provider_error(self, anthropic_wire, draft_fixtures):
        bodies, controls = anthropic_wire
        controls.set_response(status=401)
        row = get_llm_provider_config()
        row.llm_provider = LlmProviderConfig.Provider.ANTHROPIC
        row.save()
        schedule, template = draft_fixtures
        with pytest.raises(AIProviderError):
            run_draft(schedule, template, [], [], datetime.datetime(2026, 5, 4, 8, 0))
        assert bodies


class TestAnthropicChatTransport:
    def test_resolved_chat_model_without_temperature(
        self, anthropic_wire, chat_schedule
    ):
        bodies, controls = anthropic_wire
        controls.set_response(text=_chat_result_json())
        row = get_llm_provider_config()
        row.llm_provider = LlmProviderConfig.Provider.ANTHROPIC
        row.chat_model = "claude-wire-chat"
        row.chat_max_tokens = 400
        row.save()
        run_chat(
            [{"role": "user", "content": "add Gym"}],
            chat_schedule,
            [],
            [],
            datetime.datetime(2026, 4, 18, 9, 0),
        )
        body = bodies[0]
        assert body["model"] == "claude-wire-chat"
        assert body["max_tokens"] == 400
        assert "temperature" not in body

    def test_reasoning_omitted_when_blank(self, anthropic_wire, chat_schedule):
        bodies, controls = anthropic_wire
        controls.set_response(text=_chat_result_json())
        row = get_llm_provider_config()
        row.llm_provider = LlmProviderConfig.Provider.ANTHROPIC
        row.reasoning_effort = ""
        row.save()
        run_chat(
            [{"role": "user", "content": "hi"}],
            chat_schedule,
            [],
            [],
            datetime.datetime(2026, 4, 18, 9, 0),
        )
        assert "output_config" not in bodies[0]

    def test_reasoning_effort_on_wire(self, anthropic_wire, chat_schedule):
        bodies, controls = anthropic_wire
        controls.set_response(text=_chat_result_json())
        row = get_llm_provider_config()
        row.llm_provider = LlmProviderConfig.Provider.ANTHROPIC
        row.reasoning_effort = LlmProviderConfig.ReasoningEffort.HIGH
        row.save()
        run_chat(
            [{"role": "user", "content": "hi"}],
            chat_schedule,
            [],
            [],
            datetime.datetime(2026, 4, 18, 9, 0),
        )
        assert bodies[0]["output_config"] == {"effort": "high"}

    def test_timeout_maps_to_ai_timeout(self, monkeypatch, chat_schedule):
        def _timeout_handler(_request: httpx2.Request) -> httpx2.Response:
            raise httpx2.ReadTimeout("timed out")

        original = AsyncAnthropic

        def _construct(**kwargs):
            transport = httpx2.MockTransport(_timeout_handler)
            kwargs["http_client"] = httpx2.AsyncClient(transport=transport)
            return original(**kwargs)

        monkeypatch.setattr(anthropic_module, "AsyncAnthropic", _construct)
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
        row = get_llm_provider_config()
        row.llm_provider = LlmProviderConfig.Provider.ANTHROPIC
        row.save()
        with pytest.raises(AITimeoutError):
            run_chat(
                [{"role": "user", "content": "hi"}],
                chat_schedule,
                [],
                [],
                datetime.datetime(2026, 4, 18, 9, 0),
            )