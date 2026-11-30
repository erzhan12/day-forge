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


def _default_admin_row() -> LlmProviderConfig:
    """In-memory defaults when the singleton row has not been created yet."""
    return LlmProviderConfig(pk=LlmProviderConfig.SINGLETON_PK)


def _non_blank(value: str | None) -> bool:
    return bool(value and str(value).strip())


def _resolve_string(*, admin_value: str, env_key: str, code_default: str) -> str:
    if _non_blank(admin_value):
        return admin_value.strip()
    env = os.environ.get(env_key, "")
    if _non_blank(env):
        return str(env).strip()
    return code_default


def _require_positive_timeout(value: float, *, source: str) -> float:
    parsed = float(value)
    if parsed <= 0:
        raise ValueError(f"{source} must be a positive number")
    return parsed


def _resolve_timeout(*, admin_value: float | None, env_key: str, code_default: float) -> float:
    if admin_value is not None:
        return _require_positive_timeout(admin_value, source="admin request timeout")
    env = os.environ.get(env_key, "")
    if _non_blank(env):
        try:
            parsed = float(env)
        except ValueError as exc:
            raise ValueError(f"{env_key} must be a number when set") from exc
        return _require_positive_timeout(parsed, source=env_key)
    return _require_positive_timeout(code_default, source="code default timeout")


def _resolve_optional_positive_int(
    *,
    admin_value: int | None,
    env_key: str,
    code_default: int | None,
) -> int | None:
    if admin_value is not None:
        parsed = int(admin_value)
        if parsed <= 0:
            raise ValueError("admin max_tokens must be a positive integer when set")
        return parsed
    env = os.environ.get(env_key, "")
    if _non_blank(env):
        try:
            parsed = int(env)
        except ValueError as exc:
            raise ValueError(f"{env_key} must be an integer when set") from exc
        if parsed <= 0:
            raise ValueError(f"{env_key} must be a positive integer when set")
        return parsed
    return code_default


def _settings_model_default(settings_attr: str, code_default: str) -> str:
    value = (getattr(settings, settings_attr, "") or "").strip()
    return value or code_default


def _resolve_reasoning_effort(admin_value: str) -> str:
    if _non_blank(admin_value):
        return admin_value.strip()
    return ""


def _required_api_key_env(provider: str) -> str:
    if provider == LlmProviderConfig.Provider.ANTHROPIC:
        return "ANTHROPIC_API_KEY"
    return "LLM_API_KEY"


def provider_api_key_configured(config: ResolvedLlmConfig) -> bool:
    """Return whether the resolved provider's required API key is set."""
    if config.required_api_key_env == "ANTHROPIC_API_KEY":
        return _non_blank(os.environ.get("ANTHROPIC_API_KEY", ""))
    return _non_blank(getattr(settings, "LLM_API_KEY", ""))


def any_llm_provider_key_configured() -> bool:
    """Return whether AI is enabled for startup cache checks (``ai.E001``).

    OpenRouter uses ``LLM_API_KEY``. Anthropic counts only when the admin
    singleton row selects Anthropic — a stray ``ANTHROPIC_API_KEY`` alone
    does not enable AI or trip ``E001``.
    """
    if _non_blank(getattr(settings, "LLM_API_KEY", "")):
        return True
    try:
        row = LlmProviderConfig.objects.filter(pk=LlmProviderConfig.SINGLETON_PK).only(
            "llm_provider",
        ).first()
    except Exception:
        return False
    provider = (row.llm_provider if row else None) or _CODE_DEFAULT_PROVIDER
    if provider == LlmProviderConfig.Provider.ANTHROPIC:
        return _non_blank(os.environ.get("ANTHROPIC_API_KEY", ""))
    return False


def _resolve_llm_config_from_row(row: LlmProviderConfig, purpose: Purpose) -> ResolvedLlmConfig:
    """Merge one admin row with env and code defaults for chat or draft."""
    provider = row.llm_provider or _CODE_DEFAULT_PROVIDER

    if purpose == "chat":
        model = _resolve_string(
            admin_value=row.chat_model,
            env_key="LLM_MODEL",
            code_default=_settings_model_default("LLM_MODEL", _CODE_DEFAULT_CHAT_MODEL),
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
            code_default=_settings_model_default("LLM_DRAFT_MODEL", _CODE_DEFAULT_DRAFT_MODEL),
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


def resolve_llm_config(purpose: Purpose) -> ResolvedLlmConfig:
    """Merge admin, env, and code defaults for chat or draft."""
    return _resolve_llm_config_from_row(get_llm_provider_config(), purpose)


def peek_draft_provider_api_key_configured() -> bool:
    """Whether the resolved draft provider's API key is set, without DB writes.

    Used from ``schedule_view`` for ``auto_draft_pending`` only. Reads the
    singleton row when present; otherwise assumes blank admin fields.
    """
    row = LlmProviderConfig.objects.filter(pk=LlmProviderConfig.SINGLETON_PK).first()
    if row is None:
        row = _default_admin_row()
    try:
        config = _resolve_llm_config_from_row(row, "draft")
    except ValueError:
        return False
    return provider_api_key_configured(config)
