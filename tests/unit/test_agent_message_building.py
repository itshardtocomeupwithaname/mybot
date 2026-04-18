from mybot.agent import build_api_messages
from mybot.session import METADATA_CONSOLIDATED_PREFIX, Session


def test_build_api_messages_without_consolidated_prefix_returns_tail_only():
    session = Session.empty("chat-1")
    session.messages = [{"role": "user", "content": "hello"}]

    result = build_api_messages(session)

    assert result == [{"role": "user", "content": "hello"}]


def test_build_api_messages_with_consolidated_prefix_inserts_bridge():
    session = Session.empty("chat-2")
    session.messages = [
        {"role": "user", "content": "old"},
        {"role": "assistant", "content": "old reply"},
        {"role": "user", "content": "new"},
    ]
    session.last_consolidated = 2
    session.metadata[METADATA_CONSOLIDATED_PREFIX] = "summary text"

    result = build_api_messages(session)

    assert result[0] == {"role": "user", "content": "summary text"}
    assert result[1]["role"] == "assistant"
    assert "recent conversation" in result[1]["content"]
    assert result[2] == {"role": "user", "content": "new"}
