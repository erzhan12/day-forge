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
from ai.llm_schemas import CHAT_JSON_SCHEMA, DRAFT_JSON_SCHEMA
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
        assert "output_format" not in body
        assert body["output_config"] == {
            "format": {"type": "json_schema", "schema": DRAFT_JSON_SCHEMA}
        }

    def test_output_config_effort_on_wire(self, anthropic_wire, draft_fixtures):
        bodies, _controls = anthropic_wire
        row = get_llm_provider_config()
        row.llm_provider = LlmProviderConfig.Provider.ANTHROPIC
        row.reasoning_effort = LlmProviderConfig.ReasoningEffort.LOW
        row.save()
        schedule, template = draft_fixtures
        run_draft(schedule, template, [], [], datetime.datetime(2026, 5, 4, 8, 0))
        body = bodies[0]
        assert body["output_config"] == {
            "effort": "low",
            "format": {"type": "json_schema", "schema": DRAFT_JSON_SCHEMA},
        }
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
        assert bodies[0]["output_config"] == {
            "format": {"type": "json_schema", "schema": CHAT_JSON_SCHEMA}
        }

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
        assert bodies[0]["output_config"] == {
            "effort": "high",
            "format": {"type": "json_schema", "schema": CHAT_JSON_SCHEMA},
        }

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

# --- Feature 0124: structured outputs ---------------------------------------

_BODY_MARKER = "provider-body-marker-0124"


@pytest.fixture
def anthropic_queue(monkeypatch):
    """Anthropic transport that answers from a queue of (status, body) pairs."""
    bodies: list[dict] = []
    queue: list[tuple[int, dict]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        bodies.append(json.loads(request.content))
        status, payload = queue.pop(0) if queue else (
            200,
            _anthropic_message_body(_draft_result_json()),
        )
        return httpx2.Response(status, json=payload)

    original = AsyncAnthropic

    def _construct(**kwargs):
        kwargs["http_client"] = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
        return original(**kwargs)

    monkeypatch.setattr(anthropic_module, "AsyncAnthropic", _construct)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    row = get_llm_provider_config()
    row.llm_provider = LlmProviderConfig.Provider.ANTHROPIC
    row.save()
    return bodies, queue


def _anthropic_error(message: str) -> tuple[int, dict]:
    return 400, {"type": "error", "error": {"type": "invalid_request_error", "message": message}}


def _draft(draft_fixtures):
    schedule, template = draft_fixtures
    return run_draft(schedule, template, [], [], datetime.datetime(2026, 5, 4, 8, 0))


class TestAnthropicStructuredOutputFallback:
    def test_unsupported_format_retries_once_without_format(
        self, anthropic_queue, draft_fixtures, caplog
    ):
        bodies, queue = anthropic_queue
        queue.append(
            _anthropic_error(f"output_config.format: schema is too complex {_BODY_MARKER}")
        )
        result = _draft(draft_fixtures)
        assert result.explanation == "wire ok"
        assert len(bodies) == 2
        assert bodies[0]["output_config"]["format"]["type"] == "json_schema"
        assert "output_config" not in bodies[1]
        assert _BODY_MARKER not in caplog.text

    def test_grammar_too_large_retries_once_without_format(
        self, anthropic_queue, draft_fixtures
    ):
        bodies, queue = anthropic_queue
        queue.append(_anthropic_error("The compiled grammar is too large"))
        _draft(draft_fixtures)
        assert len(bodies) == 2
        assert "output_config" not in bodies[1]

    def test_format_stays_disabled_for_the_model(self, anthropic_queue, draft_fixtures):
        bodies, queue = anthropic_queue
        queue.append(_anthropic_error("json_schema is not supported for this model"))
        _draft(draft_fixtures)
        _draft(draft_fixtures)
        assert len(bodies) == 3
        assert "output_config" not in bodies[2]

    def test_retry_keeps_effort(self, anthropic_queue, draft_fixtures):
        bodies, queue = anthropic_queue
        row = get_llm_provider_config()
        row.reasoning_effort = LlmProviderConfig.ReasoningEffort.LOW
        row.save()
        queue.append(_anthropic_error("structured outputs are not supported"))
        _draft(draft_fixtures)
        assert bodies[1]["output_config"] == {"effort": "low"}

    def test_effort_error_is_not_retried(self, anthropic_queue, draft_fixtures):
        bodies, queue = anthropic_queue
        row = get_llm_provider_config()
        row.reasoning_effort = LlmProviderConfig.ReasoningEffort.LOW
        row.save()
        queue.append(
            _anthropic_error("output_config.effort: Input should be 'low', 'medium' or 'high'")
        )
        with pytest.raises(AIProviderError):
            _draft(draft_fixtures)
        assert len(bodies) == 1
        assert not anthropic_module.format_disabled_for(bodies[0]["model"])

    def test_error_naming_effort_and_format_retries_keeping_effort(
        self, anthropic_queue, draft_fixtures
    ):
        bodies, queue = anthropic_queue
        row = get_llm_provider_config()
        row.reasoning_effort = LlmProviderConfig.ReasoningEffort.LOW
        row.save()
        queue.append(
            _anthropic_error(
                "output_config.effort and output_config.format cannot be used together"
            )
        )
        _draft(draft_fixtures)
        assert len(bodies) == 2
        assert "format" in bodies[0]["output_config"]
        assert bodies[1]["output_config"] == {"effort": "low"}
        assert anthropic_module.format_disabled_for(bodies[0]["model"])

    def test_other_bad_request_is_not_retried(self, anthropic_queue, draft_fixtures):
        bodies, queue = anthropic_queue
        queue.append(_anthropic_error("messages: roles must alternate"))
        with pytest.raises(AIProviderError):
            _draft(draft_fixtures)
        assert len(bodies) == 1

    def test_credit_error_is_not_retried(self, anthropic_queue, draft_fixtures):
        bodies, queue = anthropic_queue
        queue.append(
            _anthropic_error(
                "Your credit balance is too low to access the Anthropic API. "
                "Please go to Plans & Billing to upgrade or purchase credits."
            )
        )
        with pytest.raises(AIProviderError):
            _draft(draft_fixtures)
        assert len(bodies) == 1

    def test_failed_retry_maps_to_provider_error(self, anthropic_queue, draft_fixtures):
        bodies, queue = anthropic_queue
        queue.append(_anthropic_error("json_schema is not supported"))
        queue.append(
            (401, {"type": "error", "error": {"type": "authentication_error", "message": "x"}})
        )
        with pytest.raises(AIProviderError):
            _draft(draft_fixtures)
        assert len(bodies) == 2


def _catalog_body(*params: str) -> dict:
    """Documented shape of ``GET /models/{author}/{slug}/endpoints``."""
    return {
        "data": {
            "id": "author/model",
            "name": "Model",
            "endpoints": [
                {"provider_name": "A", "supported_parameters": ["tools"]},
                {"provider_name": "B", "supported_parameters": list(params)},
            ],
        }
    }


class TestOpenRouterStructuredOutputs:
    @respx.mock
    def test_supported_model_sends_strict_schema(
        self, openrouter_base, draft_fixtures, openrouter_catalog
    ):
        catalog = respx.get(f"{openrouter_base}/models/author/model/endpoints").respond(
            200, json=_catalog_body("response_format", "structured_outputs")
        )
        row = get_llm_provider_config()
        row.draft_model = "author/model:free"
        row.reasoning_effort = LlmProviderConfig.ReasoningEffort.LOW
        row.save()
        route = respx.post(f"{openrouter_base}/chat/completions").respond(
            200, json=_chat_completion_body(_draft_result_json())
        )
        _draft(draft_fixtures)
        assert catalog.call_count == 1
        body = json.loads(route.calls[0].request.content.decode())
        assert body["response_format"] == {
            "type": "json_schema",
            "json_schema": {"name": "day_forge_draft", "strict": True, "schema": DRAFT_JSON_SCHEMA},
        }
        assert body["provider"] == {"require_parameters": True}
        assert body["reasoning"] == {"effort": "low"}
        assert body["temperature"] == 0

    @respx.mock
    def test_chat_uses_chat_schema(self, openrouter_base, chat_schedule, openrouter_catalog):
        row = get_llm_provider_config()
        row.chat_model = "author/model"
        row.save()
        respx.get(f"{openrouter_base}/models/author/model/endpoints").respond(
            200, json={"data": {"endpoints": [{"supported_parameters": ["structured_outputs"]}]}}
        )
        route = respx.post(f"{openrouter_base}/chat/completions").respond(
            200, json=_chat_completion_body(_chat_result_json())
        )
        run_chat(
            [{"role": "user", "content": "hi"}],
            chat_schedule,
            [],
            [],
            datetime.datetime(2026, 4, 18, 9, 0),
        )
        body = json.loads(route.calls[0].request.content.decode())
        assert body["response_format"]["json_schema"]["name"] == "day_forge_chat"
        assert body["response_format"]["json_schema"]["schema"] == CHAT_JSON_SCHEMA

    @pytest.mark.parametrize(
        "catalog_status,catalog_json",
        [
            (200, _catalog_body("response_format", "tools")),
            (404, {"error": {"message": "not found"}}),
            (500, {"error": {"message": "down"}}),
        ],
        ids=["unsupported", "missing", "error"],
    )
    @respx.mock
    def test_without_structured_outputs_uses_json_object(
        self, openrouter_base, draft_fixtures, openrouter_catalog, catalog_status, catalog_json
    ):
        row = get_llm_provider_config()
        row.draft_model = "author/model"
        row.save()
        catalog = respx.get(f"{openrouter_base}/models/author/model/endpoints").respond(
            catalog_status, json=catalog_json
        )
        route = respx.post(f"{openrouter_base}/chat/completions").respond(
            200, json=_chat_completion_body(_draft_result_json())
        )
        _draft(draft_fixtures)
        _draft(draft_fixtures)
        assert catalog.call_count == 1  # answer (or failure) is cached
        for call in route.calls:
            body = json.loads(call.request.content.decode())
            assert body["response_format"] == {"type": "json_object"}
            assert "provider" not in body

    @respx.mock
    def test_catalog_transport_error_uses_json_object(
        self, openrouter_base, draft_fixtures, openrouter_catalog
    ):
        row = get_llm_provider_config()
        row.draft_model = "author/model"
        row.save()
        respx.get(f"{openrouter_base}/models/author/model/endpoints").mock(
            side_effect=httpx.ConnectError("down")
        )
        route = respx.post(f"{openrouter_base}/chat/completions").respond(
            200, json=_chat_completion_body(_draft_result_json())
        )
        _draft(draft_fixtures)
        body = json.loads(route.calls[0].request.content.decode())
        assert body["response_format"] == {"type": "json_object"}

    @respx.mock
    def test_require_parameters_rejection_retries_once_with_json_object(
        self, openrouter_base, draft_fixtures, openrouter_catalog, caplog
    ):
        row = get_llm_provider_config()
        row.draft_model = "author/model"
        row.save()
        respx.get(f"{openrouter_base}/models/author/model/endpoints").respond(
            200, json=_catalog_body("structured_outputs")
        )
        route = respx.post(f"{openrouter_base}/chat/completions").mock(
            side_effect=[
                httpx.Response(
                    404,
                    json={
                        "error": {
                            "message": "No endpoints found that support the requested "
                            f"parameters (require_parameters) {_BODY_MARKER}"
                        }
                    },
                ),
                httpx.Response(200, json=_chat_completion_body(_draft_result_json())),
                httpx.Response(200, json=_chat_completion_body(_draft_result_json())),
            ]
        )
        result = _draft(draft_fixtures)
        assert result.explanation == "wire ok"
        first, second = (json.loads(c.request.content.decode()) for c in route.calls[:2])
        assert first["response_format"]["type"] == "json_schema"
        assert second["response_format"] == {"type": "json_object"}
        assert "provider" not in second
        assert _BODY_MARKER not in caplog.text
        # The model is now marked unsupported: the next call skips the schema.
        _draft(draft_fixtures)
        third = json.loads(route.calls[2].request.content.decode())
        assert third["response_format"] == {"type": "json_object"}

    @respx.mock
    def test_unrelated_error_is_not_retried(
        self, openrouter_base, draft_fixtures, openrouter_catalog, caplog
    ):
        row = get_llm_provider_config()
        row.draft_model = "author/model"
        row.save()
        respx.get(f"{openrouter_base}/models/author/model/endpoints").respond(
            200, json=_catalog_body("structured_outputs")
        )
        route = respx.post(f"{openrouter_base}/chat/completions").respond(
            401, json={"error": {"message": f"bad key {_BODY_MARKER}"}}
        )
        with pytest.raises(AIProviderError):
            _draft(draft_fixtures)
        assert route.call_count == 1
        assert _BODY_MARKER not in caplog.text


class TestOpenRouterCatalogLookup:
    """Catalog route, hard lookup bound and log levels (feature 0125, #390)."""

    @staticmethod
    def _lookup(openrouter_catalog, model="author/model", timeout=5.0):
        return async_to_sync(openrouter_catalog.model_supports_structured_outputs)(
            model, timeout=timeout
        )

    @respx.mock
    def test_404_on_openrouter_logs_warning(self, settings, openrouter_catalog, caplog):
        base = "https://openrouter.ai/api/v1"
        settings.LLM_BASE_URL = base
        route = respx.get(f"{base}/models/author/model/endpoints").respond(
            404, json={"error": {"message": f"not found {_BODY_MARKER}"}}
        )
        caplog.set_level("INFO", logger="ai.providers.openrouter")
        assert self._lookup(openrouter_catalog) is False
        assert route.call_count == 1
        [record] = [r for r in caplog.records if "no model entry" in r.getMessage()]
        assert record.levelname == "WARNING"
        assert _BODY_MARKER not in caplog.text

    @respx.mock
    def test_404_on_other_host_logs_info(self, openrouter_base, openrouter_catalog, caplog):
        respx.get(f"{openrouter_base}/models/author/model/endpoints").respond(404, json={})
        caplog.set_level("INFO", logger="ai.providers.openrouter")
        assert self._lookup(openrouter_catalog) is False
        [record] = [r for r in caplog.records if "no model entry" in r.getMessage()]
        assert record.levelname == "INFO"

    @respx.mock
    def test_success_logs_result_line(self, openrouter_base, openrouter_catalog, caplog):
        respx.get(f"{openrouter_base}/models/author/model/endpoints").respond(
            200, json=_catalog_body("structured_outputs")
        )
        caplog.set_level("INFO", logger="ai.providers.openrouter")
        assert self._lookup(openrouter_catalog) is True
        assert "OpenRouter catalog: model=author/model structured_outputs=True" in caplog.text

    @respx.mock
    def test_auth_failure_logs_warning(self, openrouter_base, openrouter_catalog, caplog):
        respx.get(f"{openrouter_base}/models/author/model/endpoints").respond(
            401, json={"error": {"message": _BODY_MARKER}}
        )
        caplog.set_level("INFO", logger="ai.providers.openrouter")
        assert self._lookup(openrouter_catalog) is False
        [record] = [r for r in caplog.records if "lookup failed" in r.getMessage()]
        assert record.levelname == "WARNING"
        assert "status=401" in record.getMessage()
        assert _BODY_MARKER not in caplog.text

    @respx.mock
    def test_model_id_without_author_makes_no_request(self, openrouter_base, openrouter_catalog):
        route = respx.get(url__startswith=openrouter_base).respond(200, json={})
        assert self._lookup(openrouter_catalog, model="gpt-4o-default") is False
        assert self._lookup(openrouter_catalog, model="gpt-4o-default") is False
        assert route.call_count == 0

    @respx.mock
    def test_stalled_lookup_is_bounded(self, openrouter_base, openrouter_catalog):
        import asyncio
        import time

        async def _stall(request):
            await asyncio.sleep(5)
            return httpx.Response(200, json=_catalog_body("structured_outputs"))

        respx.get(f"{openrouter_base}/models/author/model/endpoints").mock(side_effect=_stall)
        started = time.monotonic()
        assert self._lookup(openrouter_catalog, timeout=0.5) is False
        assert time.monotonic() - started < 2.0


class TestOpenRouterTimeoutBudget:
    """The catalog lookup counts against the resolved timeout (#390)."""

    @staticmethod
    def _client_and_calls():
        calls: list[dict] = []

        async def _create(**kwargs):
            calls.append(kwargs)
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="{}"))]
            )

        sdk = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=_create)))
        from ai.providers.openrouter import OpenRouterCompletionClient

        return OpenRouterCompletionClient(client=sdk), calls

    @staticmethod
    def _request(*, schema=True, timeout=20.0):
        from ai.llm_schemas import output_schema_for_purpose
        from ai.providers.base import JsonCompletionRequest

        return JsonCompletionRequest(
            model="author/model",
            messages=[{"role": "user", "content": "x"}],
            timeout=timeout,
            output_schema=output_schema_for_purpose("draft") if schema else None,
        )

    def test_lookup_time_is_subtracted(self, monkeypatch):
        from ai.providers import openrouter

        clock = iter([100.0, 103.0])
        monkeypatch.setattr(openrouter, "monotonic", lambda: next(clock))
        client, calls = self._client_and_calls()
        async_to_sync(client.complete_json)(self._request(timeout=20.0))
        assert calls[0]["timeout"] == pytest.approx(17.0)

    def test_no_schema_keeps_exact_timeout(self):
        client, calls = self._client_and_calls()
        async_to_sync(client.complete_json)(self._request(schema=False, timeout=20.0))
        assert calls[0]["timeout"] == 20.0

    def test_spent_budget_raises_timeout_without_completion(self, monkeypatch, caplog):
        from ai.providers import openrouter

        clock = iter([100.0, 120.5])
        monkeypatch.setattr(openrouter, "monotonic", lambda: next(clock))
        client, calls = self._client_and_calls()
        with pytest.raises(AITimeoutError):
            async_to_sync(client.complete_json)(self._request(timeout=20.0))
        assert calls == []
        assert "budget spent before completion" in caplog.text
