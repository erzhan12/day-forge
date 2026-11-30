"""Select a provider client from resolved configuration."""

from __future__ import annotations

from ai.llm_config import ResolvedLlmConfig
from ai.models import LlmProviderConfig
from ai.providers.base import JsonCompletionClient
from ai.providers.openrouter import OpenRouterCompletionClient


def completion_client_for_provider(provider: str) -> JsonCompletionClient:
    """Return the completion client for a resolved provider id.

    Anthropic is implemented in a later PR; callers that need it before then
    receive ``NotImplementedError``.
    """
    if provider == LlmProviderConfig.Provider.OPENROUTER:
        return OpenRouterCompletionClient()
    if provider == LlmProviderConfig.Provider.ANTHROPIC:
        raise NotImplementedError("Anthropic provider client is not implemented yet")
    raise ValueError(f"unknown LLM provider: {provider!r}")


def completion_client_for_config(config: ResolvedLlmConfig) -> JsonCompletionClient:
    """Convenience wrapper using a :class:`~ai.llm_config.ResolvedLlmConfig`."""
    return completion_client_for_provider(config.provider)