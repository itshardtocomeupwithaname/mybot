"""Isolated sub-agent: fresh message list, non-streaming create, subset tools."""

from __future__ import annotations

import logging
import time
from typing import Any, Callable

from anthropic import Anthropic

from mybot.config import Settings
from mybot.logging_setup import log_tool_event

log = logging.getLogger(__name__)

ToolHandlers = dict[str, Callable[..., str]]


def build_subagent_system(settings: Settings) -> str:
    """
    构建子任务工作者的系统提示词：身份、工作区、工具使用、输出要求、安全要求。
    
    参数:
        settings: 设置对象
    
    返回:
        系统提示词字符串
    """
    workspace = str(settings.workdir.resolve())
    return f"""You are a **sub-task worker** invoked by the main mybot agent. You have a **fresh context**: only this task and tool results below—no access to the parent conversation.

**Workspace (sandbox root):** `{workspace}`
- Paths for file tools, bash cwd, and service cwd are under this directory.

Use tools when needed to inspect the workspace, run commands, manage background services, or look up the web. Work methodically; prefer small, verifiable steps.

**Output for the parent:** When you finish, reply with a **concise summary** the parent agent can use (key findings, paths, commands, errors). Do **not** dump huge raw file contents unless the parent task explicitly requires it. Keep the final message focused and actionable.

**Safety:** Do not exfiltrate secrets; avoid destructive actions unless the task requires them; on Windows/POSIX, respect the host environment (encoding, shell)."""


class SubagentManager:
    """
    子任务工作者管理器：管理子任务工作者的创建、运行和结果处理。
    
    参数:
        settings: 设置对象
        client: Anthropic 客户端
        child_tools: 子任务工具列表
        child_handlers: 子任务工具处理函数
        max_tool_rounds: 最大工具使用轮数
        max_tool_result_chars: 最大工具结果字符数
    """

    def __init__(
        self,
        *,
        settings: Settings, # 设置对象
        client: Anthropic, # Anthropic 客户端
        child_tools: list[dict[str, Any]], # 子任务工具列表
        child_handlers: ToolHandlers, # 子任务工具处理函数
        max_tool_rounds: int = 30, # 最大工具使用轮数
        max_tool_result_chars: int = 20000, # 最大工具结果字符数
    ) -> None:
        """
        初始化子任务工作者管理器：设置属性、构建系统提示词、设置最大工具使用轮数和最大工具结果字符数。
        
        参数:
            settings: 设置对象
            client: Anthropic 客户端
            child_tools: 子任务工具列表
            child_handlers: 子任务工具处理函数
            max_tool_rounds: 最大工具使用轮数
            max_tool_result_chars: 最大工具结果字符数
        """
        self._settings = settings
        self._client = client
        self._child_tools = child_tools
        self._child_handlers = child_handlers
        self._system = build_subagent_system(settings)
        self._max_tool_rounds = max_tool_rounds
        self._max_tool_result_chars = max_tool_result_chars

    def run(self, prompt: str) -> str:
        """
        运行子任务工作者：创建子任务消息、循环使用工具、处理工具结果、构建子任务消息。
        
        参数:
            prompt: 用户提示词
        
        返回:
            子任务结果字符串
        """
        sub_messages: list = [{"role": "user", "content": prompt}] # 子任务消息列表
        response = None # 响应对象
        for _ in range(self._max_tool_rounds):
            # 创建子任务消息
            response = self._client.messages.create(
                model=self._settings.model_id,
                system=self._system,
                messages=sub_messages,
                tools=self._child_tools,
                max_tokens=131072,
            )
            # 添加助手消息
            sub_messages.append({"role": "assistant", "content": response.content})
            # 如果响应原因不是工具使用，则结束循环
            if response.stop_reason != "tool_use":
                break

            results: list = []
            for block in response.content:
                # 如果块类型不是工具使用，则跳过
                if block.type != "tool_use":
                    continue
                # 获取工具处理函数
                # _child_handlers是一个字典，键是工具名，值是工具处理函数
                handler = self._child_handlers.get(block.name)
                started_at = time.perf_counter()
                try:
                    # 调用工具处理函数
                    if handler:
                        output = handler(**block.input)
                        status = "success"
                        error_message = None
                    else:
                        output = f"Unknown tool: {block.name}"
                        status = "error"
                        error_message = output
                except Exception as e:
                    output = f"Error: {e}"
                    status = "error"
                    error_message = str(e)
                duration_ms = int((time.perf_counter() - started_at) * 1000)
                returned_output = str(output)[: self._max_tool_result_chars]
                log_tool_event(
                    logger=log,
                    session_key=None,
                    agent_scope="subagent",
                    tool_name=block.name,
                    tool_use_id=block.id,
                    tool_input=block.input,
                    status=status,
                    duration_ms=duration_ms,
                    result=output,
                    error_message=error_message,
                    returned_length=len(returned_output),
                )
                # 添加工具结果
                results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": returned_output,
                    }
                )
            # 添加用户消息
            sub_messages.append({"role": "user", "content": results})

        # response是最后一次循环的响应对象
        if response is None:
            return "(no summary)"
        # 拼接文本块的文本内容
        text = "".join(
            b.text for b in response.content if getattr(b, "type", None) == "text"
        )
        log.info("subagent return > text: %s", text)
        return text if text.strip() else "(no summary)"
