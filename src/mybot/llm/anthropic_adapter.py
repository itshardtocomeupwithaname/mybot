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


def _get_mapping_value(obj: Any, key: str) -> Any:
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def _get_anthropic_reasoning_content(obj: Any) -> str | None:
    value = _get_mapping_value(obj, "reasoning_content")
    if value is not None:
        return str(value)

    extra = _get_mapping_value(obj, "model_extra")
    if isinstance(extra, dict):
        value = extra.get("reasoning_content")
        if value is not None:
            return str(value)

    pieces: list[str] = []
    content = _get_mapping_value(obj, "content")
    if isinstance(content, list):
        for block in content:
            block_type = _get_mapping_value(block, "type")
            if block_type not in ("thinking", "reasoning", "redacted_thinking"):
                continue
            for key in ("thinking", "reasoning", "text", "content"):
                part = _get_mapping_value(block, key)
                if part is not None:
                    pieces.append(str(part))
                    break
    return "".join(pieces) if pieces else None


def _get_anthropic_thinking_metadata(obj: Any) -> dict[str, str]:
    content = _get_mapping_value(obj, "content")
    if not isinstance(content, list):
        return {}
    for block in content:
        block_type = _get_mapping_value(block, "type")
        if block_type != "thinking":
            continue
        return {
            "thinking": str(_get_mapping_value(block, "thinking") or ""),
            "signature": str(_get_mapping_value(block, "signature") or ""),
        }
    return {}


def _serialize_anthropic_messages(messages: list) -> list:
    serialized = []
    for msg in messages:
        if not isinstance(msg, dict):
            continue
        role = msg.get("role")
        content = msg.get("content")
        if isinstance(content, list):
            parts = []
            for part in content:
                if isinstance(part, dict):
                    parts.append(part)
                elif isinstance(part, str):
                    parts.append({"type": "text", "text": part})
                else:
                    parts.append({"type": "text", "text": str(part)})
            serialized.append({"role": role, "content": parts})
        else:
            serialized.append({"role": role, "content": content if isinstance(content, str) else str(content)})
    return serialized


def _parse_context_cap(exc: BaseException) -> int | None:
    m = re.search(r"limit\s*\(\s*(\d+)\s*\)", str(exc))
    return int(m.group(1)) if m else None


def _is_context_limit_error(exc: BaseException) -> bool:
    s = str(exc).lower()
    return "context window" in s or "exceeds limit" in s


class _AnthropicStream(LLMStream):
    """Wraps an already-entered Anthropic MessageStream."""

    def __init__(self, stream: Any, ctx_manager: Any, *, profile: str | None = None) -> None:
        self._stream = stream
        self._ctx_manager = ctx_manager
        self._cleaned = False
        self._profile = profile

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
        stop = "tool_use" if msg.stop_reason == "tool_use" else "end_turn"
        usage = TokenUsage(
            input_tokens=getattr(msg.usage, "input_tokens", 0),
            output_tokens=getattr(msg.usage, "output_tokens", 0),
        )
        reasoning = _get_anthropic_reasoning_content(msg)
        thinking_metadata = _get_anthropic_thinking_metadata(msg)
        provider_metadata = {}
        if self._profile and (reasoning is not None or thinking_metadata):
            provider_metadata[self._profile] = {
                **thinking_metadata,
                **({"reasoning_content": reasoning} if reasoning is not None else {}),
            }
        return LLMResponse(
            content=blocks,
            stop_reason=stop,
            usage=usage,
            reasoning_content=reasoning,
            provider_metadata=provider_metadata,
        )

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

    def __init__(self, *, api_key: str, base_url: str | None = None, profile: str | None = None) -> None:
        import os
        from anthropic import Anthropic

        if base_url:
            os.environ.pop("ANTHROPIC_AUTH_TOKEN", None)
        kwargs: dict[str, Any] = {"api_key": api_key}
        if base_url:
            kwargs["base_url"] = base_url
        self._client = Anthropic(**kwargs)
        self._profile = profile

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

        anthropic_messages = _serialize_anthropic_messages(messages)
        def _call():
            ctx = self._client.messages.stream(
                model=model,
                system=system,
                messages=anthropic_messages,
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
        return _AnthropicStream(stream, ctx_manager, profile=self._profile)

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

        anthropic_messages = _serialize_anthropic_messages(messages)
        def _call():
            return self._client.messages.create(
                model=model,
                system=system,
                messages=anthropic_messages,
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
        stop = "tool_use" if msg.stop_reason == "tool_use" else "end_turn"
        usage = TokenUsage(
            input_tokens=getattr(msg.usage, "input_tokens", 0),
            output_tokens=getattr(msg.usage, "output_tokens", 0),
        )
        reasoning = _get_anthropic_reasoning_content(msg)
        thinking_metadata = _get_anthropic_thinking_metadata(msg)
        provider_metadata = {}
        if self._profile and (reasoning is not None or thinking_metadata):
            provider_metadata[self._profile] = {
                **thinking_metadata,
                **({"reasoning_content": reasoning} if reasoning is not None else {}),
            }
        return LLMResponse(
            content=blocks,
            stop_reason=stop,
            usage=usage,
            reasoning_content=reasoning,
            provider_metadata=provider_metadata,
        )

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
