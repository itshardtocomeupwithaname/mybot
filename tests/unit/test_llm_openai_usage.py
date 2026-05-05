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
