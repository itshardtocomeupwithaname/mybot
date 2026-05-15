from types import SimpleNamespace

from mybot.llm.anthropic_adapter import _get_anthropic_reasoning_content, _get_anthropic_thinking_metadata, _serialize_anthropic_messages


def test_get_anthropic_reasoning_content_reads_thinking_block():
    msg = SimpleNamespace(
        content=[
            SimpleNamespace(type="thinking", thinking="step1", signature="sig"),
            SimpleNamespace(type="text", text="done"),
        ]
    )
    assert _get_anthropic_reasoning_content(msg) == "step1"


def test_get_anthropic_thinking_metadata_reads_thinking_block():
    msg = SimpleNamespace(
        content=[
            SimpleNamespace(type="thinking", thinking="step1", signature="sig"),
            SimpleNamespace(type="text", text="done"),
        ]
    )
    assert _get_anthropic_thinking_metadata(msg) == {"thinking": "step1", "signature": "sig"}


def test_serialize_anthropic_messages_keeps_thinking_blocks():
    messages = [
        {
            "role": "assistant",
            "content": [
                {"type": "thinking", "thinking": "step1", "signature": "sig"},
                {"type": "tool_use", "id": "call-1", "name": "list_tools", "input": {}},
            ],
        }
    ]
    assert _serialize_anthropic_messages(messages) == messages


def test_anthropic_response_does_not_turn_thinking_block_into_text_content():
    from mybot.llm.anthropic_adapter import _AnthropicStream

    msg = SimpleNamespace(
        content=[
            SimpleNamespace(type="thinking", thinking="step1", signature="sig"),
            SimpleNamespace(type="text", text="done"),
        ],
        stop_reason="end_turn",
        usage=SimpleNamespace(input_tokens=1, output_tokens=2),
    )

    class _FakeStream:
        text_stream = iter(())

        def get_final_message(self):
            return msg

    class _FakeCtx:
        def __exit__(self, *args):
            return None

    stream = _AnthropicStream(_FakeStream(), _FakeCtx(), profile="xiaomi-anthropic")
    response = stream.get_final_response()

    assert [block.text for block in response.content] == ["done"]
    assert response.provider_metadata == {
        "xiaomi-anthropic": {
            "thinking": "step1",
            "signature": "sig",
            "reasoning_content": "step1",
        }
    }
