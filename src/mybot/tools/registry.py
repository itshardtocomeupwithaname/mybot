"""Tool handler registry: maps tool names to callable handlers.

``build_tool_registry()`` returns ``(handlers, tools)`` for the agent loop.
"""

from __future__ import annotations

from typing import Any, Callable

from mybot.app.config import Settings, state_dir as global_state_dir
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
from mybot.tools.skills import run_list_skills, run_read_skill
from mybot.tools.tooling import run_list_tools
from mybot.tools.user_profile import run_read_user_profile, run_update_user_profile
from mybot.tools.web import run_web_fetch, run_web_search

ToolHandlers = dict[str, Callable[..., str]]


def _make_handler_factory(settings: Settings) -> Callable[..., Callable[..., str]]:
    """Build small tool handlers from declarative specs.

    Each generated handler accepts arbitrary tool kwargs, merges defaults, injects
    ``settings.workdir`` when needed, and forwards to the underlying implementation.
    """
    wd = settings.workdir
    state_dir = settings.state_dir

    def _factory(
        fn: Callable[..., str],
        *,
        positional: tuple[str, ...] = (),
        defaults: dict[str, Any] | None = None,
        fixed: dict[str, Any] | None = None,
        workdir_position: str | None = None,
    ) -> Callable[..., str]:
        default_values = defaults or {}
        fixed_values = fixed or {}

        def _handler(**kwargs: Any) -> str:
            data = {**default_values, **kwargs}
            args = [data.pop(name) for name in positional]
            if workdir_position == "first":
                args.insert(0, wd)
            elif workdir_position == "last":
                args.append(wd)
            if fn is run_bash:
                data.setdefault("state_dir", state_dir)
            return fn(*args, **data, **fixed_values)

        return _handler

    return _factory


def _standard_tool_handlers(settings: Settings) -> ToolHandlers:
    make = _make_handler_factory(settings)
    user_root = global_state_dir()
    return {
        "bash": make(run_bash, positional=("command",), defaults={"background": False, "name": None}, workdir_position="last"),
        "read_file": make(
            run_read,
            positional=("path",),
            defaults={"limit": None, "offset": 1, "show_line_numbers": True, "approval_override": False},
            workdir_position="last",
        ),
        "write_file": make(run_write, positional=("path", "content"), workdir_position="last"),
        "replace_in_file": make(
            run_replace_in_file,
            positional=("path", "old_text", "new_text"),
            defaults={"expected_count": None, "replace_all": False},
            workdir_position="last",
        ),
        "read_user_profile": make(
            run_read_user_profile,
            defaults={"limit": None, "offset": 1, "show_line_numbers": True},
            fixed={"user_root": user_root},
        ),
        "list_tools": lambda **_kwargs: "Available tools are not initialized yet.",
        "update_user_profile": make(
            run_update_user_profile,
            positional=("old_text", "new_text"),
            defaults={"expected_count": None, "replace_all": False},
            fixed={"user_root": user_root},
        ),
        "list_skills": make(run_list_skills, workdir_position="last"),
        "read_skill": make(
            run_read_skill,
            positional=("name",),
            defaults={"resource": "SKILL.md", "limit": None, "offset": 1, "show_line_numbers": True},
            workdir_position="last",
        ),
        "apply_patch": make(run_apply_patch, positional=("patch",), workdir_position="last"),
        "glob": make(
            run_glob,
            positional=("pattern",),
            defaults={"path": ".", "max_results": 200, "include_dirs": False},
            workdir_position="last",
        ),
        "grep": make(
            run_grep,
            positional=("pattern",),
            defaults={
                "path": ".",
                "include": None,
                "exclude": None,
                "case_sensitive": False,
                "max_matches": 200,
                "context": 0,
            },
            workdir_position="last",
        ),
        "web_search": make(
            run_web_search,
            positional=("query",),
            defaults={"max_results": None},
            fixed={
                "provider": settings.web_search_provider,
                "tavily_api_key": settings.tavily_api_key,
                "timeout": settings.web_search_timeout,
            },
        ),
        "web_fetch": make(run_web_fetch, positional=("url",), defaults={"max_chars": None}),
        "open_app": make(run_open_app, defaults={"app": None, "path": None, "args": None}, workdir_position="first"),
        "open_url": make(run_open_url, defaults={"url": None}, workdir_position="first"),
        "list_windows": make(run_list_windows, defaults={"title_contains": None}, workdir_position="first"),
        "focus_window": make(
            run_focus_window,
            defaults={"window_id": None, "title_contains": None},
            workdir_position="first",
        ),
        "type_text": make(run_type_text, defaults={"text": None, "interval_ms": 0}, workdir_position="first"),
        "press_keys": make(run_press_keys, defaults={"keys": None}, workdir_position="first"),
        "scroll": make(run_scroll, defaults={"amount": None}, workdir_position="first"),
        "click": make(
            run_click,
            defaults={
                "x": None,
                "y": None,
                "button": "left",
                "clicks": 1,
                "relative_to": "screen",
                "window_id": None,
            },
            workdir_position="first",
        ),
        "screenshot": make(run_screenshot, defaults={"target": "screen", "window_id": None}, workdir_position="first"),
        "crop_screenshot": make(
            run_crop_screenshot,
            defaults={"path": None, "x": None, "y": None, "width": None, "height": None},
            workdir_position="first",
        ),
        "ocr_screenshot": make(
            run_ocr_screenshot,
            defaults={"path": None, "min_confidence": 0.0},
            workdir_position="first",
        ),
        "locate_text": make(
            run_locate_text,
            defaults={
                "path": None,
                "query": None,
                "match_mode": "contains",
                "case_sensitive": False,
                "index": None,
                "min_confidence": 0.0,
            },
            workdir_position="first",
        ),
        "click_text": make(
            run_click_text,
            defaults={
                "path": None,
                "query": None,
                "match_mode": "contains",
                "case_sensitive": False,
                "index": 0,
                "button": "left",
                "clicks": 1,
                "min_confidence": 0.0,
            },
            workdir_position="first",
        ),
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

    handlers["list_tools"] = lambda **_kwargs: run_list_tools(tools)

    return handlers, tools
