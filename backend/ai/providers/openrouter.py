"""OpenAI-compatible chat completions client (OpenRouter, self-hosted, etc.).

Structured outputs (feature 0124): when a call carries an output schema and
the model's OpenRouter catalog entry (``GET /models/{author}/{slug}/endpoints``,
feature 0125) lists ``structured_outputs`` on any endpoint, the request
uses ``response_format: json_schema`` with ``strict: true`` and
``provider.require_parameters: true``. Otherwise, or after the provider rejects
the schema, it uses ``json_object`` as before. Catalog answers and rejections
are cached per process. The catalog lookup counts against the call's timeout.
Logs carry status codes and exception types only,
never provider bodies, keys or user text.
"""

from __future__ import annotations

import asyncio
import logging
from time import monotonic
from typing import Any
from urllib.parse import urlparse

import httpx
import openai
from django.conf import settings
from openai import AsyncOpenAI

from ai.providers.base import JsonCompletionRequest, JsonCompletionResult
from ai.service import AIProviderError, AITimeoutError

logger = logging.getLogger(__name__)

# model id -> (supports structured outputs, monotonic expiry)
_structured_outputs_cache: dict[str, tuple[bool, float]] = {}
STRUCTURED_OUTPUTS_ANSWER_TTL = 3600.0
STRUCTURED_OUTPUTS_FAILURE_TTL = 60.0
STRUCTURED_OUTPUTS_REJECTED_TTL = 3600.0
CATALOG_LOOKUP_TIMEOUT_CAP = 5.0

_REJECTION_MARKERS = (
    "require_parameters",
    "no endpoints found that support",
    "json_schema",
    "structured output",
    "structured_output",
    "response_format",
)


def reset_structured_output_state() -> None:
    """Clear the process-level catalog/rejection cache. Tests only."""
    _structured_outputs_cache.clear()


def catalog_model_id(model: str) -> str:
    """Strip an OpenRouter ``:variant`` suffix (``:free``, ``:nitro``)."""
    return (model or "").strip().split(":", 1)[0]


def _cache_get(model_id: str) -> bool | None:
    entry = _structured_outputs_cache.get(model_id)
    if entry is None:
        return None
    value, expires_at = entry
    if monotonic() >= expires_at:
        _structured_outputs_cache.pop(model_id, None)
        return None
    return value


def _cache_set(model_id: str, value: bool, ttl: float) -> None:
    _structured_outputs_cache[model_id] = (value, monotonic() + ttl)


def _collect_parameters(params: Any, found: set[str]) -> None:
    if isinstance(params, list):
        found.update(str(item) for item in params)
    elif isinstance(params, dict):
        found.update(str(key) for key, value in params.items() if value)


def supported_parameters_from_catalog(data: Any) -> set[str]:
    """Read ``supported_parameters`` from a model record or its endpoints."""
    found: set[str] = set()
    if not isinstance(data, dict):
        return found
    records: list[dict] = [data]
    inner = data.get("data")
    if isinstance(inner, dict):
        records.append(inner)
    elif isinstance(inner, list):
        records.extend(item for item in inner if isinstance(item, dict))
    for record in records:
        _collect_parameters(record.get("supported_parameters"), found)
        endpoints = record.get("endpoints")
        if isinstance(endpoints, list):
            for endpoint in endpoints:
                if isinstance(endpoint, dict):
                    _collect_parameters(endpoint.get("supported_parameters"), found)
    return found


def _base_url_is_openrouter() -> bool:
    return (urlparse(settings.LLM_BASE_URL or "").hostname or "").casefold() == "openrouter.ai"


async def model_supports_structured_outputs(model: str, *, timeout: float) -> bool:
    """Whether the provider catalog lists ``structured_outputs`` for ``model``.

    Calls ``GET {LLM_BASE_URL}/models/{author}/{slug}/endpoints`` (OpenRouter
    API, "List all endpoints for a model"); any endpoint listing the parameter
    counts, because ``provider.require_parameters`` then routes to those
    endpoints only. A model id without ``author/`` has no catalog entry and
    makes no request. HTTP 200 and 404 answers are cached for an hour;
    transport errors, other statuses, unreadable bodies and a lookup that
    runs past ``timeout`` (a hard wall-clock bound, not httpx's per-phase
    timeout) cache ``False`` for 60 seconds, so a catalog outage or a
    non-OpenRouter base URL falls back to ``json_object`` without re-paying
    the lookup on every call.
    """
    model_id = catalog_model_id(model)
    if not model_id:
        return False
    cached = _cache_get(model_id)
    if cached is not None:
        return cached
    if "/" not in model_id:
        _cache_set(model_id, False, STRUCTURED_OUTPUTS_ANSWER_TTL)
        return False
    url = f"{settings.LLM_BASE_URL.rstrip('/')}/models/{model_id}/endpoints"
    headers = {"Accept": "application/json"}
    api_key = (settings.LLM_API_KEY or "").strip()
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    lookup_timeout = max(0.5, min(CATALOG_LOOKUP_TIMEOUT_CAP, timeout))
    on_openrouter = _base_url_is_openrouter()
    try:
        async with asyncio.timeout(lookup_timeout):
            async with httpx.AsyncClient(timeout=lookup_timeout) as client:
                response = await client.get(url, headers=headers)
        if response.status_code == 404:
            # On openrouter.ai a 404 means a wrong route or model id, and the
            # schema silently stays off: make it visible.
            logger.log(
                logging.WARNING if on_openrouter else logging.INFO,
                "OpenRouter catalog has no model entry: model=%s",
                model_id,
            )
            _cache_set(model_id, False, STRUCTURED_OUTPUTS_ANSWER_TTL)
            return False
        response.raise_for_status()
        supported = "structured_outputs" in supported_parameters_from_catalog(response.json())
    except Exception as exc:
        status = getattr(getattr(exc, "response", None), "status_code", None)
        logger.log(
            logging.WARNING if status in {401, 403} else logging.INFO,
            "OpenRouter catalog lookup failed: status=%s exc=%s model=%s",
            status if status is not None else "-",
            type(exc).__name__,
            model_id,
        )
        _cache_set(model_id, False, STRUCTURED_OUTPUTS_FAILURE_TTL)
        return False
    logger.info("OpenRouter catalog: model=%s structured_outputs=%s", model_id, supported)
    _cache_set(model_id, supported, STRUCTURED_OUTPUTS_ANSWER_TTL)
    return supported


def remember_structured_outputs_rejected(model: str) -> None:
    """Use ``json_object`` for ``model`` for the next hour."""
    model_id = catalog_model_id(model)
    if model_id:
        _cache_set(model_id, False, STRUCTURED_OUTPUTS_REJECTED_TTL)


def is_structured_output_rejection(exc: BaseException) -> bool:
    """True when a 400/404/422 names the schema or its routing requirement.

    The message is inspected in memory only and never logged. A bare 404
    (unknown model id) does not match.
    """
    if not isinstance(exc, openai.APIStatusError):
        return False
    if exc.status_code not in {400, 404, 422}:
        return False
    parts = [str(getattr(exc, "message", "") or "")]
    body = getattr(exc, "body", None)
    if isinstance(body, dict):
        inner = body.get("error", body)
        if isinstance(inner, dict):
            parts.extend(str(inner.get(key) or "") for key in ("message", "type", "code"))
        else:
            parts.append(str(inner))
    elif isinstance(body, str):
        parts.append(body)
    blob = " ".join(parts).casefold()
    return any(marker in blob for marker in _REJECTION_MARKERS)


def build_openrouter_create_kwargs(
    request: JsonCompletionRequest, *, use_json_schema: bool = False
) -> dict:
    """Build kwargs for ``chat.completions.create`` from a normalized request.

    ``reasoning_effort`` is omitted on the wire when blank (admin default).
    Max tokens is omitted when unset so the provider applies its own default.
    ``use_json_schema`` sends the request's output schema in strict mode and
    asks OpenRouter to route only to endpoints that honor it.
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
    extra_body: dict[str, Any] = {}
    effort = (request.reasoning_effort or "").strip()
    if effort:
        # OpenRouter extends the chat-completions schema; the OpenAI SDK forwards
        # unknown top-level fields via ``extra_body`` (see OpenRouter reasoning docs).
        extra_body["reasoning"] = {"effort": effort}
    spec = request.output_schema
    if use_json_schema and spec is not None:
        kwargs["response_format"] = {
            "type": "json_schema",
            "json_schema": {"name": spec.name, "strict": True, "schema": spec.schema},
        }
        extra_body["provider"] = {"require_parameters": True}
    if extra_body:
        kwargs["extra_body"] = extra_body
    return kwargs


def _openrouter_sdk_client() -> AsyncOpenAI:
    """Return the shared OpenRouter ``AsyncOpenAI`` (cached per event loop in ``ai.service``)."""
    from ai.service import _get_client

    return _get_client()


def _log_failure(exc: BaseException, *, model: str) -> None:
    """Log failure metadata only: no response bodies, keys or prompts."""
    logger.warning(
        "OpenRouter completion error: status=%s exc=%s model=%s",
        getattr(exc, "status_code", "-"),
        type(exc).__name__,
        model,
    )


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
        model = request.model
        deadline = monotonic() + request.timeout
        use_json_schema = False
        create_timeout = request.timeout
        if request.output_schema is not None:
            use_json_schema = await model_supports_structured_outputs(
                model, timeout=min(CATALOG_LOOKUP_TIMEOUT_CAP, request.timeout * 0.25)
            )
            # The catalog lookup counts against the resolved timeout (#390).
            create_timeout = deadline - monotonic()
            if create_timeout <= 0:
                logger.warning(
                    "OpenRouter budget spent before completion: model=%s", model
                )
                raise AITimeoutError("AI provider timed out")
        create_kwargs = build_openrouter_create_kwargs(request, use_json_schema=use_json_schema)
        create_kwargs["timeout"] = create_timeout
        try:
            response = await client.chat.completions.create(**create_kwargs)
        except openai.APIStatusError as exc:
            if not (use_json_schema and is_structured_output_rejection(exc)):
                _log_failure(exc, model=model)
                raise AIProviderError("AI service error") from exc
            # One same-provider retry without the schema, then json_object for
            # this model for an hour. Same overall deadline, not a new budget.
            remember_structured_outputs_rejected(model)
            logger.warning(
                "OpenRouter rejected structured output; retrying with json_object: "
                "status=%s model=%s",
                exc.status_code,
                model,
            )
            create_kwargs = build_openrouter_create_kwargs(request, use_json_schema=False)
            create_kwargs["timeout"] = _remaining(deadline)
            response = await self._create(client, create_kwargs, model)
        except Exception as exc:
            raise _map_failure(exc, model=model) from _cause(exc)

        raw = response.choices[0].message.content or ""
        return JsonCompletionResult(content=raw)

    async def _create(self, client: AsyncOpenAI, kwargs: dict, model: str):
        try:
            return await client.chat.completions.create(**kwargs)
        except Exception as exc:
            raise _map_failure(exc, model=model) from _cause(exc)


def _remaining(deadline: float) -> float:
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise AITimeoutError("AI provider timed out")
    return remaining


def _map_failure(exc: BaseException, *, model: str) -> Exception:
    _log_failure(exc, model=model)
    if isinstance(exc, openai.APITimeoutError):
        return AITimeoutError("AI provider timed out")
    return AIProviderError("AI service error")


def _cause(exc: BaseException) -> BaseException | None:
    # Keep SDK errors as the cause (they carry no secrets); drop unexpected
    # exceptions whose text could include request data.
    return exc if isinstance(exc, openai.APIError) else None
