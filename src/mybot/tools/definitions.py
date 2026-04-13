"""
供 Anthropic Messages API 使用的工具声明与本地执行入口。

- TOOLS: 传给 client.messages.create(..., tools=...) 的 schema 列表（名称、描述、参数 JSON Schema）。
- build_tool_registry(settings, client, mcp_manager) 返回的 handlers: 名称 -> 可调用对象，在 agent 里按 tool_use 实际执行；
  tools 为 TOOLS 加上 run_subagent 及 MCP 工具；路径类工具均在 settings.workdir 下通过 safe_path 约束，bash 的 cwd 同为 workdir。
"""

from __future__ import annotations

from typing import Any, Callable

from anthropic import Anthropic

from mybot.config import Settings
from mybot.subagent import SubagentManager
from mybot.tools.filesystem import run_edit, run_read, run_write
from mybot.tools.shell import run_bash
from mybot.tools.services import (
    service_logs,
    service_status,
    start_service,
    stop_service,
)
from mybot.tools.search import run_glob, run_grep
from mybot.tools.web import run_web_fetch, run_web_search

# 工具名 -> 实现函数；须返回 str，作为 tool_result 回传给模型。
# ToolHandlers 是一个字典，键是工具名，值是可调用对象
# callable 是可调用对象，即可以被调用的函数
# ... 表示可变参数，即可以传递任意数量的参数
# str 表示返回值类型，即返回一个字符串
ToolHandlers = dict[str, Callable[..., str]]


# 不能去掉这个 TOOLS list，因为它是整个工具系统的“声明”部分 —— LLM 或 API 客户端调用时，用于告诉大模型有哪些可用工具以及每个工具的参数和说明。
# 如果不提供这个 list，模型就不会知道可以调用什么工具、各工具如何调用（比如需要哪些参数、类型为何）以及这些工具的功能描述，从而无法让 LLM 正确地动态选择或建议工具调用方案。
# Anthropic 或 OpenAI 的 messages.create 之类的接口设计，就是要求你把所有工具 schema 列表以 tools= 参数传入，缺失就完全不能用工具调用能力，只能做基础对话/文本生成。
# 结论：不能不提供，必须有。

# 是的，这个 TOOLS 列表的格式是必须固定的：它应该是一个包含多个字典的 list，
# 每个字典都要包含至少 "name"（工具名）, "description"（描述）, 以及 "input_schema"（参数 JSON Schema）。
# 这样才能让 LLM 或 API 正确识别可用工具、参数类型和用途。
TOOLS: list[dict[str, Any]] = [
    {
        "name": "bash",
        "description": "Run a shell command.",  # 用于执行命令行指令
        "input_schema": {
            "type": "object",
            "properties": {"command": {"type": "string"}},
            "required": ["command"],
        },
    },
    {
        "name": "start_service",
        "description": "Start a long-running background service.",  # 启动长期运行的后台服务
        "input_schema": {
            "type": "object",
            "properties": {
                "command": {"type": "string"},
                "name": {"type": "string"},
                "cwd": {"type": "string"},
            },
            "required": ["command"],
        },
    },
    {
        "name": "service_status",
        "description": "Check background service status.",  # 查询后台服务状态
        "input_schema": {
            "type": "object",
            "properties": {
                "service_id": {"type": "string"},
                "name": {"type": "string"},
            },
        },
    },
    {
        "name": "service_logs",
        "description": "Read recent lines from a background service log.",  # 读取后台服务日志
        "input_schema": {
            "type": "object",
            "properties": {
                "service_id": {"type": "string"},
                "tail": {"type": "integer"},
            },
            "required": ["service_id"],
        },
    },
    {
        "name": "stop_service",
        "description": "Stop a background service.",  # 停止后台服务
        "input_schema": {
            "type": "object",
            "properties": {
                "service_id": {"type": "string"},
            },
            "required": ["service_id"],
        },
    },
    {
        "name": "read_file",
        "description": "Read file contents.",  # 读取文件内容
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "limit": {"type": "integer"},
            },
            "required": ["path"],
        },
    },
    {
        "name": "write_file",
        "description": "Write content to file.",  # 写入文件内容
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "content": {"type": "string"},
            },
            "required": ["path", "content"],
        },
    },
    {
        "name": "edit_file",
        "description": "Replace exact text in file.",  # 查找文件内容并替换
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "old_text": {"type": "string"},
                "new_text": {"type": "string"},
            },
            "required": ["path", "old_text", "new_text"],
        },
    },
    {
        "name": "glob",
        "description": "Match file paths by glob pattern under workspace (supports ** recursive).",
        "input_schema": {
            "type": "object",
            "properties": {
                "pattern": {
                    "type": "string",
                    "description": "Glob pattern, e.g. '**/*.py', 'src/**/*.json'",
                },
            },
            "required": ["pattern"],
        },
    },
    {
        "name": "grep",
        "description": "Search file contents by regex pattern under workspace.",
        "input_schema": {
            "type": "object",
            "properties": {
                "pattern": {
                    "type": "string",
                    "description": "Regex pattern to search for",
                },
                "glob_filter": {
                    "type": "string",
                    "description": "Optional file type filter, e.g. '*.py'",
                },
                "context": {
                    "type": "integer",
                    "description": "Lines of context before/after each match (default 0)",
                },
            },
            "required": ["pattern"],
        },
    },
    {
        "name": "web_search",
        "description": (
            "Search the web for current information using DuckDuckGo text search (ddgs package; no API key). "
            "Returns titles, URLs, and snippets."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query"},
                "max_results": {
                    "type": "integer",
                    "description": "Max related result lines (1–20, default 8)",
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "web_fetch",
        "description": (
            "Fetch a public web page by URL and return extracted main content as Markdown "
            "(uses ddgs extract; only http/https)."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "url": {
                    "type": "string",
                    "description": "Full URL (https://...)",
                },
                "max_chars": {
                    "type": "integer",
                    "description": "Max characters of markdown to return (default 50000, cap 200000)",
                },
            },
            "required": ["url"],
        },
    },
    {
        "name": "compact",
        "description": "Trigger manual conversation compression.",  # 手动摘要历史
        "input_schema": {
            "type": "object",
            "properties": {
                "focus": {
                    "type": "string",
                    "description": "What to preserve in the summary",
                },
            },
        },
    },
]

# Sub-agent cannot call compact or recurse into run_subagent (schemas derived by filtering TOOLS).
_SUBAGENT_EXCLUDED_NAMES = frozenset({"compact", "run_subagent"})

RUN_SUBAGENT_TOOL: dict[str, Any] = {
    "name": "run_subagent",
    "description": (
        "Delegate a self-contained sub-task to an isolated worker with a **fresh context** (no parent chat history). "
        "The worker has bash, service, file, and web tools under the same workspace but **cannot** call compact or nest "
        "run_subagent. Use for exploration or multi-step investigation that would clutter the main thread; each call "
        "costs extra API rounds. Pass a clear **task** string; the tool returns a **text summary** only."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "task": {
                "type": "string",
                "description": "Instructions for the sub-worker (goal, constraints, what to report back).",
            },
        },
        "required": ["task"],
    },
}


def _standard_tool_handlers(settings: Settings) -> ToolHandlers:
    """Handlers shared by parent agent and sub-agent (no compact, no run_subagent)."""
    wd = settings.workdir

    def bash_handler(command: str, **_kw) -> str:
        return run_bash(command, wd)

    def start_service_handler(
        command: str,
        name: str | None = None,
        cwd: str | None = None,
        **_kw: Any,
    ) -> str:
        return start_service(command, wd, name=name, cwd=cwd)

    def service_status_handler(
        service_id: str | None = None,
        name: str | None = None,
        **_kw: Any,
    ) -> str:
        return service_status(wd, service_id=service_id, name=name)

    def service_logs_handler(
        service_id: str,
        tail: int | None = None,
        **_kw: Any,
    ) -> str:
        return service_logs(wd, service_id, tail=tail)

    def stop_service_handler(service_id: str, **_kw: Any) -> str:
        return stop_service(wd, service_id)

    def read_file_handler(path: str, limit: int | None = None, **_kw) -> str:
        return run_read(path, wd, limit)

    def write_file_handler(path: str, content: str, **_kw) -> str:
        return run_write(path, content, wd)

    def edit_file_handler(path: str, old_text: str, new_text: str, **_kw) -> str:
        return run_edit(path, old_text, new_text, wd)

    def glob_handler(pattern: str, **_kw) -> str:
        return run_glob(pattern, wd)

    def grep_handler(
        pattern: str,
        glob_filter: str | None = None,
        context: int = 0,
        **_kw,
    ) -> str:
        return run_grep(pattern, wd, glob_filter=glob_filter, context=context)

    def web_search_handler(
        query: str, max_results: int | None = None, **_kw: Any
    ) -> str:
        return run_web_search(query, max_results)

    def web_fetch_handler(url: str, max_chars: int | None = None, **_kw: Any) -> str:
        return run_web_fetch(url, max_chars)

    return {
        "bash": bash_handler,
        "start_service": start_service_handler,
        "service_status": service_status_handler,
        "service_logs": service_logs_handler,
        "stop_service": stop_service_handler,
        "read_file": read_file_handler,
        "write_file": write_file_handler,
        "edit_file": edit_file_handler,
        "glob": glob_handler,
        "grep": grep_handler,
        "web_search": web_search_handler,
        "web_fetch": web_fetch_handler,
    }


def build_tool_registry(
    settings: Settings,
    client: Anthropic,
    mcp_manager: Any | None = None,
) -> tuple[ToolHandlers, list[dict[str, Any]]]:
    """
    根据当前配置构造工具处理器映射与 API tools 列表（含 run_subagent 及 MCP 工具）。

    返回 (handlers, tools)，供 REPL/agent 使用。
    compact 的 handler 仅占位；是否在消息层压缩由 agent 根据 tool 名称分支处理。
    mcp_manager 为可选的 MCPManager 实例，若提供则将其发现的工具合并到 registry。
    """
    std = _standard_tool_handlers(settings)

    def _compact(**_kw: Any) -> str:
        return "Manual compression requested."

    child_tools = [
        t for t in TOOLS if t.get("name") not in _SUBAGENT_EXCLUDED_NAMES
    ]
    sub = SubagentManager(
        settings=settings,
        client=client,
        child_tools=child_tools,
        child_handlers=dict(std),
    )

    # 子任务工具处理函数
    def run_subagent_handler(task: str, **_kw: Any) -> str:
        """
        子任务工具处理函数：运行子任务工作者。
        
        参数:
            task: 任务提示词
        
        返回:
            子任务结果字符串
        """
        return sub.run(task)

    # 主agent工具处理函数
    handlers: ToolHandlers = {
        **std,
        "compact": _compact,
        "run_subagent": run_subagent_handler,
    }
    # 主agent工具列表
    tools = [*TOOLS, RUN_SUBAGENT_TOOL]

    # 合并 MCP 工具（子 agent 不包含 MCP 工具）
    if mcp_manager is not None:
        mcp_handlers = mcp_manager.get_handlers()
        mcp_tools = mcp_manager.get_tools()
        handlers.update(mcp_handlers)
        tools.extend(mcp_tools)

    return handlers, tools
