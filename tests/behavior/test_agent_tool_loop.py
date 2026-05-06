from io import StringIO

from rich.console import Console

from mybot.runtime.agent import agent_loop
from mybot.llm.adapter import LLMResponse, TextBlock, TokenUsage, ToolUseBlock
from mybot.sessions import Session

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


def test_agent_loop_separates_streamed_text_from_tool_ui(settings):
    client = FakeLLMClient(
        responses=[
            LLMResponse(
                content=[
                    TextBlock(text="checking"),
                    ToolUseBlock(id="tool-1", name="bash", input={"command": "boom"}),
                ],
                stop_reason="tool_use",
                usage=TokenUsage(),
            ),
            text_response("handled"),
        ]
    )
    session = Session.empty("chat-1")
    session.messages.append({"role": "user", "content": "run command"})
    output = StringIO()
    console = Console(file=output, force_terminal=False, color_system=None, width=120)

    def failing_handler(command: str):
        return f"Error: cannot run {command}"

    agent_loop(
        session,
        settings=settings,
        client=client,
        system="system",
        tool_handlers={"bash": failing_handler},
        tools=[{"name": "bash"}],
        console=console,
        tracker=None,
    )

    rendered = output.getvalue()
    assert "checking\n[tool] bash (running)" in rendered
    assert "[tool] bash (error)" in rendered
    assert "error: Error: cannot run boom" in rendered
