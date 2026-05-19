from copy import deepcopy

from mybot.llm.model_ref import ModelRef
from mybot.runtime.agent_context import _history_path_for_session, normalize_messages_for_target
from mybot.sessions import METADATA_CONSOLIDATED_PREFIX, Session
from mybot.runtime.agent_context import build_api_messages


def _model(profile: str, api_type: str = "openai", model_id: str = "m") -> dict[str, str]:
    return {"profile": profile, "api_type": api_type, "model_id": model_id}


def test_cross_model_keeps_only_common_fields():
    msg = {
        "role": "assistant",
        "content": [
            {"type": "text", "text": "hello", "provider_metadata": {"x": 1}},
            {"type": "tool_use", "id": "t1", "name": "read", "input": {"path": "a.py"}, "extra": True},
        ],
        "model": _model("a"),
        "reasoning_content": "think",
        "provider_metadata": {"openai": {"x": 1}},
    }

    normalized = normalize_messages_for_target([msg], target=ModelRef("b", "anthropic", "m"))

    assert normalized == [
        {
            "role": "user",
            "content": "hello\nPrevious model a/m used tool `read` with input {'path': 'a.py'}.",
        }
    ]


def test_same_model_restores_reasoning_content_for_any_api_type():
    msg = {
        "role": "assistant",
        "content": [{"type": "text", "text": "hello"}],
        "model": _model("xiaomi-anthropic", "anthropic", "mimo-v2.5-pro"),
        "provider_metadata": {"xiaomi-anthropic": {"reasoning_content": "thinking", "thinking": "step1", "signature": "sig"}},
    }

    normalized = normalize_messages_for_target(
        [msg],
        target=ModelRef("xiaomi-anthropic", "anthropic", "mimo-v2.5-pro"),
    )

    assert normalized[0]["content"][0] == {"type": "thinking", "thinking": "step1", "signature": "sig"}
    assert normalized[0]["content"][1] == {"type": "text", "text": "hello"}


def test_legacy_message_does_not_restore_reasoning_content():
    msg = {
        "role": "assistant",
        "content": [{"type": "text", "text": "hello"}],
        "provider_metadata": {"p": {"reasoning_content": "thinking"}},
    }

    normalized = normalize_messages_for_target([msg], target=ModelRef("p", "openai", "m"))

    assert "reasoning_content" not in normalized[0]


def test_normalization_does_not_mutate_original_message():
    msg = {
        "role": "assistant",
        "content": [{"type": "text", "text": "hello", "provider_metadata": {"x": 1}}],
        "model": _model("a"),
        "reasoning_content": "thinking",
    }
    original = deepcopy(msg)

    normalize_messages_for_target([msg], target=ModelRef("b", "openai", "m"))

    assert msg == original


def test_build_api_messages_normalizes_tail_and_prefix():
    session = Session.empty("s")
    session.metadata[METADATA_CONSOLIDATED_PREFIX] = "summary"
    session.last_consolidated = 1
    session.messages = [
        {"role": "user", "content": "old", "model": _model("a")},
        {
            "role": "assistant",
            "content": [{"type": "text", "text": "new", "unknown": 1}],
            "model": _model("b", "anthropic", "m"),
            "provider_metadata": {"b": {"reasoning_content": "keep", "thinking": "step", "signature": ""}},
        },
    ]

    messages = build_api_messages(session, target=ModelRef("b", "anthropic", "m"))

    assert messages == [
        {"role": "user", "content": "summary"},
        {"role": "assistant", "content": "Understood. The messages after this are the recent conversation, preserved verbatim."},
        {"role": "assistant", "content": [{"type": "thinking", "thinking": "step", "signature": ""}, {"type": "text", "text": "new"}]},
    ]


def test_cross_provider_tool_result_is_downgraded_to_text():
    msg = {
        "role": "user",
        "content": [{"type": "tool_result", "tool_use_id": "call-1", "content": "line1\nline2"}],
        "model": _model("gpt", "openai", "gpt-5.5"),
    }

    normalized = normalize_messages_for_target([msg], target=ModelRef("xiaomi-anthropic", "anthropic", "mimo-v2.5-pro"))

    assert normalized == [
        {
            "role": "user",
            "content": "Previous tool result from gpt/gpt-5.5: line1\nline2",
        }
    ]


def test_history_path_uses_state_dir(settings):
    session = Session.empty("chat:1")

    path = _history_path_for_session(settings, session)

    assert path == (settings.state_dir / "history" / "chat_1.md").resolve()
    assert settings.workdir not in path.parents
