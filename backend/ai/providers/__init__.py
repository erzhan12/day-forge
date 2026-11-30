"""LLM provider clients (OpenRouter and Anthropic)."""

from ai.providers.anthropic import (
    AnthropicCompletionClient,
    build_anthropic_create_kwargs,
    extract_assistant_text,
)
from ai.providers.base import JsonCompletionClient, JsonCompletionRequest, JsonCompletionResult
from ai.providers.factory import completion_client_for_provider
from ai.providers.openrouter import OpenRouterCompletionClient, build_openrouter_create_kwargs

__all__ = [
    "AnthropicCompletionClient",
    "JsonCompletionClient",
    "JsonCompletionRequest",
    "JsonCompletionResult",
    "OpenRouterCompletionClient",
    "build_anthropic_create_kwargs",
    "build_openrouter_create_kwargs",
    "completion_client_for_provider",
    "extract_assistant_text",
]