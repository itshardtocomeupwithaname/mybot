from pathlib import Path

import pytest

from mybot.eval.loader import filter_tasks, load_all_tasks, load_task, validate_task_data


def test_load_all_tasks_finds_new_suite_tasks():
    root = Path(__file__).resolve().parents[2] / "eval" / "suites"
    tasks = load_all_tasks(root)
    ids = {task.id for task in tasks}
    assert "task_board" in ids
    assert "inventory_fixup" in ids
    assert "respect_single_file_scope" in ids
    assert len(tasks) == 12


def test_filter_tasks_by_suite_and_id():
    root = Path(__file__).resolve().parents[2] / "eval" / "suites"
    tasks = load_all_tasks(root)
    filtered = filter_tasks(tasks, ["tool_use"], ["targeted_patch"])
    assert [task.id for task in filtered] == ["targeted_patch"]


def test_validate_task_rejects_absolute_target_dir(tmp_path: Path):
    bad = {
        "id": "bad",
        "title": "Bad",
        "suite": "tool_use",
        "task_type": "repo_inspect_task",
        "prompt": "x",
        "workspace": {"target_dir": str(tmp_path.resolve())},
        "checks": [{"type": "answer_contains", "values": ["done"]}],
    }
    with pytest.raises(RuntimeError, match="workspace.target_dir must be relative"):
        validate_task_data(bad, tmp_path / "task.json")


def test_load_task_parses_seed_and_checks():
    root = Path(__file__).resolve().parents[2] / "eval" / "suites"
    path = root / "workspace_build" / "task_board" / "task.json"
    task = load_task(path)
    assert task.seed_copy_from == "seed"
    assert task.workspace_target_dir == "eval_runs/task_board"
    assert any(check.type == "command" for check in task.checks)
