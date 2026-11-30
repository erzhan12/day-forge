"""LLM provider clients (OpenRouter and Anthropic).

Import concrete clients from ``ai.providers.openrouter``, ``ai.providers.anthropic``,
or ``ai.providers.factory`` to avoid eager import cycles with ``ai.service``.
"""

from ai.providers.base import JsonCompletionClient, JsonCompletionRequest, JsonCompletionResult

__all__ = [
    "JsonCompletionClient",
    "JsonCompletionRequest",
    "JsonCompletionResult",
]