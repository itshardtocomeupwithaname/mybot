from mybot.agent import agent_loop
from mybot.session import Session

from tests.helpers import FakeLLMClient, text_response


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
