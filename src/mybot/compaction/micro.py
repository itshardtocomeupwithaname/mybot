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
) -> list:
    # 收集所有 user 类型消息中，content 为列表，且其中包含 type 为 "tool_result" 的部分
    tool_results: list[tuple[int, int, dict]] = []
    for msg_idx, msg in enumerate(messages):
        # 检查消息是否为 user 类型，且 content 为列表
        if msg["role"] == "user" and isinstance(msg.get("content"), list):
            for part_idx, part in enumerate(msg["content"]):
                # 检查每个块是否为工具调用类型
                if isinstance(part, dict) and part.get("type") == "tool_result":
                    # 如果符合条件，则添加到 tool_results 列表中
                    tool_results.append((msg_idx, part_idx, part))

    # 如果 tool_result 数量未超过保留上限，则无需压缩
    if len(tool_results) <= keep_recent:
        return messages

    # 构建工具调用 id 到工具名的映射表：用于之后显示用于哪个工具的占位符
    tool_name_map: dict[str, str] = {}
    for msg in messages:
        if msg["role"] == "assistant":
            content = msg.get("content", [])
            if isinstance(content, list):
                for block in content:
                    # 检查每个块是否为工具调用类型
                    if hasattr(block, "type") and block.type == "tool_use":
                        tool_name_map[block.id] = block.name

    # 需要清理（压缩）的 tool_result，只保留最近 keep_recent 条，较旧的进行替换
    to_clear = tool_results[:-keep_recent]
    for _, _, result in to_clear:
        text = result.get("content")
        # 仅当内容为字符串且长度超过 min_replace_len 时才被替换为占位符
        if isinstance(text, str) and len(text) > min_replace_len:
            tool_id = result.get("tool_use_id", "")
            tool_name = tool_name_map.get(tool_id, "unknown")
            # 用占位符文本替换原有内容，提示之前使用了哪个工具
            result["content"] = f"[Previous: used {tool_name}]"
    # 原地修改 messages 列表，返回修改后的消息队列
    return messages
