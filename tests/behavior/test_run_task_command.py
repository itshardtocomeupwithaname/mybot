from __future__ import annotations

from pathlib import Path

import pytest

from mybot.cli import commands
from tests.helpers import FakeLLMClient, text_response, tool_response


def test_read_task_prompt_rejects_multiple_sources(tmp_path: Path):
    prompt_file = tmp_path / "task.txt"
    prompt_file.write_text("from file", encoding="utf-8")

    with pytest.raises(RuntimeError, match="cannot be used together"):
        commands._read_task_prompt("inline", prompt_file)


def test_read_task_prompt_requires_source():
    with pytest.raises(RuntimeError, match="Either --prompt or --prompt-file"):
        commands._read_task_prompt(None, None)


def test_run_headless_task_returns_structured_result(monkeypatch, settings, tmp_path: Path):
    fake_client = FakeLLMClient([text_response("done", input_tokens=11, output_tokens=7)])
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text("{}", encoding="utf-8")

    monkeypatch.setattr(commands, "load_settings", lambda _path: settings)
    monkeypatch.setattr(commands, "create_llm_client", lambda _settings: fake_client)
    monkeypatch.setattr(commands, "build_tool_registry", lambda _settings, _client, mcp_manager=None: ({}, []))
    monkeypatch.setattr(commands, "sync_steering_templates", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(commands, "sync_bundled_into_user_skills", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(commands, "setup_logging", lambda *_args, **_kwargs: None)

    result = commands._run_headless_task(
        cfg_path=cfg_path,
        workdir=None,
        prompt="fix the bug",
        strategy="build-only",
        max_requests=3,
        approval_policy="risk_aware_auto",
        enable_subagent=False,
        enable_compaction=True,
        enable_mcp=False,
        enable_desktop_tools=False,
    )

    assert result["status"] == "success"
    assert result["strategy"] == "build-only"
    assert result["final_answer"] == "done"
    assert result["error"] is None
    assert result["request_count"] == 1
    assert result["input_tokens"] == 11
    assert result["output_tokens"] == 7
    assert result["session_id"].startswith("bench-")
    assert result["phase_summary"] == {
        "plan_generated": False,
        "plan_auto_approved": False,
        "subagent_enabled": False,
        "compaction_enabled": True,
    }
    assert fake_client.stream_calls[0]["messages"][0]["content"] == "fix the bug"


def test_run_headless_task_rejects_unimplemented_strategy(settings, tmp_path: Path):
    with pytest.raises(RuntimeError, match="Only build-only"):
        commands._run_headless_task(
            cfg_path=tmp_path / "config.json",
            workdir=None,
            prompt="fix the bug",
            strategy="plan-then-build",
            max_requests=None,
            approval_policy="risk_aware_auto",
            enable_subagent=True,
            enable_compaction=True,
            enable_mcp=False,
            enable_desktop_tools=False,
        )


def test_run_headless_task_preserves_diagnostics_on_request_limit(monkeypatch, settings, tmp_path: Path):
    fake_client = FakeLLMClient(
        [
            tool_response("tool-1", "bash", {"command": "echo still working"}),
        ]
    )
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text("{}", encoding="utf-8")

    monkeypatch.setattr(commands, "load_settings", lambda _path: settings)
    monkeypatch.setattr(commands, "create_llm_client", lambda _settings: fake_client)
    monkeypatch.setattr(commands, "build_tool_registry", lambda _settings, _client, mcp_manager=None: ({}, []))
    monkeypatch.setattr(commands, "sync_steering_templates", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(commands, "sync_bundled_into_user_skills", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(commands, "setup_logging", lambda *_args, **_kwargs: None)

    result = commands._run_headless_task(
        cfg_path=cfg_path,
        workdir=None,
        prompt="fix the bug",
        strategy="build-only",
        max_requests=1,
        approval_policy="risk_aware_auto",
        enable_subagent=False,
        enable_compaction=True,
        enable_mcp=False,
        enable_desktop_tools=False,
    )

    assert result["status"] == "error"
    assert result["error"] == "RuntimeError: agent request limit reached (1)"
    assert result["final_answer"] == ""
    assert result["request_count"] == 1
    assert result["input_tokens"] is None
    assert result["output_tokens"] is None
    assert result["session_id"].startswith("bench-")
    assert result["history_path"]


def test_filter_tools_can_disable_subagent_and_desktop_tools():
    handlers = {
        "bash": lambda **_kwargs: "ok",
        "run_subagent": lambda **_kwargs: "ok",
        "click": lambda **_kwargs: "ok",
    }
    tools = [{"name": "bash"}, {"name": "run_subagent"}, {"name": "click"}]

    filtered_handlers, filtered_tools = commands._filter_tools(
        handlers,
        tools,
        enable_subagent=False,
        enable_desktop_tools=False,
    )

    assert set(filtered_handlers) == {"bash"}
    assert filtered_tools == [{"name": "bash"}]


def test_bash_approval_policy_strict_rejects_risky_command():
    handlers = {"bash": lambda **kwargs: f"ran: {kwargs['command']}"}

    commands._apply_bash_approval_policy(handlers, "strict")

    output = handlers["bash"](command="Remove-Item -Recurse -Force .\\build")

    assert output.startswith("Error: Command rejected by strict approval policy")


def test_bash_approval_policy_risk_aware_auto_overrides_ask_risk():
    seen = {}

    def handler(**kwargs):
        seen.update(kwargs)
        return "ran"

    handlers = {"bash": handler}

    commands._apply_bash_approval_policy(handlers, "risk_aware_auto")

    output = handlers["bash"](command="Remove-Item -Recurse -Force .\\build")

    assert output == "ran"
    assert seen["approval_override"] is True
