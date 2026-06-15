from __future__ import annotations

import time
from dataclasses import replace

from mybot.runtime.agent import agent_loop
from mybot.app.config import Settings
from mybot.app.prompt import system_prompt
from mybot.eval.models import TaskExecutionResult, ToolCallRecord
from mybot.sessions import Session
from mybot.runtime.token_tracker import TokenTracker
from mybot.tools.definitions import build_tool_registry


_ALLOWED_EVAL_TOOLS = {
    "apply_patch",
    "bash",
    "glob",
    "grep",
    "read_file",
    "replace_in_file",
    "write_file",
}


_EVAL_EXECUTION_GUIDE = """
你正在执行自动评测任务。请采用最短收敛路径完成任务：

1. 当前工作目录已经是任务工作区 / 仓库根目录；不要执行单独的 `cd` 命令。
2. 先读 `SPEC.md` / `ISSUE.md`、相关源码和测试文件，不要反复列目录。
3. 不要使用联网搜索、网页抓取、子代理、用户画像或截图/电脑控制类工具；评测必须只基于本地任务文件和仓库源码。
4. 优先用 `read_file` 理解代码，不要用 `bash` 重复打印文件内容或做目录探测。
5. 不要用 `bash` 读取源码文件内容，尤其是不要用 `type`、`cat`、`Get-Content` 等命令；直接使用 `read_file`。
6. 不要创建与验收无关的临时文件、探测文件、日志文件或 listing 文件。
7. 一旦能定位具体 bug，就直接修改代码，而不是继续泛化搜索。
8. 若第一次 smoke test 失败，请根据失败断言直接修复对应代码路径。
9. 不要重复读取同一批文件很多次；不要做与验收无关的探索。
10. 完成后运行必要检查，并在通过后只回复 `done`。
11. 默认使用任务 prompt 的语言回复；如果任务是中文，优先使用中文。
""".strip()

def _eval_system_guide(task) -> str:
    lines = [
        "# Eval execution rules",
        "",
        "- Use the shortest path to passing checks.",
        "- The current working directory is already the task workspace / repository root. Never run a standalone `cd` command.",
        "- Use relative paths unless a tool explicitly requires otherwise.",
        "- Do not use web_search, web_fetch, run_subagent, user-profile tools, skills tools, screenshot tools, or computer-control tools.",
        "- Solve the eval only from local task files and repository source code.",
        "- Read files with read_file; do not use bash for repeated file viewing or directory probing.",
        "- Do not create probe, listing, debug, or temporary files unless the task explicitly requires them.",
        "- After you have enough context, modify code directly instead of continuing broad exploration.",
        "- Re-run the relevant smoke or verification command only when it helps validate a concrete fix.",
        "- When all checks should pass, reply with exactly `done`.",
        "- EFFICIENCY: Read each file at most once. Do not re-read files you already read or wrote.",
        "- EFFICIENCY: Do not glob/grep the same pattern multiple times. Cache what you learn.",
        "- EFFICIENCY: Fix bugs directly from the first read. Do not re-read to confirm.",
    ]
    return "\n".join(lines).strip()


def run_workspace_task(task, *, settings: Settings, client, workspace_path, mcp_manager=None) -> TaskExecutionResult:
    # Eval tasks benefit from more aggressive context control than interactive use.
    # This keeps long-running fixup tasks from repeatedly carrying large failed
    # command outputs and oversized recent tool results across many retries.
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
    wrapped_handlers = _wrap_handlers(handlers, tool_trace)
    tracker = TokenTracker(model_id=task_settings.model_id)
    session = Session.empty(f"eval-{task.id}")
    session.title = task.id
    session.messages.append({"role": "user", "content": f"{_EVAL_EXECUTION_GUIDE}\n\n{task.prompt}"})
    system = f"{system_prompt(task_settings, mcp_tools=[])}\n\n{_eval_system_guide(task)}"

    started_at = time.perf_counter()
    error = None
    try:
        agent_loop(
            session,
            settings=task_settings,
            client=client,
            system=system,
            tool_handlers=wrapped_handlers,
            tools=tools,
            console=None,
            tracker=tracker,
            max_requests=task.execution.max_requests,
        )
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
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
    )


def _filter_eval_tools(handlers, tools):
    filtered_handlers = {name: handler for name, handler in handlers.items() if name in _ALLOWED_EVAL_TOOLS}
    filtered_tools = [tool for tool in tools if str(tool.get("name") or "") in _ALLOWED_EVAL_TOOLS]
    return filtered_handlers, filtered_tools


def _is_standalone_cd(command: str) -> bool:
    cmd = command.strip()
    lowered = cmd.lower()
    if lowered in {"cd", "chdir"}:
        return True
    if not (lowered.startswith("cd ") or lowered.startswith("chdir ")):
        return False
    separators = ("&&", ";", "|", "\n", "`n")
    return not any(sep in cmd for sep in separators)


def _wrap_handlers(raw_handlers, trace: list[ToolCallRecord]):
    seen_file_views: set[str] = set()
    read_counts: dict[str, int] = {}
    wrapped = {}
    for name, handler in raw_handlers.items():
        def _make(name, handler):
            def _wrapped(**kwargs):
                try:
                    _print_tool_progress(len(trace) + 1, name, kwargs)
                    if name == "read_file":
                        path = str(kwargs.get("path", "")).strip().lower()
                        read_counts[path] = read_counts.get(path, 0) + 1
                        if read_counts[path] > 4:
                            return f"Error: eval guard blocked repeated read_file ({path} read {read_counts[path]} times). Move on to implementation or verification."

                    if name == "bash":
                        cmd = str(kwargs.get("command", "")).strip()
                        if _is_standalone_cd(cmd):
                            return "Error: eval guard blocked standalone cd. The current working directory is already the task workspace."
                        lower = cmd.lower()
                        is_type_view = lower.startswith("type ") or lower.startswith("cmd /c type ")
                        is_probe_script = lower.startswith("python -c") and (
                            "read_text" in lower or "os.listdir" in lower or "rglob" in lower or "get-content" in lower
                        )
                        if is_type_view or is_probe_script:
                            normalized = lower
                            if is_type_view:
                                bare = cmd
                                for prefix in ("cmd /c type ", "cmd /c type\t", "type "):
                                    if bare.lower().startswith(prefix.lower()):
                                        bare = bare[len(prefix):]
                                        break
                                bare = bare.split("2>nul")[0].split("2>&1")[0].split(">")[0].split("|")[0].strip()
                                normalized = f"type:{bare.lower()}"
                            if normalized in seen_file_views:
                                return f"Error: eval guard blocked repeated bash file-viewing command: {cmd}"
                            seen_file_views.add(normalized)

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


def _print_tool_progress(index: int, name: str, kwargs: dict) -> None:
    detail = ""
    if name == "read_file":
        detail = str(kwargs.get("path") or "")
    elif name == "grep":
        detail = str(kwargs.get("pattern") or "")[:80]
    elif name == "glob":
        detail = str(kwargs.get("pattern") or "")[:80]
    elif name == "bash":
        detail = str(kwargs.get("command") or "")[:100]
    elif name in ("write_file", "replace_in_file", "apply_patch"):
        detail = str(kwargs.get("path") or kwargs.get("filePath") or "")[:100]
    suffix = f" {detail}" if detail else ""
    print(f"    tool[{index}]: {name}{suffix}", flush=True)


def _extract_final_answer(session: Session) -> str:
    if not session.messages:
        return ""
    content = session.messages[-1].get("content")
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        texts = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                texts.append(str(block.get("text") or ""))
        return "\n".join(text.strip() for text in texts if text.strip()).strip()
    return str(content).strip()


def _classify_failure_category(error: str | None) -> str | None:
    if not error:
        return None
    lowered = error.lower()
    if "ratelimit" in lowered or "cooling down" in lowered or "429" in lowered:
        return "provider_rate_limit"
    if "503" in lowered or "internalservererror" in lowered or "internal_error" in lowered:
        return "provider_internal_error"
    if "request limit reached" in lowered:
        return "request_limit"
    if "timeout" in lowered:
        return "timeout"
    return "runtime_error"
