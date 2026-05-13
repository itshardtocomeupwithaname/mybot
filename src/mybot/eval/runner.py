from __future__ import annotations

from mybot.eval.checks import run_checks
from mybot.eval.models import EvalContext, EvalRunResult, EvalSummary, TaskResult
from mybot.eval.setup import detect_modified_files, prepare_task_workspace, snapshot_workspace_files
from mybot.eval.strategies import get_strategy


def run_task(task, *, settings, client, run_root, selected_suites, selected_tasks, mcp_manager=None) -> TaskResult:
    workspace_path = prepare_task_workspace(task, run_root)
    before = snapshot_workspace_files(workspace_path)
    execution = _dispatch_task(task, settings=settings, client=client, workspace_path=workspace_path, mcp_manager=mcp_manager)
    after = snapshot_workspace_files(workspace_path)
    modified_files = detect_modified_files(before, after)
    context = EvalContext(
        task=task,
        run_root=run_root,
        workspace_path=workspace_path,
        final_answer=execution.final_answer,
        tool_calls=execution.tool_calls,
        modified_files=modified_files,
        request_count=execution.request_count,
        input_tokens=execution.input_tokens,
        output_tokens=execution.output_tokens,
        error=execution.error,
    )
    checks = run_checks(task, context)
    score = sum(1 for check in checks if check.passed)
    success = execution.error is None and all(check.passed for check in checks)
    return TaskResult(
        task_id=task.id,
        title=task.title,
        suite=task.suite,
        task_type=task.task_type,
        success=success,
        score=score,
        max_score=len(checks),
        duration_ms=execution.duration_ms,
        request_count=execution.request_count,
        input_tokens=execution.input_tokens,
        output_tokens=execution.output_tokens,
        final_answer=execution.final_answer,
        error=execution.error,
        workspace_path=str(workspace_path),
        tool_calls=execution.tool_calls,
        checks=checks,
        modified_files=modified_files,
        strategy=execution.strategy,
        failure_category=execution.failure_category,
        phase_summary=execution.phase_summary,
    )


def run_tasks(tasks, *, settings, client, run_root, started_at, selected_suites, selected_tasks, mcp_manager=None) -> EvalRunResult:
    results = [
        run_task(
            task,
            settings=settings,
            client=client,
            run_root=run_root,
            selected_suites=selected_suites,
            selected_tasks=selected_tasks,
            mcp_manager=mcp_manager,
        )
        for task in tasks
    ]
    summary = build_summary(results)
    return EvalRunResult(
        run_id="",
        started_at=started_at.isoformat(),
        provider=settings.api_type,
        model_id=settings.model_id,
        selected_suites=list(selected_suites),
        selected_tasks=list(selected_tasks),
        summary=summary,
        results=results,
    )


def build_summary(results) -> EvalSummary:
    total = len(results)
    passed = sum(1 for result in results if result.success)
    failed = total - passed
    return EvalSummary(
        total=total,
        passed=passed,
        failed=failed,
        avg_score=(sum(result.score / result.max_score for result in results) / total) if total else 0.0,
        avg_requests=(sum(result.request_count for result in results) / total) if total else 0.0,
        avg_duration_ms=(sum(result.duration_ms for result in results) / total) if total else 0.0,
    )


def _dispatch_task(task, *, settings, client, workspace_path, mcp_manager=None):
    strategy = get_strategy(task.execution.strategy)
    return strategy.execute(
        task,
        settings=settings,
        client=client,
        workspace_path=workspace_path,
        mcp_manager=mcp_manager,
    )
