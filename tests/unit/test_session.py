from pathlib import Path

from mybot.sessions import SessionManager


def test_session_manager_save_and_reload(tmp_state_dir: Path):
    manager = SessionManager(tmp_state_dir)
    session = manager.get_or_create("chat-1")
    session.messages.append({"role": "user", "content": "hello"})
    session.messages.append({"role": "assistant", "content": "world"})

    manager.save(session)
    reloaded = manager.load_fresh("chat-1")

    assert [msg["content"] for msg in reloaded.messages] == ["hello", "world"]


def test_session_manager_preserves_reasoning_content(tmp_state_dir: Path):
    manager = SessionManager(tmp_state_dir)
    session = manager.get_or_create("chat-reasoning")
    session.messages.append({"role": "user", "content": "hello"})
    session.messages.append(
        {
            "role": "assistant",
            "content": [{"type": "text", "text": "world"}],
            "reasoning_content": "thinking...",
        }
    )

    manager.save(session)
    reloaded = manager.load_fresh("chat-reasoning")

    assert reloaded.messages[1]["reasoning_content"] == "thinking..."
    assert "reasoning_content" in manager.path_for_key("chat-reasoning").read_text(encoding="utf-8")


def test_session_manager_preserves_empty_reasoning_content(tmp_state_dir: Path):
    manager = SessionManager(tmp_state_dir)
    session = manager.get_or_create("chat-empty-reasoning")
    session.messages.append(
        {
            "role": "assistant",
            "content": [{"type": "tool_use", "id": "call-1", "name": "list_tools", "input": {}}],
            "reasoning_content": "",
        }
    )

    manager.save(session)
    reloaded = manager.load_fresh("chat-empty-reasoning")

    assert reloaded.messages[0]["reasoning_content"] == ""
    assert '"reasoning_content": ""' in manager.path_for_key("chat-empty-reasoning").read_text(encoding="utf-8")


def test_session_manager_delete_removes_session_and_history(tmp_state_dir: Path):
    manager = SessionManager(tmp_state_dir)
    session = manager.get_or_create("chat-2")
    manager.save(session)
    history_path = manager.history_path("chat-2")
    history_path.parent.mkdir(parents=True, exist_ok=True)
    history_path.write_text("history", encoding="utf-8")

    deleted = manager.delete("chat-2")

    assert deleted is True
    assert not manager.path_for_key("chat-2").exists()
    assert not history_path.exists()
