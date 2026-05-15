"""OpenAI-compatible API adapter implementation."""

from __future__ import annotations

import json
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


def _get_reasoning_content(obj: Any) -> str | None:
    value = getattr(obj, "reasoning_content", None)
    if value:
        return str(value)

    extra = getattr(obj, "model_extra", None)
    if isinstance(extra, dict):
        value = extra.get("reasoning_content")
        if value:
            return str(value)

    if isinstance(obj, dict):
        value = obj.get("reasoning_content")
        if value:
            return str(value)
        extra = obj.get("model_extra")
        if isinstance(extra, dict):
            value = extra.get("reasoning_content")
            if value:
                return str(value)

    return None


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
                if "reasoning_content" in msg:
                    asst_msg["reasoning_content"] = str(msg.get("reasoning_content") or "")
                elif tool_calls:
                    asst_msg["reasoning_content"] = ""
                if "content" in asst_msg or "tool_calls" in asst_msg:
                    oai.append(asst_msg)
                else:
                    log.warning("Skipping empty assistant message during OpenAI conversion")
            elif isinstance(content, str):
                asst_msg: dict[str, Any] = {"role": "assistant", "content": content}
                if "reasoning_content" in msg:
                    asst_msg["reasoning_content"] = str(msg.get("reasoning_content") or "")
                oai.append(asst_msg)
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


def _openai_response_to_llm(response: Any, *, profile: str | None = None) -> LLMResponse:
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
    reasoning = _get_reasoning_content(msg)
    provider_metadata = {}
    if profile and reasoning is not None:
        provider_metadata[profile] = {"reasoning_content": reasoning}
    return LLMResponse(
        content=blocks,
        stop_reason=stop,
        usage=usage,
        reasoning_content=reasoning,
        provider_metadata=provider_metadata,
    )


class _OpenAIStream(LLMStream):

    def __init__(self, response_iter: Any, *, profile: str | None = None) -> None:
        self._raw_iter = response_iter
        self._text_parts: list[str] = []
        self._tool_call_buffers: dict[int, dict[str, Any]] = {}
        self._finish_reason: str = "stop"
        self._consumed = False
        self._usage: TokenUsage = TokenUsage()
        self._reasoning_parts: list[str] = []
        self._profile = profile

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

            if delta:
                reasoning = _get_reasoning_content(delta)
                if reasoning:
                    self._reasoning_parts.append(reasoning)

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
        reasoning = "".join(self._reasoning_parts) or None
        provider_metadata = {}
        if self._profile and reasoning is not None:
            provider_metadata[self._profile] = {"reasoning_content": reasoning}
        return LLMResponse(
            content=blocks,
            stop_reason=stop,
            usage=self._usage,
            reasoning_content=reasoning,
            provider_metadata=provider_metadata,
        )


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

    def __init__(self, *, api_key: str, base_url: str | None = None, profile: str | None = None) -> None:
        from openai import OpenAI

        kwargs: dict[str, Any] = {"api_key": api_key}
        if base_url:
            kwargs["base_url"] = base_url
        self._client = OpenAI(**kwargs)
        self._profile = profile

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
        return _OpenAIStream(response, profile=self._profile)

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
        return _openai_response_to_llm(response, profile=self._profile)

    def count_tokens(
        self,
        *,
        model: str,
        system: str,
        messages: list,
        tools: list,
    ) -> None:
        return None
