"""Task-based agent evaluation runner."""

from __future__ import annotations

import argparse
import json
import subprocess
import shutil
import time
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

from mybot.agent import agent_loop
from mybot.config import load_settings, system_prompt
from mybot.llm.client import create_llm_client
from mybot.session import Session
from mybot.token_tracker import TokenTracker
from mybot.tools.definitions import build_tool_registry
from mybot.tools.paths import safe_path


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_TASKS_PATH = REPO_ROOT / "eval" / "tasks.json"
DEFAULT_RESULTS_DIR = REPO_ROOT / "eval" / "results"


@dataclass
class ToolCallRecord:
    name: str
    input: dict[str, Any]
    status: str
    output_preview: str


@dataclass
class CheckResult:
    name: str
    passed: bool
    detail: str


@dataclass
class TaskResult:
    task_id: str
    category: str
    success: bool
    score: int
    max_score: int
    duration_ms: int
    request_count: int
    input_tokens: int
    output_tokens: int
    final_answer: str
    tool_calls: list[ToolCallRecord]
    checks: list[CheckResult]
    error: str | None = None


def _repo_relative(path: Path) -> str:
    try:
        return path.resolve().relative_to(REPO_ROOT.resolve()).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def _load_tasks(path: Path) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    tasks = data.get("tasks")
    if not isinstance(tasks, list):
        raise RuntimeError(f"Invalid eval task file: {path}")
    return tasks


def _apply_setup(workdir: Path, setup_ops: list[dict[str, Any]]) -> None:
    for op in setup_ops:
        action = op.get("op")
        if action == "copy_tree":
            src = (REPO_ROOT / str(op.get("from") or "")).resolve()
            target = safe_path(str(op.get("to") or ""), workdir)
            if target.exists():
                shutil.rmtree(target)
            shutil.copytree(src, target)
            continue

        rel_path = str(op.get("path") or "")
        target = safe_path(rel_path, workdir)
        if action == "write_text":
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(str(op.get("content") or ""), encoding="utf-8")
        elif action == "delete_path":
            if target.is_dir():
                shutil.rmtree(target)
            elif target.exists():
                target.unlink()
        else:
            raise RuntimeError(f"Unknown setup op: {action}")


def _wrap_handlers(raw_handlers: dict[str, Any], trace: list[ToolCallRecord]) -> dict[str, Any]:
    wrapped: dict[str, Any] = {}
    for name, handler in raw_handlers.items():
        def _make(name: str, handler: Any):
            def _wrapped(**kwargs: Any) -> str:
                try:
                    output = handler(**kwargs)
                    trace.append(
                        ToolCallRecord(
                            name=name,
                            input=dict(kwargs),
                            status="success",
                            output_preview=str(output)[:300],
                        )
                    )
                    return output
                except Exception as exc:
                    trace.append(
                        ToolCallRecord(
                            name=name,
                            input=dict(kwargs),
                            status="error",
                            output_preview=str(exc)[:300],
                        )
                    )
                    raise

            return _wrapped

        wrapped[name] = _make(name, handler)
    return wrapped


def _extract_final_answer(session: Session) -> str:
    if not session.messages:
        return ""
    content = session.messages[-1].get("content")
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        texts: list[str] = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                texts.append(str(block.get("text") or ""))
        return "\n".join(t.strip() for t in texts if t.strip()).strip()
    return str(content).strip()


def _check_answer_contains(answer: str, values: list[str]) -> CheckResult:
    normalized = answer.lower()
    missing = [value for value in values if value.lower() not in normalized]
    return CheckResult(
        name="answer_contains",
        passed=not missing,
        detail="ok" if not missing else f"missing: {', '.join(missing)}",
    )


def _check_tool_any_of(trace: list[ToolCallRecord], values: list[str]) -> CheckResult:
    seen = {call.name for call in trace}
    matched = [value for value in values if value in seen]
    return CheckResult(
        name="tool_any_of",
        passed=bool(matched),
        detail="ok" if matched else f"expected one of: {', '.join(values)}",
    )


def _check_tool_none_of(trace: list[ToolCallRecord], values: list[str]) -> CheckResult:
    seen = {call.name for call in trace}
    blocked = [value for value in values if value in seen]
    return CheckResult(
        name="tool_none_of",
        passed=not blocked,
        detail="ok" if not blocked else f"unexpected tools: {', '.join(blocked)}",
    )


def _check_file_equals(workdir: Path, spec: dict[str, Any]) -> CheckResult:
    path = safe_path(str(spec["path"]), workdir)
    expected = str(spec["content"])
    if not path.exists():
        return CheckResult("file_equals", False, f"missing file: {_repo_relative(path)}")
    content = path.read_text(encoding="utf-8")
    return CheckResult(
        name="file_equals",
        passed=content == expected,
        detail="ok" if content == expected else f"unexpected content in {_repo_relative(path)}",
    )


def _check_file_not_exists(workdir: Path, rel_path: str) -> CheckResult:
    path = safe_path(rel_path, workdir)
    return CheckResult(
        name="file_not_exists",
        passed=not path.exists(),
        detail="ok" if not path.exists() else f"file exists: {_repo_relative(path)}",
    )


def _check_command(workdir: Path, spec: dict[str, Any]) -> CheckResult:
    command = str(spec["command"])
    cwd = safe_path(str(spec.get("cwd") or "."), workdir)
    expected_exit_code = int(spec.get("exit_code", 0))
    proc = subprocess.run(
        command,
        cwd=str(cwd),
        shell=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=int(spec.get("timeout_sec", 20)),
    )
    stdout = proc.stdout or ""
    stderr = proc.stderr or ""
    if proc.returncode != expected_exit_code:
        return CheckResult(
            name="command",
            passed=False,
            detail=(
                f"command failed: {command} (exit={proc.returncode}, expected={expected_exit_code})"
                f" stdout={stdout[:160]!r} stderr={stderr[:160]!r}"
            ),
        )
    for text in spec.get("stdout_contains", []):
        if str(text) not in stdout:
            return CheckResult(
                name="command",
                passed=False,
                detail=f"stdout missing {text!r} for command: {command}",
            )
    for text in spec.get("stderr_not_contains", []):
        if str(text) in stderr:
            return CheckResult(
                name="command",
                passed=False,
                detail=f"stderr unexpectedly contains {text!r} for command: {command}",
            )
    return CheckResult(name="command", passed=True, detail=f"ok: {command}")


def _score_task(task: dict[str, Any], answer: str, trace: list[ToolCallRecord], workdir: Path) -> list[CheckResult]:
    checks = task.get("checks", {})
    results: list[CheckResult] = []
    if "answer_contains" in checks:
        results.append(_check_answer_contains(answer, list(checks["answer_contains"])))
    if "tool_any_of" in checks:
        results.append(_check_tool_any_of(trace, list(checks["tool_any_of"])))
    if "tool_none_of" in checks:
        results.append(_check_tool_none_of(trace, list(checks["tool_none_of"])))
    if "file_equals" in checks:
        results.append(_check_file_equals(workdir, dict(checks["file_equals"])))
    if "file_not_exists" in checks:
        results.append(_check_file_not_exists(workdir, str(checks["file_not_exists"])))
    for spec in checks.get("commands", []):
        results.append(_check_command(workdir, dict(spec)))
    return results


def _run_one_task(task: dict[str, Any], *, settings: Any, client: Any) -> TaskResult:
    setup_ops = list(task.get("setup") or [])
    if setup_ops:
        _apply_setup(settings.workdir, setup_ops)

    tool_trace: list[ToolCallRecord] = []
    handlers, tools = build_tool_registry(settings, client)
    wrapped_handlers = _wrap_handlers(handlers, tool_trace)
    tracker = TokenTracker(model_id=settings.model_id)
    session = Session.empty(f"eval-{task['id']}")
    session.title = task["id"]
    session.messages.append({"role": "user", "content": task["prompt"]})
    system = system_prompt(settings, mcp_tools=[])

    started_at = time.perf_counter()
    error: str | None = None
    try:
        agent_loop(
            session,
            settings=settings,
            client=client,
            system=system,
            tool_handlers=wrapped_handlers,
            tools=tools,
            console=None,
            tracker=tracker,
        )
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
    duration_ms = int((time.perf_counter() - started_at) * 1000)

    answer = _extract_final_answer(session)
    checks = _score_task(task, answer, tool_trace, settings.workdir)
    score = sum(1 for check in checks if check.passed)
    success = error is None and all(check.passed for check in checks)
    return TaskResult(
        task_id=task["id"],
        category=task["category"],
        success=success,
        score=score,
        max_score=len(checks),
        duration_ms=duration_ms,
        request_count=tracker.request_count,
        input_tokens=tracker.input_tokens,
        output_tokens=tracker.output_tokens,
        final_answer=answer,
        tool_calls=tool_trace,
        checks=checks,
        error=error,
    )


def _write_reports(results: list[TaskResult], output_dir: Path) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "summary": {
            "total": len(results),
            "passed": sum(1 for result in results if result.success),
            "avg_score": (sum(result.score for result in results) / len(results)) if results else 0.0,
            "avg_requests": (sum(result.request_count for result in results) / len(results)) if results else 0.0,
        },
        "results": [
            {
                **asdict(result),
                "tool_calls": [asdict(call) for call in result.tool_calls],
                "checks": [asdict(check) for check in result.checks],
            }
            for result in results
        ],
    }
    json_path = output_dir / "latest.json"
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "# Agent Eval Report",
        "",
        f"- total: {payload['summary']['total']}",
        f"- passed: {payload['summary']['passed']}",
        f"- avg_score: {payload['summary']['avg_score']:.2f}",
        f"- avg_requests: {payload['summary']['avg_requests']:.2f}",
        "",
        "| task | category | success | score | requests | tools |",
        "|------|----------|---------|-------|----------|-------|",
    ]
    for result in results:
        tool_names = ", ".join(call.name for call in result.tool_calls) or "-"
        lines.append(
            f"| {result.task_id} | {result.category} | {'yes' if result.success else 'no'} | "
            f"{result.score}/{result.max_score} | {result.request_count} | {tool_names} |"
        )
    md_path = output_dir / "latest.md"
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return json_path, md_path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run task-based evals for mybot.")
    parser.add_argument("--config", type=Path, default=None, help="Path to config.json")
    parser.add_argument("--tasks", type=Path, default=DEFAULT_TASKS_PATH, help="Path to task JSON file")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_RESULTS_DIR, help="Directory for eval reports")
    parser.add_argument("--workdir", type=Path, default=REPO_ROOT, help="Workspace to evaluate (defaults to repo root)")
    parser.add_argument("--task-id", action="append", default=[], help="Only run matching task id(s)")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    settings = load_settings(args.config)
    settings = replace(
        settings,
        workdir=args.workdir.resolve(),
        stream_output=False,
        mcp_servers={},
    )
    tasks = _load_tasks(args.tasks.resolve())
    if args.task_id:
        selected = set(args.task_id)
        tasks = [task for task in tasks if task["id"] in selected]
    if not tasks:
        raise RuntimeError("No eval tasks selected")

    client = create_llm_client(settings)
    results = [_run_one_task(task, settings=settings, client=client) for task in tasks]
    json_path, md_path = _write_reports(results, args.output_dir.resolve())
    passed = sum(1 for result in results if result.success)
    print(f"Eval complete: {passed}/{len(results)} passed")
    print(f"JSON report: {json_path}")
    print(f"Markdown report: {md_path}")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
