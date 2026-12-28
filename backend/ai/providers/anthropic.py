"""Direct Anthropic Messages API client for JSON completions.

Structured outputs (feature 0124): a call with an output schema sends
``output_config.format`` (``type: json_schema``) merged with the effort
config. No ``temperature``, no deprecated ``output_format``, no beta header.
If Anthropic or the SDK rejects the format, the call is retried once without
it inside the same deadline, and the format stays off for that model (or for
every model, when the installed SDK cannot send it) for an hour.
"""

from __future__ import annotations

import asyncio
import logging
import os
import threading
import weakref
from time import monotonic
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

# These replies are declined, off-schema or cut off, even when the text parses.
_UNUSABLE_STOP_REASONS = frozenset(
    {
        "refusal",
        "schema_enforcement_failed",
        "max_tokens",
        "model_context_window_exceeded",
    }
)

# Model id (or ``*`` for an SDK-level TypeError) -> monotonic expiry.
_format_disabled_until: dict[str, float] = {}
_format_disabled_lock = threading.Lock()
_SDK_FORMAT_DISABLED = "*"
FORMAT_DISABLED_TTL_SECONDS = 3600.0
# Format-specific only: a bare "output_config" also matches effort errors (#390).
_UNSUPPORTED_FORMAT_MARKERS = (
    "output_config.format",
    "json_schema",
    "structured output",
    "structured_output",
    "schema is too complex",
    # Grammar-compilation rejections ("The compiled grammar is too large").
    "compiled grammar",
    "grammar is too large",
)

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


def build_anthropic_create_kwargs(
    request: JsonCompletionRequest, *, include_format: bool = True
) -> dict[str, Any]:
    """Build kwargs for ``messages.create`` from a normalized request.

    Never includes ``temperature``. ``output_config`` carries ``effort`` when
    effort is non-blank and ``format`` when the request has an output schema
    and ``include_format`` is true; it is omitted when both are absent. The
    existing post-parse validators still check every reply.
    """
    system, api_messages = split_system_and_messages(request.messages)
    max_tokens = (
        request.max_tokens if request.max_tokens is not None else _CODE_DEFAULT_MAX_OUTPUT_TOKENS
    )
    effort = (request.reasoning_effort or "").strip()

    kwargs: dict[str, Any] = {
        "model": request.model,
        "messages": api_messages,
        "max_tokens": max_tokens,
        "timeout": request.timeout,
    }
    output_config: dict[str, Any] = {}
    if effort:
        output_config["effort"] = effort
    if include_format and request.output_schema is not None:
        output_config["format"] = {
            "type": "json_schema",
            "schema": request.output_schema.schema,
        }
    if output_config:
        kwargs["output_config"] = OutputConfigParam(**output_config)  # type: ignore[typeddict-item]
    if system is not None:
        kwargs["system"] = system
    return kwargs


def reset_structured_output_state() -> None:
    """Clear the process-level format-disabled cache. Tests only."""
    with _format_disabled_lock:
        _format_disabled_until.clear()


def format_disabled_for(model: str) -> bool:
    now = monotonic()
    with _format_disabled_lock:
        for key in (model, _SDK_FORMAT_DISABLED):
            until = _format_disabled_until.get(key)
            if until is None:
                continue
            if until > now:
                return True
            _format_disabled_until.pop(key, None)
        return False


def _disable_format(exc: BaseException, model: str) -> None:
    key = _SDK_FORMAT_DISABLED if isinstance(exc, TypeError) else model
    with _format_disabled_lock:
        _format_disabled_until[key] = monotonic() + FORMAT_DISABLED_TTL_SECONDS


def is_unsupported_structured_output(exc: BaseException) -> bool:
    """True when Anthropic or the SDK rejected ``output_config.format``.

    The error text is inspected in memory only and never logged. Other 400s,
    such as a low credit balance, keep their normal mapping.
    """
    if isinstance(exc, TypeError):
        text = str(exc).casefold()
        return "output_config" in text or "json_schema" in text
    if not isinstance(exc, anthropic.BadRequestError):
        return False
    parts = [str(getattr(exc, "message", "") or "")]
    body = getattr(exc, "body", None)
    if isinstance(body, dict):
        inner = body.get("error", body)
        if isinstance(inner, dict):
            parts.append(str(inner.get("message") or ""))
    blob = " ".join(parts).casefold()
    if "credit balance" in blob:
        return False
    if "output_config.effort" in blob and "output_config.format" not in blob:
        return False
    return any(marker in blob for marker in _UNSUPPORTED_FORMAT_MARKERS)


def _names_format(exc: BaseException) -> bool:
    text = str(exc).casefold()
    return "format" in text or "json_schema" in text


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
        model = request.model
        deadline = monotonic() + request.timeout
        include_format = request.output_schema is not None and not format_disabled_for(model)
        create_kwargs = build_anthropic_create_kwargs(request, include_format=include_format)
        try:
            response = await client.messages.create(**create_kwargs)
        except Exception as exc:
            if not (include_format and is_unsupported_structured_output(exc)):
                raise _map_failure(exc, model=model) from _cause(exc)
            retry_kwargs = build_anthropic_create_kwargs(request, include_format=False)
            if (
                isinstance(exc, TypeError)
                and "output_config" in retry_kwargs
                and not _names_format(exc)
            ):
                # The SDK refused ``output_config`` itself; the retry would still
                # send it (for effort), so it cannot help. Not a format verdict.
                raise _map_failure(exc, model=model) from _cause(exc)
            _disable_format(exc, model)
            logger.warning(
                "Anthropic rejected structured output; retrying without format: "
                "exc=%s model=%s",
                type(exc).__name__,
                model,
            )
            create_kwargs = retry_kwargs
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise AITimeoutError("AI provider timed out") from None
            create_kwargs["timeout"] = remaining
            try:
                response = await client.messages.create(**create_kwargs)
            except Exception as retry_exc:
                raise _map_failure(retry_exc, model=model) from _cause(retry_exc)

        if response.stop_reason in _UNUSABLE_STOP_REASONS:
            logger.warning(
                "Anthropic completion unusable: stop_reason=%s model=%s",
                response.stop_reason,
                model,
            )
            raise AIProviderError("AI service error")
        text = extract_assistant_text(response)
        if not text.strip():
            logger.warning("Anthropic completion empty text: model=%s", model)
            raise AIProviderError("AI service error")
        return JsonCompletionResult(content=text)


def _map_failure(exc: BaseException, *, model: str) -> Exception:
    _log_anthropic_failure(exc, model=model)
    if isinstance(exc, anthropic.APITimeoutError):
        return AITimeoutError("AI provider timed out")
    return AIProviderError("AI service error")


def _cause(exc: BaseException) -> BaseException | None:
    # SDK errors are safe causes; unexpected exceptions could carry request data.
    return exc if isinstance(exc, anthropic.APIError) else None
