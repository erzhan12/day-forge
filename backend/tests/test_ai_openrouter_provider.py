"""Tests for the OpenRouter JSON completion client and wire kwargs."""

from __future__ import annotations

import json

import httpx
import pytest
import respx
from ai.llm_config import ResolvedLlmConfig
from ai.models import LlmProviderConfig
from ai.providers.anthropic import AnthropicCompletionClient
from ai.providers.base import JsonCompletionRequest
from ai.providers.factory import completion_client_for_config, completion_client_for_provider
from ai.providers.openrouter import OpenRouterCompletionClient, build_openrouter_create_kwargs
from ai.service import AIProviderError, AITimeoutError
from asgiref.sync import async_to_sync
from django.conf import settings
from openai import AsyncOpenAI


def _minimal_chat_completion_body(content: str = "{}") -> dict:
    return {
        "id": "chatcmpl-test",
        "object": "chat.completion",
        "created": 1,
        "model": "gpt-4o-mini",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
    }


class TestBuildOpenrouterCreateKwargs:
    def test_omits_reasoning_when_effort_blank(self):
        req = JsonCompletionRequest(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": "hi"}],
            timeout=15.0,
            reasoning_effort="",
        )
        kwargs = build_openrouter_create_kwargs(req)
        assert "extra_body" not in kwargs

    def test_includes_reasoning_when_effort_set(self):
        req = JsonCompletionRequest(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": "hi"}],
            timeout=15.0,
            reasoning_effort="high",
        )
        kwargs = build_openrouter_create_kwargs(req)
        assert kwargs["extra_body"] == {"reasoning": {"effort": "high"}}

    def test_omits_max_tokens_when_unset(self):
        req = JsonCompletionRequest(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": "hi"}],
            timeout=15.0,
        )
        kwargs = build_openrouter_create_kwargs(req)
        assert "max_tokens" not in kwargs

    def test_includes_max_tokens_when_set(self):
        req = JsonCompletionRequest(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": "hi"}],
            timeout=15.0,
            max_tokens=512,
        )
        kwargs = build_openrouter_create_kwargs(req)
        assert kwargs["max_tokens"] == 512

    def test_json_object_response_format_and_temperature_zero(self):
        req = JsonCompletionRequest(
            model="m",
            messages=[],
            timeout=1.0,
        )
        kwargs = build_openrouter_create_kwargs(req)
        assert kwargs["response_format"] == {"type": "json_object"}
        assert kwargs["temperature"] == 0


class TestCompletionClientFactory:
    def test_openrouter_factory(self):
        client = completion_client_for_provider(LlmProviderConfig.Provider.OPENROUTER)
        assert isinstance(client, OpenRouterCompletionClient)

    def test_anthropic_factory(self):
        client = completion_client_for_provider(LlmProviderConfig.Provider.ANTHROPIC)
        assert isinstance(client, AnthropicCompletionClient)

    def test_factory_from_resolved_config(self):
        cfg = ResolvedLlmConfig(
            provider=LlmProviderConfig.Provider.OPENROUTER,
            model="gpt-4o-mini",
            timeout=15.0,
            max_tokens=None,
            reasoning_effort="medium",
            required_api_key_env="LLM_API_KEY",
        )
        assert isinstance(completion_client_for_config(cfg), OpenRouterCompletionClient)


class TestOpenrouterTransport:
    @respx.mock
    def test_wire_omits_reasoning_when_blank(self, monkeypatch):
        monkeypatch.setattr(settings, "LLM_API_KEY", "sk-test")
        base = "https://openrouter.test/v1"
        monkeypatch.setattr(settings, "LLM_BASE_URL", base)
        route = respx.post(f"{base}/chat/completions").respond(
            200,
            json=_minimal_chat_completion_body('{"explanation":"","actions":[]}'),
        )
        client = OpenRouterCompletionClient(
            AsyncOpenAI(api_key="sk-test", base_url=base),
        )

        async def _call():
            return await client.complete_json(
                JsonCompletionRequest(
                    model="anthropic/claude-3.5-sonnet",
                    messages=[{"role": "user", "content": "{}"}],
                    timeout=12.0,
                )
            )

        async_to_sync(_call)()
        body = json.loads(route.calls[0].request.content.decode())
        assert body["model"] == "anthropic/claude-3.5-sonnet"
        assert body["temperature"] == 0
        assert body["response_format"] == {"type": "json_object"}
        assert "reasoning" not in body
        assert "max_tokens" not in body

    @respx.mock
    def test_wire_includes_reasoning_and_max_tokens(self, monkeypatch):
        monkeypatch.setattr(settings, "LLM_API_KEY", "sk-test")
        base = "https://openrouter.test/v1"
        monkeypatch.setattr(settings, "LLM_BASE_URL", base)
        route = respx.post(f"{base}/chat/completions").respond(
            200,
            json=_minimal_chat_completion_body(),
        )
        client = OpenRouterCompletionClient(
            AsyncOpenAI(api_key="sk-test", base_url=base),
        )

        async def _call():
            return await client.complete_json(
                JsonCompletionRequest(
                    model="openai/gpt-4o",
                    messages=[
                        {"role": "system", "content": "sys"},
                        {"role": "user", "content": "user"},
                    ],
                    timeout=60.0,
                    max_tokens=4096,
                    reasoning_effort="low",
                )
            )

        result = async_to_sync(_call)()
        assert result.content == "{}"
        body = json.loads(route.calls[0].request.content.decode())
        assert body["reasoning"] == {"effort": "low"}
        assert body["max_tokens"] == 4096

    @respx.mock
    def test_timeout_maps_to_ai_timeout(self):
        base = "https://openrouter.test/v1"
        respx.post(f"{base}/chat/completions").mock(
            side_effect=httpx.TimeoutException("timed out"),
        )
        client = OpenRouterCompletionClient(
            AsyncOpenAI(api_key="sk-test", base_url=base, timeout=1.0),
        )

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

    @respx.mock
    def test_api_error_maps_to_provider_error(self):
        base = "https://openrouter.test/v1"
        respx.post(f"{base}/chat/completions").respond(401, json={"error": {"message": "bad key"}})
        client = OpenRouterCompletionClient(
            AsyncOpenAI(api_key="sk-test", base_url=base),
        )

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