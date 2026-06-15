from __future__ import annotations

import re
import time
from dataclasses import replace

from mybot.app.prompt import system_prompt
from mybot.eval.models import TaskExecutionResult, ToolCallRecord
from mybot.eval.task_types.workspace_task import (
    _EVAL_EXECUTION_GUIDE,
    _classify_failure_category,
    _extract_final_answer,
    _filter_eval_tools,
    _is_standalone_cd,
    _print_tool_progress,
)
from mybot.runtime.agent import agent_loop
from mybot.runtime.token_tracker import TokenTracker
from mybot.sessions import Session
from mybot.tools.definitions import build_tool_registry

from .base import EvalExecutionStrategy


_BROAD_GREP_PATTERNS = {
    "",
    ".",
    ".*",
    ".+",
    "^",
    "$",
    "^.*$",
    "[\\s\\S]*",
}


def _system_guide() -> str:
    return "\n".join(
        [
            "# Real Repo Eval Rules",
            "",
            "- This is a real repository repair task. Use the shortest path to a small patch.",
            "- The current working directory is already the repository root. Never run a standalone `cd` command.",
            "- Do not use web, subagents, skills, user-profile, screenshot, or computer-control tools.",
            "- Diagnose from ISSUE.md, the prompt-listed source paths, and at most a few specific grep searches.",
            "- Do not use broad grep patterns such as `^`, `.*`, or `.+`.",
            "- After the diagnosis phase, apply a concrete code change before doing more broad exploration.",
            "- During verify, run pytest or the prompt-specified test command, fix only concrete failures, then reply exactly `done`.",
        ]
    )


def _diagnose_prompt() -> str:
    return (
        "进入 diagnose 阶段。当前目录已经是仓库根目录，不要 cd。"
        "只读取 ISSUE.md、prompt 指定源码路径和少量必要测试文件。"
        "最多做少量具体 grep，禁止使用 ^、.*、.+ 这类宽泛搜索。"
        "本阶段只诊断，不要修改文件。"
    )


def _edit_prompt() -> str:
    return (
        "进入 edit 阶段。基于已读 ISSUE.md 和源码，立即做最小正确修改。"
        "不要继续泛化搜索；如果需要搜索，只搜索具体函数名、类名、错误文本或配置键。"
        "本阶段必须产生一次代码或文档修改。"
    )


def _verify_prompt() -> str:
    return (
        "进入 verify 阶段。现在必须运行 pytest 或任务 prompt 中给出的测试命令。"
        "如果失败，根据具体失败做最小修复并重跑相关测试。"
        "如果已通过，只回复 done。"
    )


def _make_diagnose_handlers(raw_handlers):
    allowed = {"read_file", "glob", "grep"}
    return {name: handler for name, handler in raw_handlers.items() if name in allowed}


def _make_diagnose_tools(tools: list[dict]) -> list[dict]:
    allowed = {"read_file", "glob", "grep"}
    return [tool for tool in tools if str(tool.get("name") or "") in allowed]


def _has_edit_calls(tool_calls: list[ToolCallRecord], start_index: int) -> bool:
    edit_tools = {"write_file", "replace_in_file", "apply_patch"}
    return any(call.name in edit_tools and call.status == "success" for call in tool_calls[start_index:])


def _has_pytest_call(tool_calls: list[ToolCallRecord], start_index: int) -> bool:
    for call in tool_calls[start_index:]:
        if call.name != "bash":
            continue
        command = str(call.input.get("command") or "").lower()
        if "pytest" in command:
            return True
    return False


def _is_broad_grep(pattern: str) -> bool:
    normalized = pattern.strip()
    if normalized in _BROAD_GREP_PATTERNS:
        return True
    without_flags = re.sub(r"^\(\?[aiLmsux-]+\)", "", normalized).strip()
    return without_flags in _BROAD_GREP_PATTERNS


def _walk_workspace_files(ws: Path) -> set[str]:
    if not ws.exists():
        return set()
    normalized = set()
    for path in ws.rglob("*"):
        if path.is_file():
            normalized.add(str(path.relative_to(ws)).lower().replace("\\", "/"))
    return normalized


def _file_exists_in_workspace(ws_path: Path, file_path: str) -> bool:
    if not ws_path.exists():
        return False
    p = (ws_path / file_path).resolve()
    try:
        p.relative_to(ws_path.resolve())
    except ValueError:
        return False
    return p.exists()


def _wrap_handlers(raw_handlers, trace: list[ToolCallRecord], *, workspace_path: Path, max_search_without_edit: int = 8):
    read_counts: dict[str, int] = {}
    grep_counts: dict[str, int] = {}
    consecutive_search = 0
    wrapped = {}
    for name, handler in raw_handlers.items():
        def _make(name, handler):
            nonlocal consecutive_search
            def _wrapped(**kwargs):
                nonlocal consecutive_search
                try:
                    _print_tool_progress(len(trace) + 1, name, kwargs)

                    if name == "read_file":
                        path = str(kwargs.get("path", "")).strip().lower()
                        read_counts[path] = read_counts.get(path, 0) + 1
                        consecutive_search += 1
                        if read_counts[path] > 3:
                            return f"Error: eval guard blocked repeated read_file ({path} read {read_counts[path]} times). Apply a fix now."

                    elif name == "grep":
                        pattern = str(kwargs.get("pattern") or "")
                        key = pattern.strip().lower()
                        grep_counts[key] = grep_counts.get(key, 0) + 1
                        consecutive_search += 1
                        if _is_broad_grep(pattern):
                            return "Error: eval guard blocked broad grep pattern. Search for a specific symbol, function, class, error text, or config key."
                        if grep_counts[key] > 2:
                            return "Error: eval guard blocked repeated grep pattern. Use the previous results and apply a fix."

                    elif name == "glob":
                        consecutive_search += 1

                    elif name == "bash":
                        cmd = str(kwargs.get("command", "")).strip()
                        if _is_standalone_cd(cmd):
                            return "Error: eval guard blocked standalone cd. The current working directory is already the task workspace."
                        if "curl " in cmd.lower() or "invoke-webrequest" in cmd.lower() or "iwr " in cmd.lower():
                            return "Error: eval guard blocked curl/network download. Do not download external content."
                        lowered = cmd.lower()
                        if "with open(" in lowered or "read_text(" in lowered or "write_text(" in lowered or "read_bytes(" in lowered:
                            return "Error: eval guard blocked file I/O via bash. Use read_file/write_file/replace_in_file tools."
                        if "sed" in lowered and ("-i" in cmd or "--in-place" in cmd):
                            return "Error: eval guard blocked sed -i. Use replace_in_file instead."
                        if "git restore" in lowered or "git checkout" in lowered:
                            return "Error: eval guard blocked git revert commands. Do not revert your changes."

                    if name in {"read_file", "grep", "glob"} and consecutive_search > max_search_without_edit:
                        return "Error: eval guard detected a read/search loop. Apply a concrete fix now."

                    if name == "write_file":
                        path = kwargs.get("path") or kwargs.get("filePath") or ""
                        if not _file_exists_in_workspace(workspace_path, path):
                            return "Error: eval guard blocked creating a new file. Only modify existing repository files."
                        consecutive_search = 0

                    if name in {"replace_in_file", "apply_patch"}:
                        consecutive_search = 0

                    output = handler(**kwargs)
                    status = "error" if str(output).startswith("Error:") else "success"
                    trace.append(ToolCallRecord(name=name, input=dict(kwargs), status=status, output_preview=str(output)[:300]))
                    return output
                except Exception as exc:
                    trace.append(ToolCallRecord(name=name, input=dict(kwargs), status="error", output_preview=str(exc)[:300]))
                    raise
            return _wrapped
        wrapped[name] = _make(name, handler)
    return wrapped


class RealRepoFixupStrategy(EvalExecutionStrategy):
    def execute(self, task, *, settings, client, workspace_path, mcp_manager=None):
        task_settings = replace(
            settings,
            workdir=workspace_path,
            token_threshold=min(settings.token_threshold, 30000),
            keep_recent=min(settings.keep_recent, 1),
            summarize_tail_messages=min(settings.summarize_tail_messages, 2),
            tool_result_max_chars=min(settings.tool_result_max_chars, 4000),
        )
        tool_trace: list[ToolCallRecord] = []
        handlers, tools = build_tool_registry(task_settings, client, mcp_manager=mcp_manager)
        handlers, tools = _filter_eval_tools(handlers, tools)
        wrapped_handlers = _wrap_handlers(handlers, tool_trace, workspace_path=workspace_path)
        tracker = TokenTracker(model_id=task_settings.model_id)
        session = Session.empty(f"eval-{task.id}")
        session.title = task.id
        session.messages.append({"role": "user", "content": f"{_EVAL_EXECUTION_GUIDE}\n\n{task.prompt}"})
        system = f"{system_prompt(task_settings, mcp_tools=[])}\n\n{_system_guide()}"
        phase_summary: list[str] = []

        started_at = time.perf_counter()
        error = None
        try:
            max_requests = task.execution.max_requests
            diagnose_budget = int(task.execution.phase_limits.get("diagnose", 10) or 10)
            edit_budget = int(task.execution.phase_limits.get("edit", 20) or 20)
            verify_budget = int(task.execution.phase_limits.get("verify", max(1, max_requests - diagnose_budget - edit_budget)) or 1)
            diagnose_budget = max(1, min(diagnose_budget, max_requests - 2))
            edit_budget = max(1, min(edit_budget, max_requests - diagnose_budget - 1))
            verify_budget = max(1, min(verify_budget, max_requests - diagnose_budget - edit_budget))

            session.messages.append({"role": "user", "content": _diagnose_prompt()})
            phase_summary.append(f"diagnose: budget={diagnose_budget}")
            agent_loop(
                session,
                settings=task_settings,
                client=client,
                system=system,
                tool_handlers=_make_diagnose_handlers(wrapped_handlers),
                tools=_make_diagnose_tools(tools),
                console=None,
                tracker=tracker,
                max_requests=diagnose_budget,
            )

            session.messages.append({"role": "user", "content": _edit_prompt()})
            phase_summary.append(f"edit: budget={edit_budget}")
            edit_start = len(tool_trace)
            agent_loop(
                session,
                settings=task_settings,
                client=client,
                system=system,
                tool_handlers=wrapped_handlers,
                tools=tools,
                console=None,
                tracker=tracker,
                max_requests=diagnose_budget + edit_budget,
            )
            if not _has_edit_calls(tool_trace, edit_start):
                phase_summary.append("edit: no edit tool detected")
            else:
                phase_summary.append("edit: progress detected")

            session.messages.append({"role": "user", "content": _verify_prompt()})
            phase_summary.append(f"verify: budget={verify_budget}")
            verify_start = len(tool_trace)
            agent_loop(
                session,
                settings=task_settings,
                client=client,
                system=system,
                tool_handlers=wrapped_handlers,
                tools=tools,
                console=None,
                tracker=tracker,
                max_requests=diagnose_budget + edit_budget + verify_budget,
            )
            if not _has_pytest_call(tool_trace, verify_start):
                phase_summary.append("verify: no pytest detected")
            else:
                phase_summary.append("verify: pytest detected")
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
            phase_summary.append(f"phase_failed: {type(exc).__name__}")
        else:
            phase_summary.append("verify: completed")

        duration_ms = int((time.perf_counter() - started_at) * 1000)
        return TaskExecutionResult(
            workspace_path=workspace_path,
            final_answer=_extract_final_answer(session),
            tool_calls=tool_trace,
            request_count=tracker.request_count,
            input_tokens=tracker.input_tokens,
            output_tokens=tracker.output_tokens,
            duration_ms=duration_ms,
            error=error,
            strategy=task.execution.strategy,
            failure_category=_classify_failure_category(error),
            phase_summary=phase_summary,
        )
