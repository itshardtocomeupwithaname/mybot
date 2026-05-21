"""
Layer 1: replace older tool_result text with placeholders.

The harness attaches tool outputs as dict blocks (type tool_result) on the next
user message after an assistant tool_use turn; scan user list content for those dicts.

第1层：用占位符替换较早的工具结果文本。

此流程会在 assistant 工具调用（tool_use）后的一条 user 消息的 content 列表中，
扫描所有 type 为 tool_result 的 dict 块（即工具输出结果）。
"""

from __future__ import annotations


def micro_compact(
    messages: list,
    *,
    keep_recent: int,
    min_replace_len: int,
    max_content_chars: int = 0,
) -> list:
    tool_results: list[tuple[int, int, dict]] = []
    for msg_idx, msg in enumerate(messages):
        if msg["role"] == "user" and isinstance(msg.get("content"), list):
            for part_idx, part in enumerate(msg["content"]):
                if isinstance(part, dict) and part.get("type") == "tool_result":
                    tool_results.append((msg_idx, part_idx, part))

    if len(tool_results) <= keep_recent and max_content_chars <= 0:
        return messages

    tool_name_map: dict[str, str] = {}
    for msg in messages:
        if msg["role"] == "assistant":
            content = msg.get("content", [])
            if isinstance(content, list):
                for block in content:
                    if isinstance(block, dict):
                        if block.get("type") == "tool_use":
                            tool_name_map[str(block.get("id") or "")] = str(block.get("name") or "unknown")
                    elif hasattr(block, "type") and block.type == "tool_use":
                        tool_name_map[block.id] = block.name

    # 旧 tool_result：替换为占位符
    if len(tool_results) > keep_recent:
        to_clear = tool_results[:-keep_recent]
        for _, _, result in to_clear:
            text = result.get("content")
            tool_id = result.get("tool_use_id", "")
            tool_name = tool_name_map.get(tool_id, "unknown")
            if isinstance(text, str) and len(text) > min_replace_len:
                result["content"] = f"[Previous: used {tool_name}]"
            elif isinstance(text, list):
                result["content"] = f"[Previous: used {tool_name}]"

    # 近期 tool_result：若内容超过 max_content_chars 也截断
    if max_content_chars > 0:
        recent_start = max(0, len(tool_results) - keep_recent)
        for _, _, result in tool_results[recent_start:]:
            text = result.get("content")
            if isinstance(text, str) and len(text) > max_content_chars:
                tool_id = result.get("tool_use_id", "")
                tool_name = tool_name_map.get(tool_id, "unknown")
                result["content"] = (
                    text[:max_content_chars]
                    + f"\n...[truncated, original {len(text)} chars, tool: {tool_name}]"
                )
            elif isinstance(text, list):
                tool_id = result.get("tool_use_id", "")
                tool_name = tool_name_map.get(tool_id, "unknown")
                result["content"] = f"[Large output replaced: {tool_name}]"

    return messages
