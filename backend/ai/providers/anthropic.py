"""Direct Anthropic Messages API client for JSON completions."""

from __future__ import annotations

import asyncio
import logging
import os
import weakref
from typing import Any

import anthropic
from anthropic import AsyncAnthropic
from anthropic.types import Message
from anthropic.types.output_config_param import OutputConfigParam

from ai.providers.base import JsonCompletionRequest, JsonCompletionResult
from ai.service import AIProviderError, AITimeoutError

logger = logging.getLogger(__name__)

# Anthropic requires max_tokens; when the resolver leaves it unset, use this cap.
_CODE_DEFAULT_MAX_OUTPUT_TOKENS = 8192

_JSON_OBJECT_SCHEMA: dict[str, Any] = {"type": "object"}

_clients_by_loop: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, AsyncAnthropic] = (
    weakref.WeakKeyDictionary()
)


def split_system_and_messages(
    messages: list[dict[str, str]],
) -> tuple[str | None, list[dict[str, str]]]:
    """Map OpenAI-style messages to Anthropic ``system`` + ``messages``."""
    system_parts: list[str] = []
    api_messages: list[dict[str, str]] = []
    for entry in messages:
        role = entry.get("role", "user")
        content = entry.get("content", "")
        if role == "system":
            if content:
                system_parts.append(content)
            continue
        if role not in {"user", "assistant"}:
            role = "user"
        api_messages.append({"role": role, "content": content})
    system = "\n\n".join(system_parts) if system_parts else None
    return system, api_messages


def build_anthropic_create_kwargs(request: JsonCompletionRequest) -> dict[str, Any]:
    """Build kwargs for ``messages.create`` from a normalized request.

    Never includes ``temperature``. Sends ``output_config.effort`` only when
    effort is non-blank. Requests JSON output via ``output_config.format``.
    """
    system, api_messages = split_system_and_messages(request.messages)
    max_tokens = (
        request.max_tokens if request.max_tokens is not None else _CODE_DEFAULT_MAX_OUTPUT_TOKENS
    )
    output_config: OutputConfigParam = {
        "format": {"type": "json_schema", "schema": _JSON_OBJECT_SCHEMA},
    }
    effort = (request.reasoning_effort or "").strip()
    if effort:
        output_config["effort"] = effort  # type: ignore[assignment]

    kwargs: dict[str, Any] = {
        "model": request.model,
        "messages": api_messages,
        "max_tokens": max_tokens,
        "output_config": output_config,
        "timeout": request.timeout,
    }
    if system is not None:
        kwargs["system"] = system
    return kwargs


def extract_assistant_text(message: Message) -> str:
    """Concatenate text blocks from a Messages API response."""
    parts: list[str] = []
    for block in message.content:
        if block.type == "text":
            parts.append(block.text)
    return "".join(parts)


def _log_anthropic_failure(exc: BaseException, *, model: str) -> None:
    """Log failure metadata only (no response bodies or secrets)."""
    if isinstance(exc, anthropic.APIStatusError):
        logger.warning(
            "Anthropic completion error: status=%s code=%s type=%s exc=%s model=%s",
            exc.status_code,
            exc.error_code,
            exc.type,
            type(exc).__name__,
            model,
        )
        return
    if isinstance(exc, anthropic.APITimeoutError):
        logger.warning(
            "Anthropic completion timeout: exc=%s model=%s",
            type(exc).__name__,
            model,
        )
        return
    logger.warning(
        "Anthropic completion error: exc=%s model=%s",
        type(exc).__name__,
        model,
    )


def _anthropic_sdk_client() -> AsyncAnthropic:
    """Return ``AsyncAnthropic`` bound to the current event loop (cached per loop)."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        logger.error("_anthropic_sdk_client called without a running event loop")
        raise AIProviderError("AI client requires a running event loop") from None

    client = _clients_by_loop.get(loop)
    if client is None:
        api_key = (os.environ.get("ANTHROPIC_API_KEY") or "").strip()
        try:
            client = AsyncAnthropic(api_key=api_key)
        except Exception as exc:
            logger.warning("Anthropic client init failed: %s", type(exc).__name__)
            raise AIProviderError("AI client initialization failed") from None
        _clients_by_loop[loop] = client
    return client


class AnthropicCompletionClient:
    """JSON completions via the Anthropic Messages API."""

    def __init__(self, client: AsyncAnthropic | None = None) -> None:
        self._client = client

    def _client_or_default(self) -> AsyncAnthropic:
        if self._client is not None:
            return self._client
        return _anthropic_sdk_client()

    async def complete_json(self, request: JsonCompletionRequest) -> JsonCompletionResult:
        client = self._client_or_default()
        create_kwargs = build_anthropic_create_kwargs(request)
        model = request.model
        try:
            response = await client.messages.create(**create_kwargs)
        except anthropic.APITimeoutError as exc:
            _log_anthropic_failure(exc, model=model)
            raise AITimeoutError("AI provider timed out") from exc
        except anthropic.APIError as exc:
            _log_anthropic_failure(exc, model=model)
            raise AIProviderError("AI service error") from exc
        except Exception as exc:
            _log_anthropic_failure(exc, model=model)
            raise AIProviderError("AI service error") from None

        text = extract_assistant_text(response)
        if not text.strip():
            logger.warning("Anthropic completion empty text: model=%s", model)
            raise AIProviderError("AI service error")
        return JsonCompletionResult(content=text)