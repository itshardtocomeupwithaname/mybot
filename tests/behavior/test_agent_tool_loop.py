from mybot.agent import agent_loop
from mybot.session import Session

from tests.helpers import FakeLLMClient, text_response, tool_response


def test_agent_loop_executes_tool_and_finishes_with_text(settings):
    client = FakeLLMClient(
        responses=[
            tool_response("tool-1", "read_file", {"path": "demo.txt"}),
            text_response("final answer"),
        ]
    )
    session = Session.empty("chat-1")
    session.messages.append({"role": "user", "content": "read demo"})
    calls = []

    def read_file_handler(path: str):
        calls.append(path)
        return "demo content"

    agent_loop(
        session,
        settings=settings,
        client=client,
        system="system",
        tool_handlers={"read_file": read_file_handler},
        tools=[{"name": "read_file"}],
        console=None,
        tracker=None,
    )

    assert calls == ["demo.txt"]
    assert session.messages[-2]["role"] == "user"
    assert session.messages[-2]["content"][0]["type"] == "tool_result"
    assert session.messages[-2]["content"][0]["content"] == "demo content"
    assert session.messages[-1]["content"][0]["text"] == "final answer"
