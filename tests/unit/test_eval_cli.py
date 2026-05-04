from pathlib import Path

from mybot.eval import cli
from mybot.eval.models import CheckResult, EvalRunResult, EvalSummary, TaskResult, ToolCallRecord


def test_eval_cli_main_writes_reports(monkeypatch, tmp_path: Path, settings):
    tasks_root = Path(__file__).resolve().parents[2] / "eval" / "suites"
    output_dir = tmp_path / "results"

    monkeypatch.setattr(cli, "load_settings", lambda config: settings)
    monkeypatch.setattr(cli, "create_llm_client", lambda settings: object())

    def fake_run_tasks(tasks, **kwargs):
        return EvalRunResult(
            run_id="",
            started_at="2026-05-01T00:00:00+08:00",
            provider="anthropic",
            model_id="fake-model",
            selected_suites=[],
            selected_tasks=[],
            summary=EvalSummary(total=1, passed=1, failed=0, avg_score=1.0, avg_requests=1.0, avg_duration_ms=10.0),
            results=[],
        )

    monkeypatch.setattr(cli, "run_tasks", fake_run_tasks)
    code = cli.main([
        "--tasks-root", str(tasks_root),
        "--output-dir", str(output_dir),
        "--suite", "tool_use",
    ])
    assert code == 0
    reports = list(output_dir.glob("*/report.json"))
    assert len(reports) == 1
    run_dir = reports[0].parent.name
    assert "fake-model" in run_dir
    assert len(run_dir.split("-")) >= 4
def test_eval_cli_uses_isolated_run_root(monkeypatch, tmp_path: Path, settings):
    tasks_root = Path(__file__).resolve().parents[2] / "eval" / "suites"
    output_dir = tmp_path / "results"
    captured = {}

    monkeypatch.setattr(cli, "load_settings", lambda config: settings)
    monkeypatch.setattr(cli, "create_llm_client", lambda settings: object())

    def fake_run_tasks(tasks, **kwargs):
        captured["run_root"] = kwargs["run_root"]
        return EvalRunResult(
            run_id="",
            started_at="2026-05-01T00:00:00+08:00",
            provider="anthropic",
            model_id="fake-model",
            selected_suites=[],
            selected_tasks=[],
            summary=EvalSummary(total=1, passed=1, failed=0, avg_score=1.0, avg_requests=1.0, avg_duration_ms=10.0),
            results=[],
        )

    monkeypatch.setattr(cli, "run_tasks", fake_run_tasks)
    code = cli.main([
        "--tasks-root", str(tasks_root),
        "--output-dir", str(output_dir),
        "--task-id", "targeted_patch",
    ])
    assert code == 0
    run_root = Path(captured["run_root"])
    assert run_root.parent.name == "eval_runs"
    assert run_root.parent.parent == cli.DEFAULT_WORKDIR


def test_eval_report_includes_phase_summary(monkeypatch, tmp_path: Path, settings):
    tasks_root = Path(__file__).resolve().parents[2] / "eval" / "suites"
    output_dir = tmp_path / "results"

    monkeypatch.setattr(cli, "load_settings", lambda config: settings)
    monkeypatch.setattr(cli, "create_llm_client", lambda settings: object())

    def fake_run_tasks(tasks, **kwargs):
        return EvalRunResult(
            run_id="",
            started_at="2026-05-01T00:00:00+08:00",
            provider="anthropic",
            model_id="fake-model",
            selected_suites=[],
            selected_tasks=[],
            summary=EvalSummary(total=1, passed=0, failed=1, avg_score=0.5, avg_requests=2.0, avg_duration_ms=10.0),
            results=[
                TaskResult(
                    task_id="demo",
                    title="Demo",
                    suite="workspace_fixup",
                    task_type="workspace_task",
                    success=False,
                    score=1,
                    max_score=2,
                    duration_ms=10,
                    request_count=2,
                    input_tokens=10,
                    output_tokens=5,
                    final_answer="",
                    error="RuntimeError: no_edit_progress",
                    workspace_path="demo",
                    tool_calls=[ToolCallRecord(name="read_file", input={"path": "SPEC.md"}, status="success", output_preview="ok")],
                    checks=[CheckResult(name="answer_contains", type="answer_contains", passed=False, detail="missing: done")],
                    modified_files=[],
                    strategy="plan_then_execute_fixup",
                    failure_category="request_limit",
                    phase_summary=["plan: success (3 steps)", "diagnose: budget=6", "phase_failed: RuntimeError"],
                )
            ],
        )

    monkeypatch.setattr(cli, "run_tasks", fake_run_tasks)
    code = cli.main([
        "--tasks-root", str(tasks_root),
        "--output-dir", str(output_dir),
        "--suite", "workspace_fixup",
    ])
    assert code == 1
    report = next(output_dir.glob("*/report.md")).read_text(encoding="utf-8")
    assert "failure_category: `request_limit`" in report
    assert "phase_summary:" in report
    assert "plan: success (3 steps)" in report
