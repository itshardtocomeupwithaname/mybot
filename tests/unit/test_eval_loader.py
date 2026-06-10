from pathlib import Path

import pytest

from mybot.eval.loader import filter_tasks, load_all_tasks, load_task, validate_task_data


def test_load_all_tasks_finds_local_swebench_tasks():
    root = Path(__file__).resolve().parents[2] / "eval" / "suites"
    tasks = load_all_tasks(root)
    ids = {task.id for task in tasks}
    assert "gen_auth01" in ids
    assert "gen_api01" in ids
    assert len(tasks) == 50


def test_filter_tasks_by_local_swebench_suite():
    root = Path(__file__).resolve().parents[2] / "eval" / "suites"
    tasks = load_all_tasks(root)
    filtered = filter_tasks(tasks, ["local_swebench"], [])
    ids = [task.id for task in filtered]
    assert "gen_auth01" in ids
    assert "gen_api01" in ids
    assert len(ids) == 50


def test_validate_task_rejects_absolute_target_dir(tmp_path: Path):
    bad = {
        "id": "bad",
        "title": "Bad",
        "suite": "local_swebench",
        "task_type": "workspace_task",
        "prompt": "x",
        "workspace": {"target_dir": str(tmp_path.resolve())},
        "checks": [{"type": "answer_contains", "values": ["done"]}],
    }
    with pytest.raises(RuntimeError, match="workspace.target_dir must be relative"):
        validate_task_data(bad, tmp_path / "task.json")


def test_load_task_parses_seed_and_checks():
    root = Path(__file__).resolve().parents[2] / "eval" / "suites"
    path = root / "local_swebench" / "gen_auth01" / "task.json"
    task = load_task(path)
    assert task.seed_copy_from == "seed"
    assert task.suite == "local_swebench"
    assert task.execution.strategy == "plan_then_execute_fixup"
    assert any(check.type == "command" for check in task.checks)


def test_validate_task_rejects_invalid_execution_strategy(tmp_path: Path):
    bad = {
        "id": "bad",
        "title": "Bad",
        "suite": "local_swebench",
        "task_type": "workspace_task",
        "prompt": "x",
        "workspace": {"target_dir": "eval_runs/bad"},
        "execution": {"strategy": "unknown"},
        "checks": [{"type": "answer_contains", "values": ["done"]}],
    }
    path = tmp_path / "task.json"
    path.write_text(__import__("json").dumps(bad), encoding="utf-8")
    with pytest.raises(RuntimeError, match="invalid execution.strategy"):
        load_task(path)
