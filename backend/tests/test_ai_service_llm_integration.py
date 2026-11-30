"""Integration tests for run_chat/run_draft LLM config resolution and provider wiring."""

from __future__ import annotations

import datetime
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from ai.llm_config import get_llm_provider_config
from ai.models import LlmProviderConfig
from ai.providers import factory as provider_factory
from ai.providers.anthropic import AnthropicCompletionClient
from ai.providers.base import JsonCompletionRequest, JsonCompletionResult
from ai.service import AIUnavailableError
from ai.service import run_chat as _async_run_chat
from ai.service import run_draft as _async_run_draft
from asgiref.sync import async_to_sync
from schedules.models import Schedule
from templates_mgr.models import Template

pytestmark = pytest.mark.django_db


def run_draft(*args, **kwargs):
    return async_to_sync(_async_run_draft)(*args, **kwargs)


def run_chat(*args, **kwargs):
    return async_to_sync(_async_run_chat)(*args, **kwargs)


class _CaptureJsonClient:
    def __init__(self, *, content: str = "{}", calls: list | None = None):
        self._content = content
        self.calls = calls if calls is not None else []

    async def complete_json(self, request: JsonCompletionRequest) -> JsonCompletionResult:
        self.calls.append(request)
        return JsonCompletionResult(content=self._content)


class _FakeCompletions:
    def __init__(self):
        self.calls: list[dict] = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        payload = json.dumps(
            {
                "actions": [],
                "explanation": "ok",
                "ask": None,
                "intent_decision": "new",
            }
        )
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=payload))]
        )


@pytest.fixture
def openrouter_sdk_fake(monkeypatch):
    """Patch OpenRouter SDK so default-path tests see chat.completions.create kwargs."""
    for key in (
        "LLM_MODEL",
        "LLM_DRAFT_MODEL",
        "LLM_REQUEST_TIMEOUT",
        "LLM_DRAFT_REQUEST_TIMEOUT",
        "LLM_CHAT_MAX_TOKENS",
        "LLM_DRAFT_MAX_TOKENS",
    ):
        monkeypatch.delenv(key, raising=False)
    completions = _FakeCompletions()
    client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    monkeypatch.setattr("ai.service._get_client", lambda: client)
    monkeypatch.setattr("django.conf.settings.LLM_API_KEY", "sk-test")
    return completions


class TestRunDraftResolvedConfig:
    def test_defaults_match_settings_when_admin_blank(self, user, openrouter_sdk_fake, settings):
        settings.LLM_DRAFT_MODEL = "gpt-4o-default"
        settings.LLM_DRAFT_REQUEST_TIMEOUT = 55.0
        schedule = Schedule.objects.create(user=user, date=datetime.date(2026, 5, 4))
        template = Template.objects.create(user=user, name="WD", type="weekday", blocks=[])

        run_draft(schedule, template, [], [], datetime.datetime(2026, 5, 4, 8, 0))

        assert openrouter_sdk_fake.calls[0]["model"] == "gpt-4o-default"
        assert openrouter_sdk_fake.calls[0]["timeout"] == 55.0
        assert "max_tokens" not in openrouter_sdk_fake.calls[0]

    def test_admin_model_and_max_tokens(self, user, monkeypatch, settings):
        settings.LLM_API_KEY = "sk-test"
        row = get_llm_provider_config()
        row.draft_model = "admin-draft-model"
        row.draft_max_tokens = 900
        row.save()

        captured: list[JsonCompletionRequest] = []

        def _client(_provider):
            return _CaptureJsonClient(
                content=json.dumps({"actions": [], "explanation": "x"}),
                calls=captured,
            )

        monkeypatch.setattr("ai.providers.factory.completion_client_for_provider", _client)
        schedule = Schedule.objects.create(user=user, date=datetime.date(2026, 5, 4))
        template = Template.objects.create(user=user, name="WD", type="weekday", blocks=[])

        run_draft(schedule, template, [], [], datetime.datetime(2026, 5, 4, 8, 0))

        assert captured[0].model == "admin-draft-model"
        assert captured[0].max_tokens == 900

    def test_reasoning_effort_on_openrouter_wire(self, user, openrouter_sdk_fake, settings):
        settings.LLM_API_KEY = "sk-test"
        row = get_llm_provider_config()
        row.reasoning_effort = LlmProviderConfig.ReasoningEffort.HIGH
        row.save()
        schedule = Schedule.objects.create(user=user, date=datetime.date(2026, 5, 4))
        template = Template.objects.create(user=user, name="WD", type="weekday", blocks=[])

        run_draft(schedule, template, [], [], datetime.datetime(2026, 5, 4, 8, 0))

        kwargs = openrouter_sdk_fake.calls[0]
        assert kwargs["extra_body"] == {"reasoning": {"effort": "high"}}

    def test_anthropic_provider_selected(self, user, monkeypatch, settings):
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
        row = get_llm_provider_config()
        row.llm_provider = LlmProviderConfig.Provider.ANTHROPIC
        row.draft_model = "claude-sonnet-4-20250514"
        row.save()

        mock_client = MagicMock(spec=AnthropicCompletionClient)
        mock_client.complete_json = AsyncMock(
            return_value=JsonCompletionResult(
                content=json.dumps({"actions": [], "explanation": "anthropic"}),
            )
        )
        provided: list[str] = []

        def _factory(provider):
            provided.append(provider)
            return mock_client

        monkeypatch.setattr("ai.providers.factory.completion_client_for_provider", _factory)
        schedule = Schedule.objects.create(user=user, date=datetime.date(2026, 5, 4))
        template = Template.objects.create(user=user, name="WD", type="weekday", blocks=[])

        run_draft(schedule, template, [], [], datetime.datetime(2026, 5, 4, 8, 0))

        assert provided == [LlmProviderConfig.Provider.ANTHROPIC]
        mock_client.complete_json.assert_awaited_once()
        req = mock_client.complete_json.await_args.args[0]
        assert req.model == "claude-sonnet-4-20250514"

    def test_unavailable_without_anthropic_key(self, user, monkeypatch, settings):
        row = get_llm_provider_config()
        row.llm_provider = LlmProviderConfig.Provider.ANTHROPIC
        row.save()
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        settings.LLM_API_KEY = "sk-openrouter-only"
        schedule = Schedule.objects.create(user=user, date=datetime.date(2026, 5, 4))
        template = Template.objects.create(user=user, name="WD", type="weekday", blocks=[])

        with pytest.raises(AIUnavailableError):
            run_draft(schedule, template, [], [], datetime.datetime(2026, 5, 4, 8, 0))


class TestRunChatResolvedConfig:
    def test_env_model_when_admin_blank(self, openrouter_sdk_fake, monkeypatch):
        monkeypatch.setenv("LLM_MODEL", "env-chat-model")
        from schedules.window import DEFAULT_WINDOW

        schedule = SimpleNamespace(
            date=datetime.date(2026, 4, 18),
            _categories=[],
            _schedule_window=DEFAULT_WINDOW,
            _default_block_gap_minutes=10,
        )
        messages = [{"role": "user", "content": "add Gym"}]
        run_chat(messages, schedule, [], [], datetime.datetime(2026, 4, 18, 9, 0))
        assert openrouter_sdk_fake.calls[0]["model"] == "env-chat-model"

    def test_admin_chat_timeout_and_max_tokens(self, user, monkeypatch, settings):
        settings.LLM_API_KEY = "sk-test"
        row = get_llm_provider_config()
        row.chat_request_timeout = 19.0
        row.chat_max_tokens = 256
        row.save()
        captured: list[JsonCompletionRequest] = []

        monkeypatch.setattr(
            "ai.providers.factory.completion_client_for_provider",
            lambda _p: _CaptureJsonClient(
                content=json.dumps(
                    {
                        "actions": [],
                        "explanation": "ok",
                        "ask": None,
                        "intent_decision": "new",
                    }
                ),
                calls=captured,
            ),
        )
        from schedules.window import DEFAULT_WINDOW

        schedule = SimpleNamespace(
            date=datetime.date(2026, 4, 18),
            _categories=[],
            _schedule_window=DEFAULT_WINDOW,
            _default_block_gap_minutes=10,
        )
        messages = [{"role": "user", "content": "add Gym"}]

        run_chat(messages, schedule, [], [], datetime.datetime(2026, 4, 18, 9, 0))

        assert captured[0].timeout == 19.0
        assert captured[0].max_tokens == 256


class TestConfigResolutionErrors:
    def test_invalid_env_timeout_raises_unavailable_on_draft(
        self, user, monkeypatch, settings
    ):
        settings.LLM_API_KEY = "sk-test"
        monkeypatch.setenv("LLM_DRAFT_REQUEST_TIMEOUT", "not-a-number")
        schedule = Schedule.objects.create(user=user, date=datetime.date(2026, 5, 4))
        template = Template.objects.create(user=user, name="WD", type="weekday", blocks=[])

        with pytest.raises(AIUnavailableError, match="invalid"):
            run_draft(schedule, template, [], [], datetime.datetime(2026, 5, 4, 8, 0))

    def test_unknown_provider_raises_unavailable_on_draft(
        self, user, monkeypatch, settings
    ):
        settings.LLM_API_KEY = "sk-test"
        row = get_llm_provider_config()
        LlmProviderConfig.objects.filter(pk=row.pk).update(llm_provider="bogus")
        schedule = Schedule.objects.create(user=user, date=datetime.date(2026, 5, 4))
        template = Template.objects.create(user=user, name="WD", type="weekday", blocks=[])

        with pytest.raises(AIUnavailableError, match="invalid"):
            run_draft(schedule, template, [], [], datetime.datetime(2026, 5, 4, 8, 0))

    def test_invalid_reasoning_effort_raises_unavailable_on_chat(
        self, user, openrouter_sdk_fake, monkeypatch
    ):
        row = get_llm_provider_config()
        row.reasoning_effort = "ultra"
        row.save()
        from schedules.window import DEFAULT_WINDOW

        schedule = SimpleNamespace(
            date=datetime.date(2026, 4, 18),
            _categories=[],
            _schedule_window=DEFAULT_WINDOW,
            _default_block_gap_minutes=10,
        )
        with pytest.raises(AIUnavailableError, match="invalid"):
            run_chat(
                [{"role": "user", "content": "add Gym"}],
                schedule,
                [],
                [],
                datetime.datetime(2026, 4, 18, 9, 0),
            )


class TestJsonClientCachePerLoop:
    def test_same_loop_reuses_completion_wrapper(self, monkeypatch):
        from ai import service

        monkeypatch.setattr(
            provider_factory, "completion_client_for_provider", lambda _p: object()
        )
        service._completion_clients_by_loop.clear()

        async def probe():
            a = service._get_json_completion_client(LlmProviderConfig.Provider.OPENROUTER)
            b = service._get_json_completion_client(LlmProviderConfig.Provider.OPENROUTER)
            return a, b

        a, b = async_to_sync(probe)()
        assert a is b