from __future__ import annotations

from pathlib import Path

from mybot.llm.adapter import LLMResponse, ToolUseBlock, TokenUsage
from mybot.runtime.agent_tools import _execute_tool_blocks
from mybot.sessions import Session


def _tool_response(tool_id: str, tool_name: str, tool_input: dict) -> LLMResponse:
    return LLMResponse(
        content=[ToolUseBlock(id=tool_id, name=tool_name, input=tool_input)],
        stop_reason="tool_use",
        usage=TokenUsage(),
    )


def test_execute_tool_blocks_cli_approves_bash(monkeypatch, settings, tmp_workdir):
    monkeypatch.setattr("mybot.runtime.agent_tools.Confirm.ask", lambda *args, **kwargs: True)
    session = Session.empty("cli:test")
    response = _tool_response("tool-1", "bash", {"command": "rm -rf build"})

    def bash_handler(**kwargs):
        if kwargs.get("approval_override"):
            return "executed with approval"
        return '{"kind":"bash.authorization_required","command":"rm -rf build","action":"ask","categories":["delete"],"reasons":["recursive delete command detected"],"background":false,"name":null}'

    result = _execute_tool_blocks(
        response=response,
        session=session,
        settings=settings,
        client=None,
        system="",
        tools=[],
        tool_handlers={"bash": bash_handler},
        history_path=Path(tmp_workdir) / "history.md",
        console=object(),
        tool_event_callback=None,
    )

    assert result.stop_agent is False
    assert session.messages[-1]["content"][0]["content"] == "executed with approval"


def test_execute_tool_blocks_cli_rejects_bash(monkeypatch, settings, tmp_workdir):
    monkeypatch.setattr("mybot.runtime.agent_tools.Confirm.ask", lambda *args, **kwargs: False)
    session = Session.empty("cli:test")
    response = _tool_response("tool-1", "bash", {"command": "rm -rf build"})

    def bash_handler(**kwargs):
        return '{"kind":"bash.authorization_required","command":"rm -rf build","action":"ask","categories":["delete"],"reasons":["recursive delete command detected"],"background":false,"name":null}'

    result = _execute_tool_blocks(
        response=response,
        session=session,
        settings=settings,
        client=None,
        system="",
        tools=[],
        tool_handlers={"bash": bash_handler},
        history_path=Path(tmp_workdir) / "history.md",
        console=object(),
        tool_event_callback=None,
    )

    assert result.stop_agent is False
    assert session.messages[-1]["content"][0]["content"] == "User declined bash command execution"
