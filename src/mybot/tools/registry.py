"""Tool handler registry: maps tool names to callable handlers.

``build_tool_registry()`` returns ``(handlers, tools)`` for the agent loop.
"""

from __future__ import annotations

from typing import Any, Callable

from mybot.app.config import Settings
from mybot.llm.adapter import LLMClient
from mybot.runtime.subagent import SubagentManager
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
from mybot.tools.schemas import RUN_SUBAGENT_TOOL, TOOLS, _SUBAGENT_EXCLUDED_NAMES
from mybot.tools.search import run_glob, run_grep
from mybot.tools.shell import run_bash
from mybot.tools.web import run_web_fetch, run_web_search

ToolHandlers = dict[str, Callable[..., str]]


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
    """Build (handlers, tools) for the agent loop.

    ``compact`` is a stub handler; the agent branch-logic handles actual
    compaction.  ``run_subagent`` delegates to an isolated sub-worker.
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

    def run_subagent_handler(task: str, **_kw: Any) -> str:
        return sub.run(task)

    handlers: ToolHandlers = {
        **std,
        "compact": _compact,
        "run_subagent": run_subagent_handler,
    }
    tools = [*TOOLS, RUN_SUBAGENT_TOOL]

    if mcp_manager is not None:
        mcp_handlers = mcp_manager.get_handlers()
        mcp_tools = mcp_manager.get_tools()
        handlers.update(mcp_handlers)
        tools.extend(mcp_tools)

    return handlers, tools
