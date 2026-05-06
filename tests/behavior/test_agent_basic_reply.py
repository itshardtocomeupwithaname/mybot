from mybot.runtime.agent import agent_loop
from mybot.sessions import Session

from tests.helpers import FakeLLMClient, text_response
from mybot.llm.adapter import LLMResponse


def test_agent_loop_handles_plain_text_reply(settings):
    client = FakeLLMClient(responses=[text_response("hello from assistant", output_tokens=7)])
    session = Session.empty("chat-1")
    session.messages.append({"role": "user", "content": "hi"})

    agent_loop(
        session,
        settings=settings,
        client=client,
        system="system",
        tool_handlers={},
        tools=[],
        console=None,
        tracker=None,
    )

    assert session.messages[-1]["role"] == "assistant"
    assert session.messages[-1]["content"][0]["text"] == "hello from assistant"


def test_agent_loop_skips_empty_assistant_reply(settings):
    client = FakeLLMClient(responses=[LLMResponse(content=[], stop_reason="end_turn")])
    session = Session.empty("chat-empty")
    session.messages.append({"role": "user", "content": "hi"})

    agent_loop(
        session,
        settings=settings,
        client=client,
        system="system",
        tool_handlers={},
        tools=[],
        console=None,
        tracker=None,
    )

    assert session.messages == [{"role": "user", "content": "hi"}]
