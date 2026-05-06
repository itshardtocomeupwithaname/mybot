from mybot.runtime.agent import agent_loop
from mybot.sessions import Session

from tests.helpers import FakeLLMClient, text_response, tool_response


def test_agent_loop_recovers_from_tool_failure(settings):
    client = FakeLLMClient(
        responses=[
            tool_response("tool-1", "bash", {"command": "boom"}),
            text_response("handled error"),
        ]
    )
    session = Session.empty("chat-1")
    session.messages.append({"role": "user", "content": "run command"})

    def failing_handler(command: str):
        raise RuntimeError(f"cannot run {command}")

    agent_loop(
        session,
        settings=settings,
        client=client,
        system="system",
        tool_handlers={"bash": failing_handler},
        tools=[{"name": "bash"}],
        console=None,
        tracker=None,
    )

    assert session.messages[-2]["content"][0]["type"] == "tool_result"
    assert "Error: cannot run boom" in session.messages[-2]["content"][0]["content"]
    assert session.messages[-1]["content"][0]["text"] == "handled error"
