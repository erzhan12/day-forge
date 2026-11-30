"""LLM provider clients (OpenRouter, Anthropic in later PRs)."""

from ai.providers.base import JsonCompletionClient, JsonCompletionRequest, JsonCompletionResult
from ai.providers.factory import completion_client_for_provider
from ai.providers.openrouter import OpenRouterCompletionClient, build_openrouter_create_kwargs

__all__ = [
    "JsonCompletionClient",
    "JsonCompletionRequest",
    "JsonCompletionResult",
    "OpenRouterCompletionClient",
    "build_openrouter_create_kwargs",
    "completion_client_for_provider",
]