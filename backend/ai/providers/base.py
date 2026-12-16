"""Provider-agnostic JSON completion contract."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from ai.llm_schemas import OutputSchema


@dataclass(frozen=True, slots=True)
class JsonCompletionRequest:
    """Parameters for one JSON-object completion call."""

    model: str
    messages: list[dict[str, str]]
    timeout: float
    max_tokens: int | None = None
    reasoning_effort: str = ""
    # Structured-output schema for this call (feature 0124). ``None`` keeps
    # the provider's plain JSON mode.
    output_schema: OutputSchema | None = None


@dataclass(frozen=True, slots=True)
class JsonCompletionResult:
    """Normalized provider response for downstream JSON parsing."""

    content: str


class JsonCompletionClient(Protocol):
    """Async client that returns assistant text for a JSON-schema prompt."""

    async def complete_json(self, request: JsonCompletionRequest) -> JsonCompletionResult: ...