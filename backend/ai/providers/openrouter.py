"""OpenAI-compatible chat completions client (OpenRouter, self-hosted, etc.)."""

from __future__ import annotations

import asyncio
import logging
import weakref

import openai
from django.conf import settings
from openai import AsyncOpenAI

from ai.providers.base import JsonCompletionRequest, JsonCompletionResult
from ai.service import AIProviderError, AITimeoutError

logger = logging.getLogger(__name__)

_clients_by_loop: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, AsyncOpenAI] = (
    weakref.WeakKeyDictionary()
)


def build_openrouter_create_kwargs(request: JsonCompletionRequest) -> dict:
    """Build kwargs for ``chat.completions.create`` from a normalized request.

    ``reasoning_effort`` is omitted on the wire when blank (admin default).
    Max tokens is omitted when unset so the provider applies its own default.
    """
    kwargs: dict = {
        "model": request.model,
        "messages": request.messages,
        "response_format": {"type": "json_object"},
        "temperature": 0,
        "timeout": request.timeout,
    }
    if request.max_tokens is not None:
        kwargs["max_tokens"] = request.max_tokens
    effort = (request.reasoning_effort or "").strip()
    if effort:
        # OpenRouter extends the chat-completions schema; the OpenAI SDK forwards
        # unknown top-level fields via ``extra_body`` (see OpenRouter reasoning docs).
        kwargs["extra_body"] = {"reasoning": {"effort": effort}}
    return kwargs


def _openrouter_sdk_client() -> AsyncOpenAI:
    """Return ``AsyncOpenAI`` bound to the current event loop (cached per loop)."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        logger.error("_openrouter_sdk_client called without a running event loop")
        raise AIProviderError("AI client requires a running event loop") from None

    client = _clients_by_loop.get(loop)
    if client is None:
        try:
            client = AsyncOpenAI(
                api_key=settings.LLM_API_KEY,
                base_url=settings.LLM_BASE_URL,
            )
        except Exception as exc:
            logger.warning("OpenRouter client init failed: %s", type(exc).__name__)
            raise AIProviderError("AI client initialization failed") from None
        _clients_by_loop[loop] = client
    return client


class OpenRouterCompletionClient:
    """JSON chat completions via the OpenAI SDK."""

    def __init__(self, client: AsyncOpenAI | None = None) -> None:
        self._client = client

    def _client_or_default(self) -> AsyncOpenAI:
        if self._client is not None:
            return self._client
        return _openrouter_sdk_client()

    async def complete_json(self, request: JsonCompletionRequest) -> JsonCompletionResult:
        client = self._client_or_default()
        create_kwargs = build_openrouter_create_kwargs(request)
        try:
            response = await client.chat.completions.create(**create_kwargs)
        except openai.APITimeoutError as exc:
            logger.warning("OpenRouter completion timeout: %s", exc)
            raise AITimeoutError("AI provider timed out") from exc
        except openai.APIError as exc:
            logger.warning("OpenRouter completion provider error: %s", exc)
            raise AIProviderError("AI service error") from exc
        except Exception:
            logger.exception("OpenRouter completion unexpected error")
            raise AIProviderError("AI service error") from None

        raw = response.choices[0].message.content or ""
        return JsonCompletionResult(content=raw)