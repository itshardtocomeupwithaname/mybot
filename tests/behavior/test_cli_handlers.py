from dataclasses import replace
from pathlib import Path

from mybot.cli import commands, session_handlers
from mybot.sessions import Session, SessionInfo, SessionManager

from tests.helpers import FakeLLMClient, text_response


def test_handle_slash_session_new_returns_new_session(tmp_state_dir):
    manager = SessionManager(tmp_state_dir)
    session = Session.empty("current")

    new_session, history = session_handlers._handle_slash_new("/new", manager, session)

    assert new_session.key != "current"
    assert history is new_session.messages
    assert manager.path_for_key("current").exists()


def test_handle_slash_session_digit_uses_picker(monkeypatch, tmp_state_dir):
    manager = SessionManager(tmp_state_dir)
    session = Session.empty("current")
    target = Session.empty("picked")
    monkeypatch.setattr(session_handlers, "_apply_session_pick", lambda manager, session, n: (target, target.messages))

    result = session_handlers._handle_slash_session("/session 2", manager, session)

    assert result == (target, target.messages)


def test_handle_slash_compact_success_path(monkeypatch, settings):
    session = Session.empty("chat-1")
    session.messages = [{"role": "user", "content": "x"}, {"role": "assistant", "content": "y"}]
    session.last_consolidated = 0
    monkeypatch.setattr(commands, "_history_path_for_session", lambda settings, session: Path("history.md"))

    def fake_consolidate(session, **kwargs):
        session.last_consolidated = 1
        return True

    monkeypatch.setattr(commands, "consolidate_session", fake_consolidate)

    handled = commands._handle_slash_compact("/compact", session, settings, FakeLLMClient(), [], [])

    assert handled is True
    assert session.last_consolidated == 1


def test_handle_slash_compact_failure_path(monkeypatch, settings):
    session = Session.empty("chat-1")
    monkeypatch.setattr(commands, "_history_path_for_session", lambda settings, session: Path("history.md"))
    monkeypatch.setattr(commands, "consolidate_session", lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("boom")))

    handled = commands._handle_slash_compact("/compact", session, settings, FakeLLMClient(), [], [])

    assert handled is True


def test_handle_slash_compact_ignores_token_threshold(settings):
    settings = replace(settings, token_threshold=300000)
    client = FakeLLMClient(
        responses=[text_response("Messages index range: 0..0\n- summarized")]
    )
    session = Session.empty("chat-1")
    session.messages = [
        {"role": "user", "content": "old"},
        {"role": "assistant", "content": "recent"},
    ]

    handled = commands._handle_slash_compact("/compact", session, settings, client, [], [])

    assert handled is True
    assert session.last_consolidated == 2
    assert client.create_calls
    assert client.count_calls == []


def test_handle_slash_mcp_with_no_manager_returns_true():
    assert commands._handle_slash_mcp("/mcp", None) is True


def test_handle_slash_session_new_is_no_longer_supported(tmp_state_dir):
    manager = SessionManager(tmp_state_dir)
    session = Session.empty("current")

    result = session_handlers._handle_slash_session("/session new", manager, session)

    assert result == (session, session.messages)


def test_handle_slash_help_and_status(settings):
    session = Session.empty("current")

    assert commands._handle_slash_help("/help") is True
    assert commands._handle_slash_status("/status", settings, session) is True


def test_handle_slash_init_creates_file(settings):
    handled = commands._handle_slash_init("/init", settings, client=None, tool_handlers={}, tools=[])

    assert handled is True
    assert (settings.workdir / "AGENTS.md").is_file()


def test_handle_slash_init_uses_spinner_and_skip_notice(settings, capsys):
    handled = commands._handle_slash_init("/init", settings, client=None, tool_handlers={}, tools=[])

    captured = capsys.readouterr()
    assert handled is True
    assert "正在分析项目结构" not in captured.out
    assert "Deep analysis skipped: missing_client" in captured.out


def test_handle_slash_init_updates_existing_file(settings):
    commands._handle_slash_init("/init", settings, client=None, tool_handlers={}, tools=[])
    handled = commands._handle_slash_init("/init", settings, client=None, tool_handlers={}, tools=[])

    assert handled is True


def test_handle_slash_init_ignores_old_commands(settings):
    handled = commands._handle_slash_init("/init-agents", settings, client=None, tool_handlers={}, tools=[])

    assert handled is False
