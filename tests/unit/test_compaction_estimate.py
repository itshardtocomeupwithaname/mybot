from mybot.compaction.estimate import count_input_tokens

from tests.helpers import FakeLLMClient


def test_count_input_tokens_prefers_provider_result():
    client = FakeLLMClient(count_tokens_result=123)

    result = count_input_tokens(
        client,
        model_id="fake-model",
        system="system",
        messages=[{"role": "user", "content": "hello"}],
        tools=[],
    )

    assert result == 123


def test_count_input_tokens_falls_back_to_local_estimate_on_none():
    client = FakeLLMClient(count_tokens_result=None)

    result = count_input_tokens(
        client,
        model_id="fake-model",
        system="abc",
        messages=[{"role": "user", "content": "hello"}],
        tools=[],
    )

    assert result > 0


def test_count_input_tokens_falls_back_to_local_estimate_on_error():
    client = FakeLLMClient(count_tokens_exception=RuntimeError("boom"))

    result = count_input_tokens(
        client,
        model_id="fake-model",
        system="abc",
        messages=[{"role": "user", "content": "你好"}],
        tools=[],
    )

    assert result > 0
