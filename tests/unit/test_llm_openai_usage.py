from types import SimpleNamespace

from mybot.llm.openai_adapter import _OpenAIStream, _extract_openai_usage_fallback, _openai_response_to_llm


def test_openai_response_to_llm_reads_usage_when_present():
    response = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="ok", tool_calls=[]), finish_reason="stop")],
        usage=SimpleNamespace(prompt_tokens=12, completion_tokens=34),
    )
    llm = _openai_response_to_llm(response)
    assert llm.usage.input_tokens == 12
    assert llm.usage.output_tokens == 34


def test_openai_response_to_llm_keeps_usage_unknown_when_missing():
    response = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="ok", tool_calls=[]), finish_reason="stop")],
        usage=None,
    )
    llm = _openai_response_to_llm(response)
    assert llm.usage.input_tokens is None
    assert llm.usage.output_tokens is None


def test_openai_stream_reads_usage_from_chunk_even_with_choices():
    chunk = SimpleNamespace(
        choices=[SimpleNamespace(delta=SimpleNamespace(content="hello", tool_calls=None), finish_reason="stop")],
        usage=SimpleNamespace(prompt_tokens=7, completion_tokens=9),
    )
    stream = _OpenAIStream(iter([chunk]))
    assert "".join(stream.text_stream) == "hello"
    response = stream.get_final_response()
    assert response.usage.input_tokens == 7
    assert response.usage.output_tokens == 9


def test_extract_openai_usage_fallback_from_response_wrapper():
    stream_obj = SimpleNamespace(response=SimpleNamespace(usage=SimpleNamespace(prompt_tokens=5, completion_tokens=6)))
    usage = _extract_openai_usage_fallback(stream_obj)
    assert usage is not None
    assert usage.input_tokens == 5
    assert usage.output_tokens == 6


def test_openai_response_to_llm_keeps_reasoning_content():
    response = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="ok", tool_calls=[], reasoning_content="thinking..."), finish_reason="stop")],
        usage=SimpleNamespace(prompt_tokens=1, completion_tokens=2),
    )
    llm = _openai_response_to_llm(response)
    assert llm.reasoning_content == "thinking..."


def test_openai_response_to_llm_writes_provider_metadata():
    response = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="ok", tool_calls=[], reasoning_content="thinking..."), finish_reason="stop")],
        usage=SimpleNamespace(prompt_tokens=1, completion_tokens=2),
    )
    llm = _openai_response_to_llm(response, profile="xiaomi-openai")
    assert llm.provider_metadata == {"xiaomi-openai": {"reasoning_content": "thinking..."}}


def test_openai_response_to_llm_reads_reasoning_content_from_model_extra():
    response = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content="ok",
                    tool_calls=[],
                    model_extra={"reasoning_content": "thinking..."},
                ),
                finish_reason="stop",
            )
        ],
        usage=SimpleNamespace(prompt_tokens=1, completion_tokens=2),
    )
    llm = _openai_response_to_llm(response)
    assert llm.reasoning_content == "thinking..."


def test_openai_response_to_llm_reasoning_content_none_when_absent():
    response = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="ok", tool_calls=[]), finish_reason="stop")],
        usage=SimpleNamespace(prompt_tokens=1, completion_tokens=2),
    )
    llm = _openai_response_to_llm(response)
    assert llm.reasoning_content is None


def test_openai_stream_collects_reasoning_content():
    chunk = SimpleNamespace(
        choices=[SimpleNamespace(delta=SimpleNamespace(content="answer", tool_calls=None, reasoning_content="step1"), finish_reason=None)],
        usage=None,
    )
    chunk2 = SimpleNamespace(
        choices=[SimpleNamespace(delta=SimpleNamespace(content="", tool_calls=None, reasoning_content=" step2"), finish_reason="stop")],
        usage=None,
    )
    stream = _OpenAIStream(iter([chunk, chunk2]), profile="xiaomi-openai")
    "".join(stream.text_stream)
    response = stream.get_final_response()
    assert response.reasoning_content == "step1 step2"
    assert response.provider_metadata == {"xiaomi-openai": {"reasoning_content": "step1 step2"}}


def test_openai_stream_collects_reasoning_content_from_model_extra():
    chunk = SimpleNamespace(
        choices=[
            SimpleNamespace(
                delta=SimpleNamespace(
                    content="answer",
                    tool_calls=None,
                    model_extra={"reasoning_content": "step1"},
                ),
                finish_reason=None,
            )
        ],
        usage=None,
    )
    chunk2 = SimpleNamespace(
        choices=[
            SimpleNamespace(
                delta=SimpleNamespace(
                    content="",
                    tool_calls=None,
                    model_extra={"reasoning_content": " step2"},
                ),
                finish_reason="stop",
            )
        ],
        usage=None,
    )
    stream = _OpenAIStream(iter([chunk, chunk2]))
    "".join(stream.text_stream)
    response = stream.get_final_response()
    assert response.reasoning_content == "step1 step2"


def test_openai_stream_reasoning_content_none_when_absent():
    chunk = SimpleNamespace(
        choices=[SimpleNamespace(delta=SimpleNamespace(content="ok", tool_calls=None), finish_reason="stop")],
        usage=None,
    )
    stream = _OpenAIStream(iter([chunk]))
    "".join(stream.text_stream)
    response = stream.get_final_response()
    assert response.reasoning_content is None


def test_anthropic_to_openai_passes_back_reasoning_content():
    from mybot.llm.openai_adapter import _anthropic_to_openai_messages

    messages = [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": [{"type": "text", "text": "hello"}], "reasoning_content": "let me think"},
        {"role": "user", "content": "thanks"},
    ]
    oai = _anthropic_to_openai_messages("", messages)
    assert len(oai) == 3
    assert oai[1]["reasoning_content"] == "let me think"


def test_anthropic_to_openai_omits_reasoning_content_when_none():
    from mybot.llm.openai_adapter import _anthropic_to_openai_messages

    messages = [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": [{"type": "text", "text": "hello"}]},
    ]
    oai = _anthropic_to_openai_messages("", messages)
    assert "reasoning_content" not in oai[1]


def test_anthropic_to_openai_preserves_empty_reasoning_content():
    from mybot.llm.openai_adapter import _anthropic_to_openai_messages

    messages = [
        {"role": "assistant", "content": [{"type": "text", "text": "hello"}], "reasoning_content": ""},
    ]
    oai = _anthropic_to_openai_messages("", messages)
    assert oai[0]["reasoning_content"] == ""


def test_anthropic_to_openai_fills_empty_reasoning_for_tool_calls():
    from mybot.llm.openai_adapter import _anthropic_to_openai_messages

    messages = [
        {
            "role": "assistant",
            "content": [{"type": "tool_use", "id": "call-1", "name": "list_tools", "input": {}}],
        },
    ]
    oai = _anthropic_to_openai_messages("", messages)
    assert oai[0]["reasoning_content"] == ""
    assert oai[0]["tool_calls"][0]["id"] == "call-1"
