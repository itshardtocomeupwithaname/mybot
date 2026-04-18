from __future__ import annotations

import copy

from mybot.llm.adapter import LLMResponse, LLMStream, TextBlock, ToolUseBlock, TokenUsage


class FakeStream(LLMStream):
    def __init__(self, response: LLMResponse) -> None:
        self._response = response

    @property
    def text_stream(self):
        for block in self._response.content:
            if getattr(block, "type", None) == "text":
                yield block.text

    def get_final_response(self) -> LLMResponse:
        return self._response


class FakeLLMClient:
    def __init__(
        self,
        responses: list[LLMResponse] | None = None,
        *,
        count_tokens_result: int | None = 0,
        count_tokens_exception: Exception | None = None,
    ) -> None:
        self._responses = list(responses or [])
        self.count_tokens_result = count_tokens_result
        self.count_tokens_exception = count_tokens_exception
        self.create_calls: list[dict] = []
        self.stream_calls: list[dict] = []
        self.count_calls: list[dict] = []

    def stream_create(self, **kwargs):
        self.stream_calls.append(copy.deepcopy(kwargs))
        if not self._responses:
            raise AssertionError("No fake responses left for stream_create")
        return FakeStream(self._responses.pop(0))

    def create(self, **kwargs):
        self.create_calls.append(copy.deepcopy(kwargs))
        if not self._responses:
            raise AssertionError("No fake responses left for create")
        return self._responses.pop(0)

    def count_tokens(self, **kwargs):
        self.count_calls.append(copy.deepcopy(kwargs))
        if self.count_tokens_exception is not None:
            raise self.count_tokens_exception
        return self.count_tokens_result


def text_response(text: str, *, input_tokens: int = 0, output_tokens: int = 0) -> LLMResponse:
    return LLMResponse(
        content=[TextBlock(text=text)],
        stop_reason="end_turn",
        usage=TokenUsage(input_tokens=input_tokens, output_tokens=output_tokens),
    )


def tool_response(tool_id: str, tool_name: str, tool_input: dict) -> LLMResponse:
    return LLMResponse(
        content=[ToolUseBlock(id=tool_id, name=tool_name, input=tool_input)],
        stop_reason="tool_use",
        usage=TokenUsage(),
    )
