from pathlib import Path

from mybot.eval.loader import load_task
from mybot.eval.models import TaskExecutionResult, ToolCallRecord
from mybot.eval.runner import build_summary, run_task
from mybot.eval.strategies.fixup_strict import _approved_plan_prompt, _build_eval_plan
from mybot.eval.strategies.fixup_strict import FixupStrictStrategy
from mybot.eval.strategies.plan_then_execute import PlanThenExecuteStrategy
from mybot.planning.planner import AgentPlan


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
            phase_summary=["execute: completed"],
        )

    monkeypatch.setattr("mybot.eval.runner._dispatch_task", fake_dispatch)
    result = run_task(task, settings=settings, client=object(), run_root=tmp_path, selected_suites=[], selected_tasks=[])
    assert result.task_id == "targeted_patch"
    assert result.success is True
    assert "app.py" in result.modified_files
    assert result.phase_summary == ["execute: completed"]


def test_build_eval_plan_only_for_fixup(monkeypatch, settings):
    task_json = Path(__file__).resolve().parents[2] / "eval" / "suites" / "workspace_fixup" / "contacts_api_fixup" / "task.json"
    task = load_task(task_json)

    dummy_plan = AgentPlan(goal="x", steps=[], risk_notes=[])

    monkeypatch.setattr("mybot.eval.strategies.fixup_strict.create_plan", lambda *args, **kwargs: dummy_plan)
    monkeypatch.setattr("mybot.eval.strategies.fixup_strict.format_plan_for_system", lambda plan: "## Current Plan\n\nGoal:\nfix")

    plan = _build_eval_plan(task, settings, client=object())
    assert plan == dummy_plan
    assert "## Approved Plan" in _approved_plan_prompt(plan)


def test_fixup_strategy_reports_phase_summary(monkeypatch, tmp_path: Path, settings):
    task = load_task(Path(__file__).resolve().parents[2] / "eval" / "suites" / "workspace_fixup" / "contacts_api_fixup" / "task.json")
    workspace = tmp_path / "workspace"
    workspace.mkdir(exist_ok=True)

    monkeypatch.setattr("mybot.eval.strategies.fixup_strict.build_tool_registry", lambda *args, **kwargs: ({}, []))
    monkeypatch.setattr("mybot.eval.strategies.fixup_strict._build_eval_plan", lambda *args, **kwargs: None)
    monkeypatch.setattr("mybot.eval.strategies.fixup_strict._has_edit_calls", lambda *args, **kwargs: True)

    calls = {"count": 0}

    def fake_agent_loop(*args, **kwargs):
        calls["count"] += 1

    monkeypatch.setattr("mybot.eval.strategies.fixup_strict.agent_loop", fake_agent_loop)
    result = FixupStrictStrategy().execute(task, settings=settings, client=object(), workspace_path=workspace)
    assert calls["count"] == 3
    assert result.phase_summary[0] == "plan: skipped"
    assert result.phase_summary[1].startswith("diagnose: budget=")
    assert result.phase_summary[2].startswith("edit: budget=")
    assert result.phase_summary[3] in {"edit: skipped", "edit: progress detected"}
    assert result.phase_summary[4].startswith("verify: budget=")
    assert result.phase_summary[5] == "verify: completed"


def test_build_strategy_reports_phase_summary(monkeypatch, tmp_path: Path, settings):
    task = load_task(Path(__file__).resolve().parents[2] / "eval" / "suites" / "workspace_build" / "simple_api_build" / "task.json")
    workspace = tmp_path / "workspace-build"
    workspace.mkdir(exist_ok=True)

    monkeypatch.setattr("mybot.eval.strategies.plan_then_execute.build_tool_registry", lambda *args, **kwargs: ({}, []))
    monkeypatch.setattr("mybot.eval.strategies.plan_then_execute._build_eval_plan", lambda *args, **kwargs: None)
    monkeypatch.setattr("mybot.eval.strategies.plan_then_execute._has_required_file_work", lambda *args, **kwargs: True)
    monkeypatch.setattr("mybot.eval.strategies.plan_then_execute._has_useful_progress", lambda *args, **kwargs: True)

    calls = {"count": 0}

    def fake_agent_loop(*args, **kwargs):
        calls["count"] += 1

    monkeypatch.setattr("mybot.eval.strategies.plan_then_execute.agent_loop", fake_agent_loop)
    result = PlanThenExecuteStrategy().execute(task, settings=settings, client=object(), workspace_path=workspace)
    assert calls["count"] == 3
    assert result.phase_summary[0] == "plan: skipped"
    assert result.phase_summary[1].startswith("scaffold: budget=")
    assert result.phase_summary[2].startswith("scaffold: progress detected")
    assert result.phase_summary[3].startswith("implement: budget=")
    assert result.phase_summary[4].startswith("implement: progress detected")
    assert result.phase_summary[5].startswith("verify: budget=")
    assert result.phase_summary[6] == "verify: completed"
