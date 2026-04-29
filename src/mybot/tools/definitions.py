"""
供 LLM API 使用的工具声明与本地执行入口。

- TOOLS: 传给 LLM API 的 schema 列表（名称、描述、参数 JSON Schema）。
- build_tool_registry(settings, client, mcp_manager) 返回的 handlers: 名称 -> 可调用对象，在 agent 里按 tool_use 实际执行；
  tools 为 TOOLS 加上 run_subagent 及 MCP 工具；路径类工具均在 settings.workdir 下通过 safe_path 约束，bash 的 cwd 同为 workdir。
"""

from __future__ import annotations

from typing import Any, Callable

from mybot.config import Settings
from mybot.llm.adapter import LLMClient
from mybot.subagent import SubagentManager
from mybot.tools.desktop.api import (
    run_click,
    run_click_text,
    run_crop_screenshot,
    run_focus_window,
    run_list_windows,
    run_locate_text,
    run_ocr_screenshot,
    run_open_app,
    run_open_url,
    run_press_keys,
    run_screenshot,
    run_scroll,
    run_type_text,
)
from mybot.tools.filesystem import run_read, run_replace_in_file, run_write
from mybot.tools.patch import run_apply_patch
from mybot.tools.shell import run_bash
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
        "description": "Run a shell command. Set background=true for long-running processes (dev servers, watchers) — returns immediately with PID and log path.",
        "input_schema": {
            "type": "object",
            "properties": {
                "command": {"type": "string"},
                "background": {
                    "type": "boolean",
                    "description": "If true, run command in background (no timeout, returns PID). Use for dev servers, watchers, and other long-running processes.",
                },
                "name": {
                    "type": "string",
                    "description": "Optional label for the background process (only used when background=true).",
                },
            },
            "required": ["command"],
        },
    },
    
    {
        "name": "read_file",
        "description": "Read a file with optional line window and line numbers.",  # 读取文件内容
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "offset": {
                    "type": "integer",
                    "description": "1-based starting line number (default 1)",
                },
                "limit": {"type": "integer"},
                "show_line_numbers": {
                    "type": "boolean",
                    "description": "Whether to prefix each returned line with its line number",
                },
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
        "name": "replace_in_file",
        "description": "Replace exact text in a file with strict match-count checks.",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "old_text": {"type": "string"},
                "new_text": {"type": "string"},
                "expected_count": {
                    "type": "integer",
                    "description": "Require exactly this many matches before replacing",
                },
                "replace_all": {
                    "type": "boolean",
                    "description": "Replace every match instead of a single match",
                },
            },
            "required": ["path", "old_text", "new_text"],
        },
    },
    {
        "name": "apply_patch",
        "description": (
            "Apply a file-oriented patch under the workspace. Use for precise code edits instead of "
            "rewriting whole files. Supports Add File, Delete File, and Update File hunks."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "patch": {
                    "type": "string",
                    "description": "Patch text wrapped in *** Begin Patch / *** End Patch.",
                },
            },
            "required": ["patch"],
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
                "path": {
                    "type": "string",
                    "description": "Optional subdirectory under workspace to search from",
                },
                "max_results": {
                    "type": "integer",
                    "description": "Maximum paths to return",
                },
                "include_dirs": {
                    "type": "boolean",
                    "description": "Whether directory matches should be included",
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
                "path": {
                    "type": "string",
                    "description": "Optional subdirectory under workspace to search from",
                },
                "include": {
                    "type": "string",
                    "description": "Optional include glob filter, e.g. '*.py'",
                },
                "exclude": {
                    "type": "string",
                    "description": "Optional exclude glob filter",
                },
                "case_sensitive": {
                    "type": "boolean",
                    "description": "Whether the regex search is case-sensitive",
                },
                "max_matches": {
                    "type": "integer",
                    "description": "Maximum number of matching lines to return",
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
            "Search the web for current information using Tavily when configured, otherwise ddgs fallback. "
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
            "or plain text (uses httpx + BeautifulSoup; only http/https)."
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
        "name": "open_app",
        "description": "Launch a local desktop application on the host machine.",
        "input_schema": {
            "type": "object",
            "properties": {
                "app": {"type": "string", "description": "Application name, command, or executable alias"},
                "path": {"type": "string", "description": "Absolute executable path to launch"},
                "args": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional command-line arguments",
                },
            },
        },
    },
    {
        "name": "open_url",
        "description": "Open a URL in the default browser on the host machine.",
        "input_schema": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "http:// or https:// URL to open"},
            },
            "required": ["url"],
        },
    },
    {
        "name": "list_windows",
        "description": "List visible desktop windows on the host machine.",
        "input_schema": {
            "type": "object",
            "properties": {
                "title_contains": {"type": "string", "description": "Optional case-insensitive window title filter"},
            },
        },
    },
    {
        "name": "focus_window",
        "description": "Bring a desktop window to the foreground.",
        "input_schema": {
            "type": "object",
            "properties": {
                "window_id": {"type": "string", "description": "Window identifier returned by list_windows"},
                "title_contains": {"type": "string", "description": "Optional title filter if window_id is not provided"},
            },
        },
    },
    {
        "name": "type_text",
        "description": "Type or paste text into the currently focused desktop window.",
        "input_schema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Text to input"},
                "interval_ms": {"type": "integer", "description": "Delay between typed characters in milliseconds"},
            },
            "required": ["text"],
        },
    },
    {
        "name": "press_keys",
        "description": "Press a hotkey or key sequence in the currently focused desktop window.",
        "input_schema": {
            "type": "object",
            "properties": {
                "keys": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Key names to press together, e.g. ['ctrl', 'l'] or ['enter']",
                }
            },
            "required": ["keys"],
        },
    },
    {
        "name": "scroll",
        "description": "Scroll the mouse wheel in the active window.",
        "input_schema": {
            "type": "object",
            "properties": {
                "amount": {"type": "integer", "description": "Scroll amount; positive up, negative down"}
            },
            "required": ["amount"],
        },
    },
    {
        "name": "click",
        "description": "Click at a screen or window-relative coordinate on the host machine.",
        "input_schema": {
            "type": "object",
            "properties": {
                "x": {"type": "integer", "description": "X coordinate"},
                "y": {"type": "integer", "description": "Y coordinate"},
                "button": {"type": "string", "description": "Mouse button: left, right, or middle"},
                "clicks": {"type": "integer", "description": "Number of clicks (default 1)"},
                "relative_to": {"type": "string", "description": "screen or window"},
                "window_id": {"type": "string", "description": "Required when relative_to is window"},
            },
            "required": ["x", "y"],
        },
    },
    {
        "name": "screenshot",
        "description": "Capture a screenshot on the host machine and return metadata about the saved image.",
        "input_schema": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Capture target; currently only 'screen' is supported"},
                "window_id": {"type": "string", "description": "Optional window identifier for future window capture support"},
            },
        },
    },
    {
        "name": "crop_screenshot",
        "description": "Crop a saved screenshot to a smaller region for focused OCR or verification.",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Screenshot path under the workspace"},
                "x": {"type": "integer"},
                "y": {"type": "integer"},
                "width": {"type": "integer"},
                "height": {"type": "integer"},
            },
            "required": ["path", "x", "y", "width", "height"],
        },
    },
    {
        "name": "ocr_screenshot",
        "description": "Run OCR on a saved screenshot and return text blocks with coordinates.",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Screenshot path under the workspace"},
                "min_confidence": {"type": "number", "description": "Optional minimum OCR confidence filter"},
            },
            "required": ["path"],
        },
    },
    {
        "name": "locate_text",
        "description": "Find text in a saved screenshot and return matching coordinates.",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Screenshot path under the workspace"},
                "query": {"type": "string", "description": "Text to find"},
                "match_mode": {"type": "string", "description": "exact, contains, or regex"},
                "case_sensitive": {"type": "boolean"},
                "index": {"type": "integer", "description": "Optional match index to select"},
                "min_confidence": {"type": "number", "description": "Optional minimum OCR confidence filter"},
            },
            "required": ["path", "query"],
        },
    },
    {
        "name": "click_text",
        "description": "Find text in a saved screenshot and click the matched location.",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Screenshot path under the workspace"},
                "query": {"type": "string", "description": "Text to find and click"},
                "match_mode": {"type": "string", "description": "exact, contains, or regex"},
                "case_sensitive": {"type": "boolean"},
                "index": {"type": "integer", "description": "Which match to click (default 0)"},
                "button": {"type": "string", "description": "Mouse button: left, right, or middle"},
                "clicks": {"type": "integer", "description": "Number of clicks (default 1)"},
                "min_confidence": {"type": "number", "description": "Optional minimum OCR confidence filter"},
            },
            "required": ["path", "query"],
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
        "The worker has bash, file, and web tools under the same workspace but **cannot** call compact or nest "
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
    wd = settings.workdir

    def bash_handler(command: str, background: bool = False, name: str | None = None, **_kw) -> str:
        return run_bash(command, wd, background=background, name=name)

    def read_file_handler(
        path: str,
        limit: int | None = None,
        offset: int = 1,
        show_line_numbers: bool = True,
        **_kw,
    ) -> str:
        return run_read(path, wd, limit=limit, offset=offset, show_line_numbers=show_line_numbers)

    def write_file_handler(path: str, content: str, **_kw) -> str:
        return run_write(path, content, wd)

    def replace_in_file_handler(
        path: str,
        old_text: str,
        new_text: str,
        expected_count: int | None = None,
        replace_all: bool = False,
        **_kw,
    ) -> str:
        return run_replace_in_file(
            path,
            old_text,
            new_text,
            wd,
            expected_count=expected_count,
            replace_all=replace_all,
        )

    def apply_patch_handler(patch: str, **_kw) -> str:
        return run_apply_patch(patch, wd)

    def glob_handler(
        pattern: str,
        path: str = ".",
        max_results: int = 200,
        include_dirs: bool = False,
        **_kw,
    ) -> str:
        return run_glob(pattern, wd, path=path, max_results=max_results, include_dirs=include_dirs)

    def grep_handler(
        pattern: str,
        path: str = ".",
        include: str | None = None,
        exclude: str | None = None,
        case_sensitive: bool = False,
        max_matches: int = 200,
        context: int = 0,
        **_kw,
    ) -> str:
        return run_grep(
            pattern,
            wd,
            path=path,
            include=include,
            exclude=exclude,
            case_sensitive=case_sensitive,
            max_matches=max_matches,
            context=context,
        )

    def web_search_handler(
        query: str, max_results: int | None = None, **_kw: Any
    ) -> str:
        return run_web_search(
            query,
            max_results,
            provider=settings.web_search_provider,
            tavily_api_key=settings.tavily_api_key,
            timeout=settings.web_search_timeout,
        )

    def web_fetch_handler(url: str, max_chars: int | None = None, **_kw: Any) -> str:
        return run_web_fetch(url, max_chars)

    def open_app_handler(
        app: str | None = None,
        path: str | None = None,
        args: list[str] | None = None,
        **_kw: Any,
    ) -> str:
        return run_open_app(wd, app=app, path=path, args=args)

    def open_url_handler(url: str, **_kw: Any) -> str:
        return run_open_url(wd, url=url)

    def list_windows_handler(title_contains: str | None = None, **_kw: Any) -> str:
        return run_list_windows(wd, title_contains=title_contains)

    def focus_window_handler(
        window_id: str | None = None,
        title_contains: str | None = None,
        **_kw: Any,
    ) -> str:
        return run_focus_window(wd, window_id=window_id, title_contains=title_contains)

    def type_text_handler(text: str, interval_ms: int = 0, **_kw: Any) -> str:
        return run_type_text(wd, text=text, interval_ms=interval_ms)

    def press_keys_handler(keys: list[str], **_kw: Any) -> str:
        return run_press_keys(wd, keys=keys)

    def scroll_handler(amount: int, **_kw: Any) -> str:
        return run_scroll(wd, amount=amount)

    def click_handler(
        x: int,
        y: int,
        button: str = "left",
        clicks: int = 1,
        relative_to: str = "screen",
        window_id: str | None = None,
        **_kw: Any,
    ) -> str:
        return run_click(
            wd,
            x=x,
            y=y,
            button=button,
            clicks=clicks,
            relative_to=relative_to,
            window_id=window_id,
        )

    def screenshot_handler(target: str = "screen", window_id: str | None = None, **_kw: Any) -> str:
        return run_screenshot(wd, target=target, window_id=window_id)

    def crop_screenshot_handler(
        path: str,
        x: int,
        y: int,
        width: int,
        height: int,
        **_kw: Any,
    ) -> str:
        return run_crop_screenshot(wd, path=path, x=x, y=y, width=width, height=height)

    def ocr_screenshot_handler(
        path: str,
        min_confidence: float = 0.0,
        **_kw: Any,
    ) -> str:
        return run_ocr_screenshot(wd, path=path, min_confidence=min_confidence)

    def locate_text_handler(
        path: str,
        query: str,
        match_mode: str = "contains",
        case_sensitive: bool = False,
        index: int | None = None,
        min_confidence: float = 0.0,
        **_kw: Any,
    ) -> str:
        return run_locate_text(
            wd,
            path=path,
            query=query,
            match_mode=match_mode,
            case_sensitive=case_sensitive,
            index=index,
            min_confidence=min_confidence,
        )

    def click_text_handler(
        path: str,
        query: str,
        match_mode: str = "contains",
        case_sensitive: bool = False,
        index: int = 0,
        button: str = "left",
        clicks: int = 1,
        min_confidence: float = 0.0,
        **_kw: Any,
    ) -> str:
        return run_click_text(
            wd,
            path=path,
            query=query,
            match_mode=match_mode,
            case_sensitive=case_sensitive,
            index=index,
            button=button,
            clicks=clicks,
            min_confidence=min_confidence,
        )

    return {
        "bash": bash_handler,
        "read_file": read_file_handler,
        "write_file": write_file_handler,
        "replace_in_file": replace_in_file_handler,
        "apply_patch": apply_patch_handler,
        "glob": glob_handler,
        "grep": grep_handler,
        "web_search": web_search_handler,
        "web_fetch": web_fetch_handler,
        "open_app": open_app_handler,
        "open_url": open_url_handler,
        "list_windows": list_windows_handler,
        "focus_window": focus_window_handler,
        "type_text": type_text_handler,
        "press_keys": press_keys_handler,
        "scroll": scroll_handler,
        "click": click_handler,
        "screenshot": screenshot_handler,
        "crop_screenshot": crop_screenshot_handler,
        "ocr_screenshot": ocr_screenshot_handler,
        "locate_text": locate_text_handler,
        "click_text": click_text_handler,
    }


def build_tool_registry(
    settings: Settings,
    client: LLMClient,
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
