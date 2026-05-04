"""LLM provider abstraction: unified interface over Anthropic and OpenAI APIs.

All SDK-specific details are encapsulated inside concrete adapter classes.
Agent / subagent / compaction code only depends on LLMClient and the
data types defined here.
"""

from __future__ import annotations

import json
import logging
import random
import re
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
    # Unreachable, but satisfies type checker.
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


# ---------------------------------------------------------------------------
# Anthropic adapter
# ---------------------------------------------------------------------------

def _parse_context_cap(exc: BaseException) -> int | None:
    m = re.search(r"limit\s*\(\s*(\d+)\s*\)", str(exc))
    return int(m.group(1)) if m else None


def _is_context_limit_error(exc: BaseException) -> bool:
    s = str(exc).lower()
    return "context window" in s or "exceeds limit" in s


class _AnthropicStream(LLMStream):
    """Wraps an already-entered Anthropic MessageStream."""

    def __init__(self, stream: Any, ctx_manager: Any) -> None:
        self._stream = stream
        self._ctx_manager = ctx_manager
        self._cleaned = False

    @property
    def text_stream(self) -> Iterator[str]:
        return self._stream.text_stream

    def get_final_response(self) -> LLMResponse:
        msg = self._stream.get_final_message()
        self._cleanup()
        blocks: list[TextBlock | ToolUseBlock] = []
        for b in msg.content:
            if b.type == "text":
                blocks.append(TextBlock(text=b.text))
            elif b.type == "tool_use":
                inp = b.input if isinstance(b.input, dict) else {}
                blocks.append(ToolUseBlock(id=b.id, name=b.name, input=inp))
            else:
                blocks.append(TextBlock(text=str(b)))
        stop = "tool_use" if msg.stop_reason == "tool_use" else "end_turn"
        usage = TokenUsage(
            input_tokens=getattr(msg.usage, "input_tokens", 0),
            output_tokens=getattr(msg.usage, "output_tokens", 0),
        )
        return LLMResponse(content=blocks, stop_reason=stop, usage=usage)

    def _cleanup(self) -> None:
        if not self._cleaned:
            self._cleaned = True
            try:
                self._ctx_manager.__exit__(None, None, None)
            except Exception:
                pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self._cleanup()

    def cleanup(self) -> None:
        self._cleanup()


class AnthropicAdapter(LLMClient):

    def __init__(self, *, api_key: str, base_url: str | None = None) -> None:
        import os
        from anthropic import Anthropic

        if base_url:
            os.environ.pop("ANTHROPIC_AUTH_TOKEN", None)
        kwargs: dict[str, Any] = {"api_key": api_key}
        if base_url:
            kwargs["base_url"] = base_url
        self._client = Anthropic(**kwargs)

    def stream_create(
        self,
        *,
        model: str,
        system: str,
        messages: list,
        tools: list,
        max_tokens: int,
    ) -> _AnthropicStream:
        from anthropic import BadRequestError

        def _call():
            ctx = self._client.messages.stream(
                model=model,
                system=system,
                messages=messages,
                tools=tools,
                max_tokens=max_tokens,
            )
            # __enter__() triggers the actual API request, so errors are caught here
            s = ctx.__enter__()
            return ctx, s

        try:
            ctx_manager, stream = _retry_on_rate_limit(_call)
        except BadRequestError as exc:
            if _is_context_limit_error(exc):
                raise ContextLimitError(
                    str(exc), reported_cap=_parse_context_cap(exc)
                ) from exc
            raise
        return _AnthropicStream(stream, ctx_manager)

    def create(
        self,
        *,
        model: str,
        system: str,
        messages: list,
        tools: list,
        max_tokens: int,
    ) -> LLMResponse:
        from anthropic import BadRequestError

        def _call():
            return self._client.messages.create(
                model=model,
                system=system,
                messages=messages,
                tools=tools if tools else None,
                max_tokens=max_tokens,
            )

        try:
            msg = _retry_on_rate_limit(_call)
        except BadRequestError as exc:
            if _is_context_limit_error(exc):
                raise ContextLimitError(
                    str(exc), reported_cap=_parse_context_cap(exc)
                ) from exc
            raise

        blocks: list[TextBlock | ToolUseBlock] = []
        for b in msg.content:
            if b.type == "text":
                blocks.append(TextBlock(text=b.text))
            elif b.type == "tool_use":
                inp = b.input if isinstance(b.input, dict) else {}
                blocks.append(ToolUseBlock(id=b.id, name=b.name, input=inp))
            else:
                blocks.append(TextBlock(text=str(b)))
        stop = "tool_use" if msg.stop_reason == "tool_use" else "end_turn"
        usage = TokenUsage(
            input_tokens=getattr(msg.usage, "input_tokens", 0),
            output_tokens=getattr(msg.usage, "output_tokens", 0),
        )
        return LLMResponse(content=blocks, stop_reason=stop, usage=usage)

    def count_tokens(
        self,
        *,
        model: str,
        system: str,
        messages: list,
        tools: list,
    ) -> int | None:
        try:
            result = self._client.messages.count_tokens(
                model=model,
                system=system,
                messages=messages,
                tools=tools,
            )
            return result.input_tokens
        except Exception as exc:
            if "404" in str(exc) or "Not Found" in str(exc):
                return None
            raise


# ---------------------------------------------------------------------------
# OpenAI adapter
# ---------------------------------------------------------------------------

def _anthropic_to_openai_messages(
    system: str, messages: list
) -> list[dict[str, Any]]:
    """Convert internal message format to OpenAI chat.completions format."""
    oai: list[dict[str, Any]] = []
    if system:
        oai.append({"role": "system", "content": system})

    for msg in messages:
        role = msg.get("role")
        content = msg.get("content")

        if role == "user":
            if isinstance(content, list):
                tool_results = []
                text_parts = []
                for part in content:
                    if isinstance(part, dict) and part.get("type") == "tool_result":
                        tool_results.append(part)
                    elif isinstance(part, dict) and part.get("type") == "text":
                        text_parts.append(part.get("text", ""))
                    elif isinstance(part, str):
                        text_parts.append(part)
                    else:
                        text_parts.append(str(part))

                for tr in tool_results:
                    oai.append({
                        "role": "tool",
                        "tool_call_id": tr.get("tool_use_id", ""),
                        "content": tr.get("content", ""),
                    })
                if text_parts:
                    oai.append({"role": "user", "content": "\n".join(text_parts)})
            elif isinstance(content, str):
                oai.append({"role": "user", "content": content})
            else:
                oai.append({"role": "user", "content": str(content)})

        elif role == "assistant":
            if isinstance(content, list):
                tool_calls = []
                text_parts = []
                for part in content:
                    if isinstance(part, dict):
                        if part.get("type") == "tool_use":
                            tool_calls.append({
                                "id": part.get("id", ""),
                                "type": "function",
                                "function": {
                                    "name": part.get("name", ""),
                                    "arguments": json.dumps(
                                        part.get("input", {}), ensure_ascii=False
                                    ),
                                },
                            })
                        elif part.get("type") == "text":
                            text_parts.append(part.get("text", ""))
                        else:
                            text_parts.append(str(part))
                    else:
                        text_parts.append(str(part))

                asst_msg: dict[str, Any] = {"role": "assistant"}
                if text_parts:
                    asst_msg["content"] = "\n".join(text_parts)
                if tool_calls:
                    asst_msg["tool_calls"] = tool_calls
                if "content" in asst_msg or "tool_calls" in asst_msg:
                    oai.append(asst_msg)
                else:
                    log.warning("Skipping empty assistant message during OpenAI conversion")
            elif isinstance(content, str):
                oai.append({"role": "assistant", "content": content})
            else:
                oai.append({"role": "assistant", "content": str(content)})
        else:
            oai.append({"role": role, "content": str(content) if content else ""})

    return oai


def _tools_to_openai(tools: list[dict]) -> list[dict]:
    """Convert {name, description, input_schema} to OpenAI function format."""
    if not tools:
        return []
    return [
        {
            "type": "function",
            "function": {
                "name": t["name"],
                "description": t.get("description", ""),
                "parameters": t.get("input_schema", {"type": "object", "properties": {}}),
            },
        }
        for t in tools
    ]


def _openai_response_to_llm(response: Any) -> LLMResponse:
    """Convert OpenAI chat completion response to LLMResponse."""
    choice = response.choices[0]
    msg = choice.message
    blocks: list[TextBlock | ToolUseBlock] = []

    if msg.content:
        blocks.append(TextBlock(text=msg.content))

    if msg.tool_calls:
        for tc in msg.tool_calls:
            try:
                inp = json.loads(tc.function.arguments)
            except (json.JSONDecodeError, TypeError):
                inp = {}
            blocks.append(
                ToolUseBlock(id=tc.id, name=tc.function.name, input=inp)
            )

    finish = choice.finish_reason
    stop = "tool_use" if finish == "tool_calls" else "end_turn"
    usage_obj = getattr(response, "usage", None)
    usage = TokenUsage(
        input_tokens=getattr(usage_obj, "prompt_tokens", None) if usage_obj is not None else None,
        output_tokens=getattr(usage_obj, "completion_tokens", None) if usage_obj is not None else None,
    )
    return LLMResponse(content=blocks, stop_reason=stop, usage=usage)


class _OpenAIStream(LLMStream):

    def __init__(self, response_iter: Any) -> None:
        self._raw_iter = response_iter
        self._text_parts: list[str] = []
        self._tool_call_buffers: dict[int, dict[str, Any]] = {}
        self._finish_reason: str = "stop"
        self._consumed = False
        self._usage: TokenUsage = TokenUsage()

    @property
    def text_stream(self) -> Iterator[str]:
        if self._consumed:
            return iter(self._text_parts)
        self._consumed = True

        for chunk in self._raw_iter:
            if hasattr(chunk, "usage") and chunk.usage is not None:
                self._usage = TokenUsage(
                    input_tokens=getattr(chunk.usage, "prompt_tokens", None),
                    output_tokens=getattr(chunk.usage, "completion_tokens", None),
                )
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            finish = chunk.choices[0].finish_reason

            if delta and delta.content:
                self._text_parts.append(delta.content)
                yield delta.content

            if delta and delta.tool_calls:
                for tc_delta in delta.tool_calls:
                    idx = tc_delta.index
                    buf = self._tool_call_buffers.get(idx)
                    if buf is None:
                        buf = {"id": "", "name": "", "arguments": ""}
                        self._tool_call_buffers[idx] = buf
                    if tc_delta.id:
                        buf["id"] = tc_delta.id
                    if tc_delta.function:
                        if tc_delta.function.name:
                            buf["name"] = tc_delta.function.name
                        if tc_delta.function.arguments:
                            buf["arguments"] += tc_delta.function.arguments

            if finish:
                self._finish_reason = finish

    def get_final_response(self) -> LLMResponse:
        if not self._consumed:
            for _ in self.text_stream:
                pass

        if self._usage.input_tokens is None and self._usage.output_tokens is None:
            fallback_usage = _extract_openai_usage_fallback(self._raw_iter)
            if fallback_usage is not None:
                self._usage = fallback_usage

        blocks: list[TextBlock | ToolUseBlock] = []
        if self._text_parts:
            blocks.append(TextBlock(text="".join(self._text_parts)))

        for idx in sorted(self._tool_call_buffers):
            buf = self._tool_call_buffers[idx]
            try:
                inp = json.loads(buf["arguments"])
            except (json.JSONDecodeError, TypeError):
                inp = {}
            blocks.append(
                ToolUseBlock(id=buf["id"], name=buf["name"], input=inp)
            )

        stop = "tool_use" if self._finish_reason == "tool_calls" else "end_turn"
        return LLMResponse(content=blocks, stop_reason=stop, usage=self._usage)


def _extract_openai_usage_fallback(stream_obj: Any) -> TokenUsage | None:
    candidates = [
        getattr(stream_obj, "usage", None),
        getattr(getattr(stream_obj, "response", None), "usage", None),
    ]
    for usage_obj in candidates:
        if usage_obj is None:
            continue
        prompt_tokens = getattr(usage_obj, "prompt_tokens", None)
        completion_tokens = getattr(usage_obj, "completion_tokens", None)
        if prompt_tokens is None and completion_tokens is None:
            continue
        return TokenUsage(
            input_tokens=prompt_tokens,
            output_tokens=completion_tokens,
        )
    return None


def _is_openai_context_limit(exc: BaseException) -> bool:
    s = str(exc).lower()
    return "context_length_exceeded" in s or "maximum context length" in s


def _parse_openai_context_cap(exc: BaseException) -> int | None:
    m = re.search(r"maximum context length.*?(\d+)", str(exc))
    if m:
        return int(m.group(1))
    return None


class OpenAIAdapter(LLMClient):

    def __init__(self, *, api_key: str, base_url: str | None = None) -> None:
        from openai import OpenAI

        kwargs: dict[str, Any] = {"api_key": api_key}
        if base_url:
            kwargs["base_url"] = base_url
        self._client = OpenAI(**kwargs)

    def stream_create(
        self,
        *,
        model: str,
        system: str,
        messages: list,
        tools: list,
        max_tokens: int,
    ) -> _OpenAIStream:
        from openai import BadRequestError

        oai_messages = _anthropic_to_openai_messages(system, messages)
        oai_tools = _tools_to_openai(tools)

        def _call():
            return self._client.chat.completions.create(
                model=model,
                messages=oai_messages,
                tools=oai_tools if oai_tools else None,
                max_tokens=max_tokens,
                stream=True,
                stream_options={"include_usage": True},
            )

        try:
            response = _retry_on_rate_limit(_call)
        except BadRequestError as exc:
            if _is_openai_context_limit(exc):
                raise ContextLimitError(
                    str(exc), reported_cap=_parse_openai_context_cap(exc)
                ) from exc
            raise
        return _OpenAIStream(response)

    def create(
        self,
        *,
        model: str,
        system: str,
        messages: list,
        tools: list,
        max_tokens: int,
    ) -> LLMResponse:
        from openai import BadRequestError

        oai_messages = _anthropic_to_openai_messages(system, messages)
        oai_tools = _tools_to_openai(tools)

        def _call():
            return self._client.chat.completions.create(
                model=model,
                messages=oai_messages,
                tools=oai_tools if oai_tools else None,
                max_tokens=max_tokens,
                stream=False,
            )

        try:
            response = _retry_on_rate_limit(_call)
        except BadRequestError as exc:
            if _is_openai_context_limit(exc):
                raise ContextLimitError(
                    str(exc), reported_cap=_parse_openai_context_cap(exc)
                ) from exc
            raise
        return _openai_response_to_llm(response)

    def count_tokens(
        self,
        *,
        model: str,
        system: str,
        messages: list,
        tools: list,
    ) -> None:
        return None
