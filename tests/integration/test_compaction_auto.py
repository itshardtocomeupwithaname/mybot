from pathlib import Path

from mybot.compaction.auto import consolidate_session
from mybot.sessions import METADATA_CONSOLIDATED_PREFIX, Session

from tests.helpers import FakeLLMClient, text_response


def test_consolidate_session_writes_history_and_updates_prefix(tmp_path: Path):
    client = FakeLLMClient(
        responses=[
            text_response(
                "Messages index range: 0..1\n- Did work\n- Preserved context"
            )
        ]
    )
    session = Session.empty("chat-1")
    session.messages = [
        {"role": "user", "content": "first"},
        {"role": "assistant", "content": "second"},
        {"role": "user", "content": "recent"},
    ]
    history_path = tmp_path / "history" / "chat-1.md"

    did = consolidate_session(
        session,
        client=client,
        model_id="fake-model",
        history_path=history_path,
        max_chars=5000,
        tail_messages=1,
        prefix_max_chars=8000,
    )

    assert did is True
    assert session.last_consolidated == 2
    assert history_path.exists()
    history_text = history_path.read_text(encoding="utf-8")
    assert "# Consolidated session history" in history_text
    assert "messages_abs_0_1" in history_text
    assert "Messages index range: 0..1" in history_text
    prefix = session.metadata[METADATA_CONSOLIDATED_PREFIX]
    assert "### messages 0..1" in prefix
    assert str(history_path.resolve()) in prefix


def test_consolidate_session_returns_false_when_window_is_empty(tmp_path: Path):
    client = FakeLLMClient(responses=[])
    session = Session.empty("chat-2")
    session.messages = [{"role": "user", "content": "only one"}]
    session.last_consolidated = len(session.messages)
    history_path = tmp_path / "history" / "chat-2.md"

    did = consolidate_session(
        session,
        client=client,
        model_id="fake-model",
        history_path=history_path,
        max_chars=5000,
        tail_messages=1,
    )

    assert did is False
    assert not history_path.exists()


def test_consolidate_session_truncates_prefix_to_limit(tmp_path: Path):
    client = FakeLLMClient(
        responses=[text_response("Messages index range: 0..1\nsummary block")]
    )
    session = Session.empty("chat-3")
    session.messages = [
        {"role": "user", "content": "first"},
        {"role": "assistant", "content": "second"},
        {"role": "user", "content": "recent"},
    ]
    session.metadata[METADATA_CONSOLIDATED_PREFIX] = "x" * 200
    history_path = tmp_path / "history" / "chat-3.md"

    consolidate_session(
        session,
        client=client,
        model_id="fake-model",
        history_path=history_path,
        max_chars=5000,
        tail_messages=1,
        prefix_max_chars=80,
    )

    assert len(session.metadata[METADATA_CONSOLIDATED_PREFIX]) == 80
