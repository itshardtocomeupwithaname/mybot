from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from mybot.eval.models import CheckSpec, EvalTask, ExecutionConfig, VALID_EXECUTION_STRATEGIES, VALID_SUITES, VALID_TASK_TYPES


def _default_execution_config(data: dict[str, Any]) -> dict[str, Any]:
    suite = str(data.get("suite") or "")
    task_type = str(data.get("task_type") or "")
    if suite == "workspace_fixup":
        strategy = "plan_then_execute_fixup"
        guard_profile = "fixup_strict"
        max_requests = 64
    elif task_type == "repo_inspect_task":
        strategy = "inspect_only"
        guard_profile = "inspect"
        max_requests = 48
    elif suite == "workspace_build":
        strategy = "plan_then_execute"
        guard_profile = "build"
        max_requests = 80
    else:
        strategy = "direct_execute"
        guard_profile = "default"
        max_requests = 48
    return {
        "strategy": strategy,
        "max_requests": max_requests,
        "phase_limits": {},
        "allow_replan": suite == "workspace_fixup",
        "replan_limit": 1 if suite == "workspace_fixup" else 0,
        "guard_profile": guard_profile,
    }


def _parse_execution_config(data: dict[str, Any], task_json_path: Path) -> ExecutionConfig:
    raw = data.get("execution") or {}
    if not isinstance(raw, dict):
        raise RuntimeError(f"execution must be an object in {task_json_path}")
    merged = {**_default_execution_config(data), **raw}
    strategy = str(merged.get("strategy") or "").strip()
    if strategy not in VALID_EXECUTION_STRATEGIES:
        raise RuntimeError(f"invalid execution.strategy in {task_json_path}: {strategy}")
    phase_limits_raw = merged.get("phase_limits") or {}
    if not isinstance(phase_limits_raw, dict):
        raise RuntimeError(f"execution.phase_limits must be an object in {task_json_path}")
    phase_limits = {str(k): int(v) for k, v in phase_limits_raw.items()}
    return ExecutionConfig(
        strategy=strategy,
        max_requests=max(1, int(merged.get("max_requests", 48))),
        phase_limits=phase_limits,
        allow_replan=bool(merged.get("allow_replan", False)),
        replan_limit=max(0, int(merged.get("replan_limit", 0))),
        guard_profile=str(merged.get("guard_profile") or "default"),
    )


def load_all_tasks(tasks_root: Path) -> list[EvalTask]:
    task_files = sorted(tasks_root.glob("**/task.json"))
    return [load_task(path) for path in task_files]


def load_task(task_json_path: Path) -> EvalTask:
    data = json.loads(task_json_path.read_text(encoding="utf-8"))
    validate_task_data(data, task_json_path)
    checks = [CheckSpec(type=str(item["type"]), raw=dict(item)) for item in data["checks"]]
    seed = data.get("seed") or {}
    execution = _parse_execution_config(data, task_json_path)
    return EvalTask(
        id=str(data["id"]),
        title=str(data["title"]),
        suite=str(data["suite"]),
        task_type=str(data["task_type"]),
        prompt=str(data["prompt"]),
        task_dir=task_json_path.parent.resolve(),
        workspace_target_dir=str(data["workspace"]["target_dir"]),
        seed_copy_from=str(seed["copy_from"]) if seed.get("copy_from") else None,
        execution=execution,
        checks=checks,
    )


def validate_task_data(data: dict[str, Any], task_json_path: Path) -> None:
    required = ["id", "title", "suite", "task_type", "prompt", "workspace", "checks"]
    for key in required:
        if key not in data:
            raise RuntimeError(f"Missing required field {key!r} in {task_json_path}")
    if str(data["suite"]) not in VALID_SUITES:
        raise RuntimeError(f"Invalid suite in {task_json_path}: {data['suite']}")
    if str(data["task_type"]) not in VALID_TASK_TYPES:
        raise RuntimeError(f"Invalid task_type in {task_json_path}: {data['task_type']}")
    workspace = data["workspace"]
    if not isinstance(workspace, dict) or "target_dir" not in workspace:
        raise RuntimeError(f"Invalid workspace block in {task_json_path}")
    target_dir = Path(str(workspace["target_dir"]))
    if target_dir.is_absolute():
        raise RuntimeError(f"workspace.target_dir must be relative in {task_json_path}")
    seed = data.get("seed")
    if seed is not None:
        if not isinstance(seed, dict):
            raise RuntimeError(f"seed must be an object in {task_json_path}")
        if "copy_from" in seed and Path(str(seed["copy_from"])).is_absolute():
            raise RuntimeError(f"seed.copy_from must be relative in {task_json_path}")
    checks = data["checks"]
    if not isinstance(checks, list) or not checks:
        raise RuntimeError(f"checks must be a non-empty array in {task_json_path}")
    for item in checks:
        if not isinstance(item, dict) or not item.get("type"):
            raise RuntimeError(f"every check needs a type in {task_json_path}")


def filter_tasks(tasks: list[EvalTask], suites: list[str], task_ids: list[str]) -> list[EvalTask]:
    selected_suites = set(suites)
    selected_ids = set(task_ids)
    filtered = tasks
    if selected_suites:
        filtered = [task for task in filtered if task.suite in selected_suites]
    if selected_ids:
        filtered = [task for task in filtered if task.id in selected_ids]
    return filtered
