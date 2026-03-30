"""使用 Anthropic Messages Count Tokens API 统计输入 token。"""

from __future__ import annotations

from anthropic import Anthropic

import logging
log = logging.getLogger(__name__)

def count_input_tokens(
    client: Anthropic, # Anthropic客户端实例
    *, # 可选参数，用于传递给函数
    model_id: str, # 模型ID
    system: str, # 系统提示词
    messages: list, # 消息队列
    tools: list, # 工具列表
) -> int:
    """
    与下一次 messages.create 使用相同的 model/system/messages/tools 时，
    返回官方统计的 input_tokens（含 system 与 tools 定义开销）。
    """
    # 调用Anthropic的count_tokens接口，统计本次输入所需token数量（包括system和tools部分）
    result = client.messages.count_tokens(
        model=model_id,
        system=system,
        messages=messages,
        tools=tools,
    )
    log.info("input_tokens: %s", result.input_tokens)
    # 返回输入token数量
    return result.input_tokens
