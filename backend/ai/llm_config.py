"""Resolve effective LLM settings from admin, environment, and code defaults.

Precedence per field: non-blank admin value, then the matching environment
variable when set, then the documented code default. API keys are never stored
in the database; ``required_api_key_env`` names which env var the provider needs.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Literal

from django.conf import settings

from ai.models import LlmProviderConfig, ReasoningEffort

Purpose = Literal["chat", "draft"]

_CODE_DEFAULT_PROVIDER = LlmProviderConfig.Provider.OPENROUTER
_CODE_DEFAULT_CHAT_MODEL = "gpt-4o-mini"
_CODE_DEFAULT_DRAFT_MODEL = "gpt-4o"
_CODE_DEFAULT_CHAT_TIMEOUT = 15.0
_CODE_DEFAULT_DRAFT_TIMEOUT = 60.0


@dataclass(frozen=True, slots=True)
class ResolvedLlmConfig:
    """Effective LLM call parameters for one purpose (chat or draft)."""

    provider: str
    model: str
    timeout: float
    max_tokens: int | None
    reasoning_effort: str
    required_api_key_env: str


def get_llm_provider_config() -> LlmProviderConfig:
    """Return the singleton configuration row, creating it when missing."""
    row, _created = LlmProviderConfig.objects.get_or_create(pk=LlmProviderConfig.SINGLETON_PK)
    return row


def _non_blank(value: str | None) -> bool:
    return bool(value and str(value).strip())


def _resolve_string(*, admin_value: str, env_key: str, code_default: str) -> str:
    if _non_blank(admin_value):
        return admin_value.strip()
    env = os.environ.get(env_key, "")
    if _non_blank(env):
        return str(env).strip()
    return code_default


def _resolve_timeout(*, admin_value: float | None, env_key: str, code_default: float) -> float:
    if admin_value is not None:
        return float(admin_value)
    env = os.environ.get(env_key, "")
    if _non_blank(env):
        return float(env)
    return code_default


def _resolve_optional_positive_int(
    *,
    admin_value: int | None,
    env_key: str,
    code_default: int | None,
) -> int | None:
    if admin_value is not None:
        return int(admin_value)
    env = os.environ.get(env_key, "")
    if _non_blank(env):
        parsed = int(env)
        if parsed <= 0:
            raise ValueError(f"{env_key} must be a positive integer when set")
        return parsed
    return code_default


def _resolve_reasoning_effort(admin_value: str) -> str:
    if _non_blank(admin_value):
        return admin_value.strip()
    return ""


def _required_api_key_env(provider: str) -> str:
    if provider == LlmProviderConfig.Provider.ANTHROPIC:
        return "ANTHROPIC_API_KEY"
    return "LLM_API_KEY"


def resolve_llm_config(purpose: Purpose) -> ResolvedLlmConfig:
    """Merge admin, env, and code defaults for chat or draft."""
    row = get_llm_provider_config()
    provider = row.llm_provider or _CODE_DEFAULT_PROVIDER

    if purpose == "chat":
        model = _resolve_string(
            admin_value=row.chat_model,
            env_key="LLM_MODEL",
            code_default=_non_blank(settings.LLM_MODEL) and settings.LLM_MODEL.strip()
            or _CODE_DEFAULT_CHAT_MODEL,
        )
        timeout = _resolve_timeout(
            admin_value=row.chat_request_timeout,
            env_key="LLM_REQUEST_TIMEOUT",
            code_default=float(settings.LLM_REQUEST_TIMEOUT),
        )
        max_tokens = _resolve_optional_positive_int(
            admin_value=row.chat_max_tokens,
            env_key="LLM_CHAT_MAX_TOKENS",
            code_default=None,
        )
    elif purpose == "draft":
        model = _resolve_string(
            admin_value=row.draft_model,
            env_key="LLM_DRAFT_MODEL",
            code_default=_non_blank(settings.LLM_DRAFT_MODEL) and settings.LLM_DRAFT_MODEL.strip()
            or _CODE_DEFAULT_DRAFT_MODEL,
        )
        timeout = _resolve_timeout(
            admin_value=row.draft_request_timeout,
            env_key="LLM_DRAFT_REQUEST_TIMEOUT",
            code_default=float(settings.LLM_DRAFT_REQUEST_TIMEOUT),
        )
        max_tokens = _resolve_optional_positive_int(
            admin_value=row.draft_max_tokens,
            env_key="LLM_DRAFT_MAX_TOKENS",
            code_default=None,
        )
    else:
        raise ValueError(f"unknown LLM purpose: {purpose!r}")

    reasoning_effort = _resolve_reasoning_effort(row.reasoning_effort)
    if reasoning_effort not in {"", *ReasoningEffort.values}:
        raise ValueError(f"invalid reasoning_effort: {reasoning_effort!r}")

    return ResolvedLlmConfig(
        provider=provider,
        model=model,
        timeout=timeout,
        max_tokens=max_tokens,
        reasoning_effort=reasoning_effort,
        required_api_key_env=_required_api_key_env(provider),
    )