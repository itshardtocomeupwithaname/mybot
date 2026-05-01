from pathlib import Path

from mybot.eval import cli
from mybot.eval.models import EvalRunResult, EvalSummary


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
