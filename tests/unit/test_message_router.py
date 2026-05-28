from __future__ import annotations

import json
from dataclasses import replace

from mybot.app import config
from mybot.runtime.bash_approval import PENDING_BASH_APPROVAL_KEY
from mybot.runtime.file_approval import PENDING_FILE_READ_APPROVAL_KEY
from mybot.runtime.agent import ToolEvent
from mybot.runtime.message_router import (
    MessageRouter,
    extract_last_assistant_text,
    extract_remote_slash_command,
    make_session_key,
)
from mybot.sessions import Session, SessionManager
from mybot.transports.base import IncomingMessage, ReplyPayload


def test_make_session_key_uses_private_sender_id():
    incoming = IncomingMessage(
        transport="qq",
        conversation_id="conv-1",
        sender_id="user-1",
        text="hello",
        is_group=False,
    )

    assert make_session_key(incoming) == "qq:private:user-1"


def test_make_session_key_uses_group_conversation_id():
    incoming = IncomingMessage(
        transport="qq",
        conversation_id="conv-9",
        sender_id="user-1",
        text="hello",
        is_group=True,
        mentioned=True,
    )

    assert make_session_key(incoming) == "qq:group:conv-9"


def test_extract_remote_slash_command_normalizes_mobile_text():
    assert extract_remote_slash_command("/status") == "/status"
    assert extract_remote_slash_command("/status ") == "/status"
    assert extract_remote_slash_command("／status") == "/status"
    assert extract_remote_slash_command("/status\u200b") == "/status"
    assert extract_remote_slash_command("\u200b/status") == "/status"
    assert extract_remote_slash_command("/status\r\n") == "/status"
    assert extract_remote_slash_command("/status extra") == "/status"
    assert extract_remote_slash_command("/HELP") == "/help"
    assert extract_remote_slash_command("/model") == "/model"
    assert extract_remote_slash_command("/model 2") == "/model"
    assert extract_remote_slash_command("/init") == "/init"
    assert extract_remote_slash_command("/init-agents") is None
    assert extract_remote_slash_command("/refresh-agents") is None
    assert extract_remote_slash_command("帮我解释 /status") is None
    assert extract_remote_slash_command("status") is None
    assert extract_remote_slash_command("/unknown") is None


def _write_model_config(path, *, active="claude") -> None:
    path.write_text(
        json.dumps(
            {
                **config.default_config_data(),
                "active_model": active,
                "models": {
                    "claude": {
                        "api_type": "anthropic",
                        "model_id": "claude",
                        "api_key": "secret-a",
                        "base_url": None,
                    },
                    "gpt": {
                        "api_type": "openai",
                        "model_id": "gpt-4o-mini",
                        "api_key": "secret-b",
                        "base_url": "https://example.test/v1",
                    },
                },
            }
        ),
        encoding="utf-8",
    )


def test_router_rejects_unauthorized_user(settings, tmp_state_dir):
    router = MessageRouter(
        settings=settings,
        client=None,
        session_manager=SessionManager(tmp_state_dir),
        tool_handlers={},
        tools=[],
        allowed_users={"allowed-user"},
    )

    decision = router.inspect(
        IncomingMessage(
            transport="qq",
            conversation_id="conv-1",
            sender_id="blocked-user",
            text="hello",
        )
    )

    assert decision.accepted is False
    assert decision.reply_text == "\u672a\u6388\u6743\u8bbf\u95ee\u3002"


def test_router_discovery_mode_replies_with_sender_id(settings, tmp_state_dir):
    router = MessageRouter(
        settings=settings,
        client=None,
        session_manager=SessionManager(tmp_state_dir),
        tool_handlers={},
        tools=[],
        allowed_users=set(),
        allow_user_discovery=True,
    )

    decision = router.inspect(
        IncomingMessage(
            transport="qq",
            conversation_id="openid-1",
            sender_id="openid-1",
            text="hello",
        )
    )

    assert decision.accepted is False
    assert "openid-1" in (decision.reply_text or "")
    assert "allowed_users" in (decision.reply_text or "")


def test_router_ignores_group_message_without_mention_when_required(settings, tmp_state_dir):
    router = MessageRouter(
        settings=settings,
        client=None,
        session_manager=SessionManager(tmp_state_dir),
        tool_handlers={},
        tools=[],
        allowed_users={"user-1"},
        require_at=True,
    )

    decision = router.inspect(
        IncomingMessage(
            transport="qq",
            conversation_id="group-1",
            sender_id="user-1",
            text="hello",
            is_group=True,
            mentioned=False,
        )
    )

    assert decision.accepted is False
    assert decision.reply_text is None


def test_router_runs_agent_and_returns_last_assistant_text(settings, tmp_state_dir):
    manager = SessionManager(tmp_state_dir)

    def fake_run_agent(session, **_kwargs):
        session.messages.append(
            {
                "role": "assistant",
                "content": [{"type": "text", "text": "done remotely"}],
            }
        )

    router = MessageRouter(
        settings=settings,
        client=None,
        session_manager=manager,
        tool_handlers={},
        tools=[],
        allowed_users={"user-1"},
        run_agent=fake_run_agent,
    )
    incoming = IncomingMessage(
        transport="qq",
        conversation_id="conv-1",
        sender_id="user-1",
        text="open browser",
    )

    reply = router.handle_message(incoming)
    session = manager.get_or_create("qq:private:user-1")

    assert reply == ReplyPayload(text="done remotely", image_paths=())
    assert session.title == "open browser"
    assert session.messages[0] == {
        "role": "user",
        "content": "open browser",
        "model": {"profile": "default", "api_type": "anthropic", "model_id": "fake-model"},
    }
    assert session.messages[-1]["role"] == "assistant"


def test_router_pending_bash_approval_executes_on_approve(settings, tmp_state_dir):
    manager = SessionManager(tmp_state_dir)
    session = manager.get_or_create("qq:private:user-1")
    session.messages = [
        {
            "role": "assistant",
            "content": [{"type": "tool_use", "id": "tool-1", "name": "bash", "input": {"command": "rm -rf build"}}],
        },
        {
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": "tool-1", "content": "该命令需要你的授权..."}],
        },
        {
            "role": "assistant",
            "content": [{"type": "text", "text": "该命令需要你的授权后才能执行。"}],
        },
    ]
    session.metadata[PENDING_BASH_APPROVAL_KEY] = {
        "command": "rm -rf build",
        "background": False,
        "name": None,
        "categories": ["delete"],
        "reasons": ["recursive delete command detected"],
        "created_at": 1.0,
        "tool_use_id": "tool-1",
        "request_summary": "continue",
    }

    def fake_run_agent(session, **_kwargs):
        session.messages.append(
            {
                "role": "assistant",
                "content": [{"type": "text", "text": "端口已添加，建议继续验证防火墙规则。"}],
            }
        )

    router = MessageRouter(
        settings=settings,
        client=None,
        session_manager=manager,
        tool_handlers={
            "bash": lambda **kwargs: f"approved:{kwargs['command']}:{kwargs.get('approval_override')}"
        },
        tools=[],
        allowed_users={"user-1"},
        run_agent=fake_run_agent,
    )

    reply = router.handle_message(IncomingMessage("qq", "conv-1", "user-1", "批准"))

    session = manager.get_or_create("qq:private:user-1")

    assert reply.text == "端口已添加，建议继续验证防火墙规则。"
    assert PENDING_BASH_APPROVAL_KEY not in session.metadata
    assert session.messages[1]["content"][0]["type"] == "tool_result"
    assert session.messages[1]["content"][0]["tool_use_id"] == "tool-1"
    assert session.messages[1]["content"][0]["content"] == "approved:rm -rf build:True"
    assert session.messages[-2]["content"].startswith("The user approved the pending bash command")
    assert session.messages[-1]["role"] == "assistant"
    assert len(session.messages) == 6


def test_router_pending_bash_approval_openai_tool_pairing_after_approve(settings, tmp_state_dir):
    from mybot.llm.openai_adapter import _anthropic_to_openai_messages

    manager = SessionManager(tmp_state_dir)
    session = manager.get_or_create("qq:private:user-1")
    session.messages = [
        {
            "role": "assistant",
            "content": [{"type": "tool_use", "id": "tool-1", "name": "bash", "input": {"command": "rm -rf build"}}],
        },
        {
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": "tool-1", "content": "该命令需要你的授权..."}],
        },
        {
            "role": "assistant",
            "content": [{"type": "text", "text": "该命令需要你的授权后才能执行。"}],
        },
    ]
    session.metadata[PENDING_BASH_APPROVAL_KEY] = {
        "command": "rm -rf build",
        "background": False,
        "name": None,
        "categories": ["delete"],
        "reasons": ["recursive delete command detected"],
        "created_at": 1.0,
        "tool_use_id": "tool-1",
        "request_summary": "continue",
    }

    router = MessageRouter(
        settings=settings,
        client=None,
        session_manager=manager,
        tool_handlers={
            "bash": lambda **kwargs: "done"
        },
        tools=[],
        allowed_users={"user-1"},
        run_agent=lambda session, **_kwargs: None,
    )

    router.handle_message(IncomingMessage("qq", "conv-1", "user-1", "批准"))

    session = manager.get_or_create("qq:private:user-1")
    oai = _anthropic_to_openai_messages("", session.messages)
    for index, message in enumerate(oai):
        if message["role"] != "tool":
            continue
        previous = oai[index - 1] if index > 0 else None
        assert previous is not None
        assert previous.get("role") == "assistant"
        assert previous.get("tool_calls")


def test_router_pending_bash_approval_rejects_on_cancel(settings, tmp_state_dir):
    manager = SessionManager(tmp_state_dir)
    session = manager.get_or_create("qq:private:user-1")
    session.metadata[PENDING_BASH_APPROVAL_KEY] = {
        "command": "rm -rf build",
        "background": False,
        "name": None,
        "categories": ["delete"],
        "reasons": ["recursive delete command detected"],
        "created_at": 1.0,
        "tool_use_id": "tool-1",
        "request_summary": "continue",
    }
    router = MessageRouter(
        settings=settings,
        client=None,
        session_manager=manager,
        tool_handlers={},
        tools=[],
        allowed_users={"user-1"},
    )

    reply = router.handle_message(IncomingMessage("qq", "conv-1", "user-1", "拒绝"))

    assert reply.text == "已取消执行该 bash 命令。"
    assert PENDING_BASH_APPROVAL_KEY not in manager.get_or_create("qq:private:user-1").metadata


def test_router_pending_bash_approval_requires_explicit_reply(settings, tmp_state_dir):
    manager = SessionManager(tmp_state_dir)
    session = manager.get_or_create("qq:private:user-1")
    session.metadata[PENDING_BASH_APPROVAL_KEY] = {
        "command": "rm -rf build",
        "background": False,
        "name": None,
        "categories": ["delete"],
        "reasons": ["recursive delete command detected"],
        "created_at": 1.0,
        "tool_use_id": "tool-1",
        "request_summary": "continue",
    }
    router = MessageRouter(
        settings=settings,
        client=None,
        session_manager=manager,
        tool_handlers={},
        tools=[],
        allowed_users={"user-1"},
    )

    reply = router.handle_message(IncomingMessage("qq", "conv-1", "user-1", "继续说别的"))

    assert "待审批的 bash 命令" in (reply.text or "")
    assert PENDING_BASH_APPROVAL_KEY in manager.get_or_create("qq:private:user-1").metadata


def test_router_pending_file_read_approval_executes_on_approve(settings, tmp_state_dir):
    manager = SessionManager(tmp_state_dir)
    session = manager.get_or_create("qq:private:user-1")
    session.messages = [
        {
            "role": "assistant",
            "content": [{"type": "tool_use", "id": "tool-1", "name": "read_file", "input": {"path": "C:/tmp/outside.log"}}],
        },
        {
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": "tool-1", "content": "该文件需要授权读取..."}],
        },
        {
            "role": "assistant",
            "content": [{"type": "text", "text": "该文件在工作区之外，需要授权。"}],
        },
    ]
    session.metadata[PENDING_FILE_READ_APPROVAL_KEY] = {
        "path": "C:/tmp/outside.log",
        "workdir": "D:/repo",
        "limit": 5,
        "offset": 2,
        "show_line_numbers": True,
        "tool_use_id": "tool-1",
    }

    def fake_run_agent(session, **_kwargs):
        session.messages.append(
            {
                "role": "assistant",
                "content": [{"type": "text", "text": "日志已读取，服务启动正常。"}],
            }
        )

    router = MessageRouter(
        settings=settings,
        client=None,
        session_manager=manager,
        tool_handlers={
            "read_file": lambda **kwargs: f"approved:{kwargs['path']}:{kwargs.get('approval_override')}:{kwargs.get('offset')}"
        },
        tools=[],
        allowed_users={"user-1"},
        run_agent=fake_run_agent,
    )

    reply = router.handle_message(IncomingMessage("qq", "conv-1", "user-1", "批准"))

    session = manager.get_or_create("qq:private:user-1")

    assert reply.text == "日志已读取，服务启动正常。"
    assert PENDING_FILE_READ_APPROVAL_KEY not in session.metadata
    assert session.messages[1]["content"][0]["type"] == "tool_result"
    assert session.messages[1]["content"][0]["tool_use_id"] == "tool-1"
    assert session.messages[1]["content"][0]["content"] == "approved:C:/tmp/outside.log:True:2"
    assert "outside-workspace file read" in session.messages[-2]["content"]
    assert session.messages[-1]["role"] == "assistant"
    assert len(session.messages) == 6


def test_router_pending_file_read_approval_rejects_on_cancel(settings, tmp_state_dir):
    manager = SessionManager(tmp_state_dir)
    session = manager.get_or_create("qq:private:user-1")
    session.metadata[PENDING_FILE_READ_APPROVAL_KEY] = {
        "path": "C:/tmp/outside.log",
        "workdir": "D:/repo",
        "limit": None,
        "offset": 1,
        "show_line_numbers": True,
        "tool_use_id": "tool-1",
    }
    router = MessageRouter(
        settings=settings,
        client=None,
        session_manager=manager,
        tool_handlers={},
        tools=[],
        allowed_users={"user-1"},
    )

    reply = router.handle_message(IncomingMessage("qq", "conv-1", "user-1", "拒绝"))

    assert reply.text == "已取消读取该文件。"
    assert PENDING_FILE_READ_APPROVAL_KEY not in manager.get_or_create("qq:private:user-1").metadata


def test_router_pending_file_read_approval_requires_explicit_reply(settings, tmp_state_dir):
    manager = SessionManager(tmp_state_dir)
    session = manager.get_or_create("qq:private:user-1")
    session.metadata[PENDING_FILE_READ_APPROVAL_KEY] = {
        "path": "C:/tmp/outside.log",
        "workdir": "D:/repo",
        "limit": None,
        "offset": 1,
        "show_line_numbers": True,
        "tool_use_id": "tool-1",
    }
    router = MessageRouter(
        settings=settings,
        client=None,
        session_manager=manager,
        tool_handlers={},
        tools=[],
        allowed_users={"user-1"},
    )

    reply = router.handle_message(IncomingMessage("qq", "conv-1", "user-1", "继续说别的"))

    assert "待审批的文件读取请求" in (reply.text or "")
    assert PENDING_FILE_READ_APPROVAL_KEY in manager.get_or_create("qq:private:user-1").metadata


def test_router_remote_help_status_and_mcp_commands_do_not_run_agent(settings, tmp_state_dir):
    manager = SessionManager(tmp_state_dir)
    calls = 0

    def fake_run_agent(session, **_kwargs):
        nonlocal calls
        calls += 1

    router = MessageRouter(
        settings=settings,
        client=None,
        session_manager=manager,
        tool_handlers={},
        tools=[],
        mcp_tools=[{"name": "mcp__demo", "description": "demo"}],
        mcp_server_info=[{"name": "srv", "transport": "stdio", "status": "online", "tools": ["mcp__demo"]}],
        allowed_users={"user-1"},
        run_agent=fake_run_agent,
    )

    help_reply = router.handle_immediate_command(IncomingMessage("qq", "conv-1", "user-1", "/help"))
    status_reply = router.handle_immediate_command(IncomingMessage("qq", "conv-1", "user-1", "／status"))
    mcp_reply = router.handle_immediate_command(IncomingMessage("qq", "conv-1", "user-1", "/mcp\u200b"))

    assert "/new" in (help_reply.text or "")
    assert "mybot status" in (status_reply.text or "")
    assert "mcp__demo" in (mcp_reply.text or "")
    assert calls == 0
    assert manager.get_or_create("qq:private:user-1").messages == []


def test_router_remote_model_lists_profiles(settings, tmp_path, tmp_state_dir):
    cfg = tmp_path / "config.json"
    _write_model_config(cfg)
    manager = SessionManager(tmp_state_dir)
    router = MessageRouter(
        settings=settings,
        client=None,
        session_manager=manager,
        tool_handlers={},
        tools=[],
        config_path=cfg,
        allowed_users={"user-1"},
    )

    reply = router.handle_immediate_command(IncomingMessage("qq", "conv-1", "user-1", "/model"))

    assert "模型档案" in (reply.text or "")
    assert "1. [*] claude" in (reply.text or "")
    assert "2. [ ] gpt" in (reply.text or "")


def test_router_remote_model_number_switches_runtime(settings, tmp_path, tmp_state_dir, monkeypatch):
    cfg = tmp_path / "config.json"
    _write_model_config(cfg)
    created = object()
    monkeypatch.setattr("mybot.runtime.message_router.create_llm_client", lambda new_settings: created)
    monkeypatch.setattr(
        "mybot.runtime.message_router.build_tool_registry",
        lambda new_settings, client, mcp_manager=None: ({"x": object()}, [{"name": "x"}]),
    )
    router = MessageRouter(
        settings=replace(
            settings,
            active_model="claude",
            model_id="claude",
            api_type="anthropic",
            stream_output=False,
        ),
        client=None,
        session_manager=SessionManager(tmp_state_dir),
        tool_handlers={},
        tools=[],
        config_path=cfg,
        allowed_users={"user-1"},
    )

    reply = router.handle_immediate_command(IncomingMessage("qq", "conv-1", "user-1", "/model 2"))

    data = json.loads(cfg.read_text(encoding="utf-8"))
    assert data["active_model"] == "gpt"
    assert "当前模型：gpt" in (reply.text or "")
    status = router.handle_immediate_command(IncomingMessage("qq", "conv-1", "user-1", "/status"))
    assert "active_model: gpt" in (status.text or "")
    assert "model: gpt-4o-mini" in (status.text or "")
    assert router._settings.stream_output is False


def test_router_remote_model_name_switches_runtime(settings, tmp_path, tmp_state_dir, monkeypatch):
    cfg = tmp_path / "config.json"
    _write_model_config(cfg)
    monkeypatch.setattr("mybot.runtime.message_router.create_llm_client", lambda new_settings: object())
    monkeypatch.setattr(
        "mybot.runtime.message_router.build_tool_registry",
        lambda new_settings, client, mcp_manager=None: ({}, []),
    )
    router = MessageRouter(
        settings=settings,
        client=None,
        session_manager=SessionManager(tmp_state_dir),
        tool_handlers={},
        tools=[],
        config_path=cfg,
        allowed_users={"user-1"},
    )

    reply = router.handle_immediate_command(IncomingMessage("qq", "conv-1", "user-1", "/model gpt"))

    assert "当前模型：gpt" in (reply.text or "")


def test_router_remote_model_rejects_add_and_unknown(settings, tmp_path, tmp_state_dir):
    cfg = tmp_path / "config.json"
    _write_model_config(cfg)
    router = MessageRouter(
        settings=settings,
        client=None,
        session_manager=SessionManager(tmp_state_dir),
        tool_handlers={},
        tools=[],
        config_path=cfg,
        allowed_users={"user-1"},
    )

    add_reply = router.handle_immediate_command(IncomingMessage("qq", "conv-1", "user-1", "/model add"))
    missing_reply = router.handle_immediate_command(IncomingMessage("qq", "conv-1", "user-1", "/model missing"))

    assert "不支持交互式添加" in (add_reply.text or "")
    assert "模型档案不存在" in (missing_reply.text or "")


def test_router_remote_init_creates_project_file(settings, tmp_state_dir):
    manager = SessionManager(tmp_state_dir)
    router = MessageRouter(
        settings=settings,
        client=None,
        session_manager=manager,
        tool_handlers={},
        tools=[],
        allowed_users={"user-1"},
        run_agent=lambda *args, **kwargs: None,
    )

    reply = router.handle_immediate_command(IncomingMessage("qq", "conv-1", "user-1", "/init"))

    assert "已创建 AGENTS.md" in (reply.text or "")
    assert (settings.workdir / "AGENTS.md").is_file()
    assert "Deep analysis skipped: missing_client" in (reply.text or "")


def test_router_remote_init_updates_project_file(settings, tmp_state_dir):
    manager = SessionManager(tmp_state_dir)
    router = MessageRouter(
        settings=settings,
        client=None,
        session_manager=manager,
        tool_handlers={},
        tools=[],
        allowed_users={"user-1"},
        run_agent=lambda *args, **kwargs: None,
    )
    router.handle_immediate_command(IncomingMessage("qq", "conv-1", "user-1", "/init"))

    reply = router.handle_immediate_command(IncomingMessage("qq", "conv-1", "user-1", "/init"))

    assert "已刷新 AGENTS.md" in (reply.text or "")


def test_router_remote_init_blocks_unmarked_existing_file(settings, tmp_state_dir):
    manager = SessionManager(tmp_state_dir)
    router = MessageRouter(
        settings=settings,
        client=None,
        session_manager=manager,
        tool_handlers={},
        tools=[],
        allowed_users={"user-1"},
        run_agent=lambda *args, **kwargs: None,
    )

    (settings.workdir / "AGENTS.md").write_text("manual only", encoding="utf-8")

    reply = router.handle_immediate_command(IncomingMessage("qq", "conv-1", "user-1", "/init"))

    assert "缺少 AUTO 区块标记" in (reply.text or "")


def test_router_handle_message_keeps_immediate_command_fallback(settings, tmp_state_dir):
    calls = 0

    def fake_run_agent(session, **_kwargs):
        nonlocal calls
        calls += 1

    router = MessageRouter(
        settings=settings,
        client=None,
        session_manager=SessionManager(tmp_state_dir),
        tool_handlers={},
        tools=[],
        allowed_users={"user-1"},
        run_agent=fake_run_agent,
    )

    reply = router.handle_message(IncomingMessage("qq", "conv-1", "user-1", "/status\u200b"))

    assert "mybot status" in (reply.text or "")
    assert calls == 0


def test_router_remote_new_resets_current_session(settings, tmp_state_dir):
    manager = SessionManager(tmp_state_dir)
    key = "qq:private:user-1"
    session = manager.get_or_create(key)
    session.messages.append({"role": "user", "content": "old"})
    session.title = "old title"
    manager.save(session)
    history = manager.history_path(key)
    history.parent.mkdir(parents=True, exist_ok=True)
    history.write_text("old summary", encoding="utf-8")

    router = MessageRouter(
        settings=settings,
        client=None,
        session_manager=manager,
        tool_handlers={},
        tools=[],
        allowed_users={"user-1"},
    )

    reply = router.handle_message(IncomingMessage("qq", "conv-1", "user-1", "/new"))
    reset = manager.get_or_create(key)

    assert "已开启新会话" in (reply.text or "")
    assert reset.messages == []
    assert reset.title == "new session"
    assert not history.exists()


def test_router_sends_tool_progress_replies(settings, tmp_state_dir):
    manager = SessionManager(tmp_state_dir)
    progress: list[ReplyPayload] = []

    def fake_run_agent(session, **kwargs):
        callback = kwargs["tool_event_callback"]
        callback(
            ToolEvent(
                phase="start",
                tool_name="bash",
                tool_input={"command": "pytest", "api_key": "secret"},
            )
        )
        callback(
            ToolEvent(
                phase="finish",
                tool_name="bash",
                tool_input={"command": "pytest"},
                status="success",
                duration_ms=123,
                output="12 passed in 1.23s",
            )
        )
        session.messages.append(
            {"role": "assistant", "content": [{"type": "text", "text": "done"}]}
        )

    router = MessageRouter(
        settings=settings,
        client=None,
        session_manager=manager,
        tool_handlers={},
        tools=[],
        allowed_users={"user-1"},
        run_agent=fake_run_agent,
    )

    reply = router.handle_message(
        IncomingMessage("qq", "conv-1", "user-1", "run tests"),
        progress_reply=progress.append,
    )

    assert reply.text == "done"
    assert progress[0].text == "[tool] bash 正在执行\nargs: command='pytest', api_key=(redacted)"
    assert progress[1].text == "[tool] bash 执行成功 · 123ms\nresult: 12 passed in 1.23s"


def test_router_can_send_only_finish_tool_progress(settings, tmp_state_dir):
    progress: list[ReplyPayload] = []

    def fake_run_agent(session, **kwargs):
        callback = kwargs["tool_event_callback"]
        callback(ToolEvent(phase="start", tool_name="grep", tool_input={"pattern": "TODO"}))
        callback(
            ToolEvent(
                phase="finish",
                tool_name="grep",
                tool_input={"pattern": "TODO"},
                status="error",
                duration_ms=5,
                output="Error: boom",
                error_message="boom",
            )
        )
        session.messages.append(
            {"role": "assistant", "content": [{"type": "text", "text": "done"}]}
        )

    router = MessageRouter(
        settings=settings,
        client=None,
        session_manager=SessionManager(tmp_state_dir),
        tool_handlers={},
        tools=[],
        allowed_users={"user-1"},
        run_agent=fake_run_agent,
        tool_event_mode="finish",
    )

    router.handle_message(
        IncomingMessage("qq", "conv-1", "user-1", "search"),
        progress_reply=progress.append,
    )

    assert [payload.text for payload in progress] == ["[tool] grep 执行失败 · 5ms\nerror: boom"]


def test_router_limits_returned_images_and_appends_notice(settings, tmp_workdir, tmp_state_dir):
    manager = SessionManager(tmp_state_dir)
    screenshot_dir = tmp_workdir
    image_paths = []
    for i in range(3):
        path = screenshot_dir / f"playwright-{i}.png"
        path.write_bytes(str(i).encode())
        image_paths.append(path)

    def fake_run_agent(session, **_kwargs):
        session.messages.append(
            {"role": "assistant", "content": [{"type": "text", "text": "done."}]}
        )
        session.messages.append(
            {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": f"tool-{idx}",
                        "content": f"### Result\n- [Screenshot of full page](./playwright-{idx}.png)\n",
                    }
                    for idx, path in enumerate(image_paths)
                ],
            }
        )

    router = MessageRouter(
        settings=settings,
        client=None,
        session_manager=manager,
        tool_handlers={},
        tools=[],
        allowed_users={"user-1"},
        run_agent=fake_run_agent,
        max_reply_images=2,
    )

    reply = router.handle_message(
        IncomingMessage(
            transport="qq",
            conversation_id="conv-1",
            sender_id="user-1",
            text="take three screenshots",
        )
    )

    assert reply.image_paths == (str(image_paths[0]), str(image_paths[1]))
    assert "3" in (reply.text or "")
    assert "2" in (reply.text or "")


def test_router_extracts_playwright_screenshot_markdown_paths(settings, tmp_workdir, tmp_state_dir):
    manager = SessionManager(tmp_state_dir)
    screenshot = tmp_workdir / "frontend-opened-current.png"
    screenshot.write_bytes(b"png")

    def fake_run_agent(session, **_kwargs):
        session.messages.append(
            {"role": "assistant", "content": [{"type": "text", "text": "done, screenshot taken"}]}
        )
        session.messages.append(
            {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": "tool-1",
                        "content": "### Result\n- [Screenshot of full page](./frontend-opened-current.png)\n",
                    }
                ],
            }
        )

    router = MessageRouter(
        settings=settings,
        client=None,
        session_manager=manager,
        tool_handlers={},
        tools=[],
        allowed_users={"user-1"},
        run_agent=fake_run_agent,
        max_reply_images=2,
    )

    reply = router.handle_message(
        IncomingMessage(
            transport="qq",
            conversation_id="conv-1",
            sender_id="user-1",
            text="take playwright screenshot",
        )
    )

    assert reply.image_paths == (str(screenshot),)


def test_extract_last_assistant_text_falls_back_when_empty():
    session = Session.empty("chat-1")
    session.messages.append({"role": "user", "content": "hi"})

    assert extract_last_assistant_text(session) == "\u5df2\u5b8c\u6210\uff0c\u4f46\u6ca1\u6709\u751f\u6210\u6587\u672c\u56de\u590d\u3002"
