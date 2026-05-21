from mybot.compaction.micro import micro_compact
from mybot.llm.adapter import ToolUseBlock


def test_micro_compact_replaces_older_tool_results():
    messages = [
        {"role": "assistant", "content": [ToolUseBlock(id="tool-1", name="read_file", input={})]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "tool-1", "content": "very long result"}]},
        {"role": "assistant", "content": [ToolUseBlock(id="tool-2", name="grep", input={})]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "tool-2", "content": "recent result"}]},
    ]

    micro_compact(messages, keep_recent=1, min_replace_len=5, max_content_chars=0)

    assert messages[1]["content"][0]["content"] == "[Previous: used read_file]"
    assert messages[3]["content"][0]["content"] == "recent result"


def test_micro_compact_truncates_recent_tool_result():
    messages = [
        {"role": "assistant", "content": [ToolUseBlock(id="tool-1", name="bash", input={})]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "tool-1", "content": "abcdefghij"}]},
    ]

    micro_compact(messages, keep_recent=1, min_replace_len=5, max_content_chars=5)

    assert messages[1]["content"][0]["content"].startswith("abcde")
    assert "truncated, original 10 chars, tool: bash" in messages[1]["content"][0]["content"]


def test_micro_compact_preserves_tool_names_from_serialized_dicts():
    messages = [
        {"role": "assistant", "content": [{"type": "tool_use", "id": "tool-1", "name": "read_file", "input": {}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "tool-1", "content": "very long result"}]},
        {"role": "assistant", "content": [{"type": "tool_use", "id": "tool-2", "name": "grep", "input": {}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "tool-2", "content": "recent result"}]},
    ]

    micro_compact(messages, keep_recent=1, min_replace_len=5, max_content_chars=0)

    assert messages[1]["content"][0]["content"] == "[Previous: used read_file]"
