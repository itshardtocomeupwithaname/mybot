from pathlib import Path

from mybot.eval.loader import load_task
from mybot.eval.models import TaskExecutionResult, ToolCallRecord
from mybot.eval.runner import build_summary, run_task


def test_build_summary_aggregates_results():
    class Result:
        def __init__(self, success, score, max_score, request_count, duration_ms):
            self.success = success
            self.score = score
            self.max_score = max_score
            self.request_count = request_count
            self.duration_ms = duration_ms

    summary = build_summary([
        Result(True, 2, 2, 1, 100),
        Result(False, 1, 2, 3, 300),
    ])
    assert summary.total == 2
    assert summary.passed == 1
    assert summary.failed == 1
    assert summary.avg_requests == 2.0


def test_run_task_uses_dispatch_and_checks(monkeypatch, tmp_path: Path, settings):
    task_json = Path(__file__).resolve().parents[2] / "eval" / "suites" / "tool_use" / "targeted_patch" / "task.json"
    task = load_task(task_json)

    def fake_dispatch(task, *, settings, client, workspace_path, mcp_manager=None, planning_enabled=False):
        (workspace_path / "app.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
        return TaskExecutionResult(
            workspace_path=workspace_path,
            final_answer="done",
            tool_calls=[ToolCallRecord(name="read_file", input={"path": "app.py"}, status="success", output_preview="ok")],
            request_count=1,
            input_tokens=10,
            output_tokens=12,
            duration_ms=50,
            error=None,
        )

    monkeypatch.setattr("mybot.eval.runner._dispatch_task", fake_dispatch)
    result = run_task(task, settings=settings, client=object(), run_root=tmp_path, selected_suites=[], selected_tasks=[])
    assert result.task_id == "targeted_patch"
    assert result.success is True
    assert "app.py" in result.modified_files
