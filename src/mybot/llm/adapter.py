"""LLM provider abstraction: shared types, exceptions, and retry logic.

Concrete adapter implementations live in separate modules:
- ``mybot.llm.anthropic_adapter`` for Anthropic
- ``mybot.llm.openai_adapter`` for OpenAI-compatible endpoints
"""

from __future__ import annotations

import logging
import random
import time
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Iterator, TypeVar

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Unified data types
# ---------------------------------------------------------------------------

@dataclass
class TextBlock:
    type: str = field(default="text", init=False)
    text: str

    def to_dict(self) -> dict[str, Any]:
        return {"type": "text", "text": self.text}


@dataclass
class ToolUseBlock:
    type: str = field(default="tool_use", init=False)
    id: str
    name: str
    input: dict

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": "tool_use",
            "id": self.id,
            "name": self.name,
            "input": self.input,
        }


@dataclass
class TokenUsage:
    input_tokens: int | None = None
    output_tokens: int | None = None


@dataclass
class LLMResponse:
    content: list[TextBlock | ToolUseBlock]
    stop_reason: str  # "tool_use" | "end_turn"
    usage: TokenUsage = field(default_factory=TokenUsage)
    reasoning_content: str | None = None
    provider_metadata: dict[str, Any] = field(default_factory=dict)

    def text(self) -> str:
        """Return concatenated text from all text blocks."""
        return "".join(
            block.text for block in self.content
            if isinstance(block, TextBlock)
        )


class LLMStream:
    """Base class for streaming LLM responses."""

    @property
    def text_stream(self) -> Iterator[str]:
        raise NotImplementedError

    def get_final_response(self) -> LLMResponse:
        raise NotImplementedError

    def cleanup(self) -> None:
        pass


# ---------------------------------------------------------------------------
# Unified exceptions
# ---------------------------------------------------------------------------

class ContextLimitError(Exception):
    """Raised when the model's context window is exceeded."""

    def __init__(self, message: str, reported_cap: int | None = None) -> None:
        super().__init__(message)
        self.reported_cap = reported_cap


# ---------------------------------------------------------------------------
# Rate-limit retry helper
# ---------------------------------------------------------------------------

T = TypeVar("T")

_RATE_LIMIT_MAX_RETRIES = 3
_RATE_LIMIT_BASE_DELAY = 1.0
_RATE_LIMIT_MAX_DELAY = 30.0


def _is_rate_limit_error(exc: BaseException) -> bool:
    """Check if an exception is a rate-limit error from either SDK."""
    type_name = type(exc).__name__
    if type_name == "RateLimitError":
        return True
    s = str(exc).lower()
    return "429" in s or "rate limit" in s or "too many requests" in s


def _retry_on_rate_limit(
    fn: Callable[[], T],
    *,
    max_retries: int = _RATE_LIMIT_MAX_RETRIES,
    base_delay: float = _RATE_LIMIT_BASE_DELAY,
) -> T:
    """Call *fn* with retry-on-429 and exponential back-off + jitter."""
    for attempt in range(max_retries + 1):
        try:
            return fn()
        except Exception as exc:
            if not _is_rate_limit_error(exc) or attempt == max_retries:
                raise
            delay = min(base_delay * (2 ** attempt), _RATE_LIMIT_MAX_DELAY) + random.uniform(0, 0.5)
            log.warning(
                "Rate limited, retrying in %.1fs (attempt %d/%d)",
                delay, attempt + 1, max_retries,
            )
            time.sleep(delay)
    raise RuntimeError("unreachable")


# ---------------------------------------------------------------------------
# Abstract base class
# ---------------------------------------------------------------------------

class LLMClient(ABC):
    """Unified LLM client interface."""

    @abstractmethod
    def stream_create(
        self,
        *,
        model: str,
        system: str,
        messages: list,
        tools: list,
        max_tokens: int,
    ) -> LLMStream:
        ...

    @abstractmethod
    def create(
        self,
        *,
        model: str,
        system: str,
        messages: list,
        tools: list,
        max_tokens: int,
    ) -> LLMResponse:
        ...

    @abstractmethod
    def count_tokens(
        self,
        *,
        model: str,
        system: str,
        messages: list,
        tools: list,
    ) -> int | None:
        """Return token count or None if the provider has no counting endpoint."""
        ...
