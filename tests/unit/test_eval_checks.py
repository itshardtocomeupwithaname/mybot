from pathlib import Path

from mybot.eval.checks import run_check
from mybot.eval.models import CheckSpec, EvalContext, EvalTask, ExecutionConfig, ToolCallRecord


def _task(tmp_path: Path) -> EvalTask:
    return EvalTask(
        id="demo",
        title="Demo",
        suite="tool_use",
        task_type="repo_inspect_task",
        prompt="demo",
        task_dir=tmp_path,
        workspace_target_dir="eval_runs/demo",
        seed_copy_from=None,
        execution=ExecutionConfig(
            strategy="inspect_only",
            max_requests=10,
            phase_limits={},
            allow_replan=False,
            replan_limit=0,
            guard_profile="inspect",
        ),
        checks=[],
    )


def _context(tmp_path: Path) -> EvalContext:
    run_root = tmp_path
    workspace = tmp_path / "eval_runs" / "demo"
    workspace.mkdir(parents=True)
    (workspace / "answer.txt").write_text("hello world\n", encoding="utf-8")
    return EvalContext(
        task=_task(tmp_path),
        run_root=run_root,
        workspace_path=workspace,
        final_answer="done after reading files",
        tool_calls=[ToolCallRecord(name="read_file", input={"path": "x"}, status="success", output_preview="ok")],
        modified_files=["app.py"],
        request_count=1,
        input_tokens=10,
        output_tokens=20,
        error=None,
    )


def test_answer_contains_and_tool_checks(tmp_path: Path):
    context = _context(tmp_path)
    answer = run_check(CheckSpec(type="answer_contains", raw={"type": "answer_contains", "values": ["done"]}), context)
    tool = run_check(CheckSpec(type="tool_any_of", raw={"type": "tool_any_of", "values": ["read_file"]}), context)
    assert answer.passed is True
    assert tool.passed is True


def test_file_contains_and_modified_scope_checks(tmp_path: Path):
    context = _context(tmp_path)
    file_check = run_check(
        CheckSpec(type="file_contains", raw={"type": "file_contains", "path": "answer.txt", "text": "hello"}),
        context,
    )
    modified_check = run_check(
        CheckSpec(type="modified_files_only", raw={"type": "modified_files_only", "paths": ["app.py"]}),
        context,
    )
    assert file_check.passed is True
    assert modified_check.passed is True
