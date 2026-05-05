"""Anthropic API adapter implementation."""

from __future__ import annotations

import logging
import re
from typing import Any, Iterator

from mybot.llm.adapter import (
    ContextLimitError,
    LLMClient,
    LLMResponse,
    LLMStream,
    TextBlock,
    TokenUsage,
    ToolUseBlock,
    _retry_on_rate_limit,
)

log = logging.getLogger(__name__)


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
