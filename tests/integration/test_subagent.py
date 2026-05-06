from mybot.runtime.subagent import SubagentManager

from tests.helpers import FakeLLMClient, text_response, tool_response


def test_subagent_runs_tool_and_returns_summary(settings):
    client = FakeLLMClient(
        responses=[
            tool_response("tool-1", "grep", {"pattern": "foo"}),
            text_response("Found matches in src/app.py"),
        ]
    )
    tool_calls = []

    def grep_handler(pattern: str):
        tool_calls.append(pattern)
        return "src/app.py:10: foo"

    subagent = SubagentManager(
        settings=settings,
        client=client,
        child_tools=[{"name": "grep"}],
        child_handlers={"grep": grep_handler},
    )

    result = subagent.run("Find foo")

    assert result == "Found matches in src/app.py"
    assert tool_calls == ["foo"]
    assert len(client.create_calls) == 2
    second_messages = client.create_calls[1]["messages"]
    assert second_messages[-1]["role"] == "user"
    assert second_messages[-1]["content"][0]["type"] == "tool_result"
    assert second_messages[-1]["content"][0]["content"] == "src/app.py:10: foo"


def test_subagent_recovers_from_tool_failure_and_returns_final_summary(settings):
    client = FakeLLMClient(
        responses=[
            tool_response("tool-1", "bash", {"command": "boom"}),
            text_response("Could not run command, reported error to parent"),
        ]
    )

    def failing_handler(command: str):
        raise RuntimeError(f"bad command: {command}")

    subagent = SubagentManager(
        settings=settings,
        client=client,
        child_tools=[{"name": "bash"}],
        child_handlers={"bash": failing_handler},
    )

    result = subagent.run("Run something")

    assert result == "Could not run command, reported error to parent"
    second_messages = client.create_calls[1]["messages"]
    assert second_messages[-1]["role"] == "user"
    assert "Error: bad command: boom" in second_messages[-1]["content"][0]["content"]


def test_subagent_returns_unknown_tool_error_when_handler_missing(settings):
    client = FakeLLMClient(
        responses=[
            tool_response("tool-1", "missing_tool", {}),
            text_response("Unknown tool was surfaced"),
        ]
    )

    subagent = SubagentManager(
        settings=settings,
        client=client,
        child_tools=[{"name": "missing_tool"}],
        child_handlers={},
    )

    result = subagent.run("Call missing tool")

    assert result == "Unknown tool was surfaced"
    second_messages = client.create_calls[1]["messages"]
    assert second_messages[-1]["role"] == "user"
    assert second_messages[-1]["content"][0]["content"] == "Unknown tool: missing_tool"
