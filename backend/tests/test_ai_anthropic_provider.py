"""Tests for the Anthropic JSON completion client and wire kwargs."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import anthropic
import pytest
from ai.llm_config import ResolvedLlmConfig
from ai.models import LlmProviderConfig
from ai.providers import anthropic as anthropic_module
from ai.providers.anthropic import (
    AnthropicCompletionClient,
    build_anthropic_create_kwargs,
    extract_assistant_text,
    split_system_and_messages,
)
from ai.providers.base import JsonCompletionRequest
from ai.providers.factory import completion_client_for_config, completion_client_for_provider
from ai.service import AIProviderError, AITimeoutError
from anthropic.types import Message, Usage
from anthropic.types.text_block import TextBlock
from asgiref.sync import async_to_sync


def _assistant_message(text: str = "{}") -> Message:
    return Message(
        id="msg_test",
        type="message",
        role="assistant",
        content=[TextBlock(type="text", text=text)],
        model="claude-sonnet-4-20250514",
        stop_reason="end_turn",
        usage=Usage(input_tokens=1, output_tokens=2),
    )


class TestSplitSystemAndMessages:
    def test_system_extracted(self):
        system, msgs = split_system_and_messages(
            [
                {"role": "system", "content": "rules"},
                {"role": "user", "content": "hello"},
            ]
        )
        assert system == "rules"
        assert msgs == [{"role": "user", "content": "hello"}]

    def test_multiple_system_joined(self):
        system, _ = split_system_and_messages(
            [
                {"role": "system", "content": "a"},
                {"role": "system", "content": "b"},
            ]
        )
        assert system == "a\n\nb"


class TestBuildAnthropicCreateKwargs:
    def test_no_temperature_key(self):
        req = JsonCompletionRequest(
            model="claude-sonnet-4-20250514",
            messages=[{"role": "user", "content": "hi"}],
            timeout=15.0,
        )
        kwargs = build_anthropic_create_kwargs(req)
        assert "temperature" not in kwargs

    def test_omits_effort_when_blank(self):
        req = JsonCompletionRequest(
            model="claude-sonnet-4-20250514",
            messages=[{"role": "user", "content": "hi"}],
            timeout=15.0,
            reasoning_effort="",
        )
        kwargs = build_anthropic_create_kwargs(req)
        assert "effort" not in kwargs["output_config"]

    def test_includes_effort_when_set(self):
        req = JsonCompletionRequest(
            model="claude-sonnet-4-20250514",
            messages=[{"role": "user", "content": "hi"}],
            timeout=15.0,
            reasoning_effort="high",
        )
        kwargs = build_anthropic_create_kwargs(req)
        assert kwargs["output_config"]["effort"] == "high"

    def test_default_max_tokens_when_unset(self):
        req = JsonCompletionRequest(
            model="claude-sonnet-4-20250514",
            messages=[{"role": "user", "content": "hi"}],
            timeout=15.0,
        )
        kwargs = build_anthropic_create_kwargs(req)
        assert kwargs["max_tokens"] == 8192

    def test_explicit_max_tokens(self):
        req = JsonCompletionRequest(
            model="claude-sonnet-4-20250514",
            messages=[{"role": "user", "content": "hi"}],
            timeout=15.0,
            max_tokens=512,
        )
        kwargs = build_anthropic_create_kwargs(req)
        assert kwargs["max_tokens"] == 512

    def test_json_format_on_output_config(self):
        req = JsonCompletionRequest(
            model="m",
            messages=[],
            timeout=1.0,
        )
        kwargs = build_anthropic_create_kwargs(req)
        fmt = kwargs["output_config"]["format"]
        assert fmt["type"] == "json_schema"
        assert fmt["schema"] == {"type": "object"}


class TestExtractAssistantText:
    def test_concatenates_text_blocks(self):
        msg = _assistant_message('{"a":1}')
        assert extract_assistant_text(msg) == '{"a":1}'

    def test_empty_blocks(self):
        msg = Message(
            id="msg",
            type="message",
            role="assistant",
            content=[],
            model="m",
            stop_reason="end_turn",
            usage=Usage(input_tokens=0, output_tokens=0),
        )
        assert extract_assistant_text(msg) == ""


class TestCompletionClientFactory:
    def test_anthropic_factory(self):
        client = completion_client_for_provider(LlmProviderConfig.Provider.ANTHROPIC)
        assert isinstance(client, AnthropicCompletionClient)

    def test_factory_from_resolved_config(self):
        cfg = ResolvedLlmConfig(
            provider=LlmProviderConfig.Provider.ANTHROPIC,
            model="claude-sonnet-4-20250514",
            timeout=15.0,
            max_tokens=1024,
            reasoning_effort="medium",
            required_api_key_env="ANTHROPIC_API_KEY",
        )
        assert isinstance(completion_client_for_config(cfg), AnthropicCompletionClient)


class TestAnthropicApiKey:
    def test_sdk_client_uses_anthropic_api_key_env(self, monkeypatch):
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
        captured: dict[str, str] = {}

        def _fake_anthropic(**kwargs):
            captured.update(kwargs)
            return MagicMock()

        anthropic_module._clients_by_loop.clear()
        with patch.object(anthropic_module, "AsyncAnthropic", side_effect=_fake_anthropic):

            async def _noop():
                AnthropicCompletionClient()._client_or_default()

            async_to_sync(_noop)()
        assert captured.get("api_key") == "sk-ant-test"


class TestAnthropicCompleteJson:
    def test_success_returns_content(self):
        sdk = MagicMock()
        sdk.messages = MagicMock()
        sdk.messages.create = AsyncMock(return_value=_assistant_message('{"ok":true}'))
        client = AnthropicCompletionClient(client=sdk)

        async def _call():
            return await client.complete_json(
                JsonCompletionRequest(
                    model="claude-sonnet-4-20250514",
                    messages=[{"role": "user", "content": "go"}],
                    timeout=10.0,
                    max_tokens=256,
                    reasoning_effort="low",
                )
            )

        result = async_to_sync(_call)()
        assert result.content == '{"ok":true}'
        create_kwargs = sdk.messages.create.await_args.kwargs
        assert create_kwargs["max_tokens"] == 256
        assert create_kwargs["output_config"]["effort"] == "low"
        assert "temperature" not in create_kwargs

    def test_invalid_json_text_still_returned(self):
        sdk = MagicMock()
        sdk.messages = MagicMock()
        sdk.messages.create = AsyncMock(return_value=_assistant_message("not-json"))
        client = AnthropicCompletionClient(client=sdk)

        async def _call():
            return await client.complete_json(
                JsonCompletionRequest(
                    model="m",
                    messages=[{"role": "user", "content": "x"}],
                    timeout=5.0,
                )
            )

        result = async_to_sync(_call)()
        assert result.content == "not-json"

    def test_empty_content_raises_provider_error(self):
        sdk = MagicMock()
        sdk.messages = MagicMock()
        sdk.messages.create = AsyncMock(
            return_value=_assistant_message("   "),
        )
        client = AnthropicCompletionClient(client=sdk)

        async def _call():
            await client.complete_json(
                JsonCompletionRequest(
                    model="m",
                    messages=[{"role": "user", "content": "x"}],
                    timeout=5.0,
                )
            )

        with pytest.raises(AIProviderError):
            async_to_sync(_call)()

    def test_timeout_maps_to_ai_timeout(self):
        sdk = MagicMock()
        sdk.messages = MagicMock()
        sdk.messages.create = AsyncMock(
            side_effect=anthropic.APITimeoutError(request=MagicMock()),
        )
        client = AnthropicCompletionClient(client=sdk)

        async def _call():
            await client.complete_json(
                JsonCompletionRequest(
                    model="m",
                    messages=[{"role": "user", "content": "x"}],
                    timeout=0.1,
                )
            )

        with pytest.raises(AITimeoutError):
            async_to_sync(_call)()

    def test_api_status_error_maps_to_provider_error(self):
        response = MagicMock()
        response.status_code = 401
        response.headers = {}
        response.request = MagicMock()
        sdk = MagicMock()
        sdk.messages = MagicMock()
        sdk.messages.create = AsyncMock(
            side_effect=anthropic.AuthenticationError(
                message="auth",
                response=response,
                body=json.dumps({"error": {"type": "authentication_error"}}),
            ),
        )
        client = AnthropicCompletionClient(client=sdk)

        async def _call():
            await client.complete_json(
                JsonCompletionRequest(
                    model="m",
                    messages=[{"role": "user", "content": "x"}],
                    timeout=5.0,
                )
            )

        with pytest.raises(AIProviderError):
            async_to_sync(_call)()

    def test_system_message_wired_separately(self):
        sdk = MagicMock()
        sdk.messages = MagicMock()
        sdk.messages.create = AsyncMock(return_value=_assistant_message())
        client = AnthropicCompletionClient(client=sdk)

        async def _call():
            await client.complete_json(
                JsonCompletionRequest(
                    model="m",
                    messages=[
                        {"role": "system", "content": "sys prompt"},
                        {"role": "user", "content": "u"},
                    ],
                    timeout=5.0,
                )
            )

        async_to_sync(_call)()
        kwargs = sdk.messages.create.await_args.kwargs
        assert kwargs["system"] == "sys prompt"
        assert kwargs["messages"] == [{"role": "user", "content": "u"}]