from pathlib import Path

from mybot.eval.models import CheckSpec, EvalTask, ExecutionConfig
from mybot.eval.setup import detect_modified_files, prepare_task_workspace, snapshot_workspace_files


def _task(tmp_path: Path) -> EvalTask:
    task_dir = tmp_path / "task"
    seed = task_dir / "seed"
    seed.mkdir(parents=True)
    (seed / "SPEC.md").write_text("spec\n", encoding="utf-8")
    (seed / "app.py").write_text("print('hi')\n", encoding="utf-8")
    return EvalTask(
        id="demo",
        title="Demo",
        suite="tool_use",
        task_type="repo_inspect_task",
        prompt="demo",
        task_dir=task_dir,
        workspace_target_dir="eval_runs/demo",
        seed_copy_from="seed",
        execution=ExecutionConfig(
            strategy="inspect_only",
            max_requests=10,
            phase_limits={},
            allow_replan=False,
            replan_limit=0,
            guard_profile="inspect",
        ),
        checks=[CheckSpec(type="answer_contains", raw={"type": "answer_contains", "values": ["done"]})],
    )


def test_prepare_task_workspace_copies_seed(tmp_path: Path):
    task = _task(tmp_path)
    workspace = prepare_task_workspace(task, tmp_path)
    assert (workspace / "SPEC.md").exists()
    assert (workspace / "app.py").exists()


def test_detect_modified_files_reports_changes(tmp_path: Path):
    task = _task(tmp_path)
    workspace = prepare_task_workspace(task, tmp_path)
    before = snapshot_workspace_files(workspace)
    (workspace / "app.py").write_text("print('changed')\n", encoding="utf-8")
    (workspace / "new.txt").write_text("new\n", encoding="utf-8")
    after = snapshot_workspace_files(workspace)
    modified = detect_modified_files(before, after)
    assert modified == ["app.py", "new.txt"]
