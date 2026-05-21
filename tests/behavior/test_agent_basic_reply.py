from mybot.runtime.agent import agent_loop
from mybot.sessions import Session

from tests.helpers import FakeLLMClient, text_response, tool_response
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
    client = FakeLLMClient(
        responses=[
            LLMResponse(content=[], stop_reason="end_turn"),
            text_response("reply after retry", output_tokens=5),
        ]
    )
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

    assert session.messages[-1]["role"] == "assistant"
    assert session.messages[-1]["content"][0]["text"] == "reply after retry"


def test_agent_loop_raises_after_repeated_empty_assistant_reply(settings):
    client = FakeLLMClient(
        responses=[
            LLMResponse(content=[], stop_reason="end_turn"),
            LLMResponse(content=[], stop_reason="end_turn"),
        ]
    )
    session = Session.empty("chat-empty-fail")
    session.messages.append({"role": "user", "content": "hi"})

    try:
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
        assert False, "expected empty assistant response error"
    except RuntimeError as exc:
        assert str(exc) == "provider returned empty assistant response"

    assert session.messages == [{"role": "user", "content": "hi"}]


def test_agent_loop_removes_tool_use_when_tool_execution_is_interrupted(settings):
    client = FakeLLMClient(responses=[tool_response("call-1", "boom", {})])
    session = Session.empty("chat-interrupted-tool")
    session.messages.append({"role": "user", "content": "hi"})

    def interrupted_tool():
        raise KeyboardInterrupt()

    try:
        agent_loop(
            session,
            settings=settings,
            client=client,
            system="system",
            tool_handlers={"boom": interrupted_tool},
            tools=[],
            console=None,
            tracker=None,
        )
        assert False, "expected KeyboardInterrupt"
    except KeyboardInterrupt:
        pass

    assert session.messages == [{"role": "user", "content": "hi"}]
