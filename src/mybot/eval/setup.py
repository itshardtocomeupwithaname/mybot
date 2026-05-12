from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

from mybot.eval.models import EvalTask
from mybot.app.config import state_dir, user_skills_dir
from mybot.app.skills_loader import sync_bundled_into_user_skills
from mybot.app.steering_sync import sync_steering_templates
from mybot.tools.paths import safe_path


def prepare_task_workspace(task: EvalTask, run_root: Path) -> Path:
    workspace_path = safe_path(task.workspace_target_dir, run_root)
    if workspace_path.exists():
        shutil.rmtree(workspace_path)
    workspace_path.mkdir(parents=True, exist_ok=True)
    copy_seed_if_needed(task, workspace_path)
    sync_steering_templates(workspace_path, state_dir())
    sync_bundled_into_user_skills(user_skills_dir())
    return workspace_path


def copy_seed_if_needed(task: EvalTask, workspace_path: Path) -> None:
    if not task.seed_copy_from:
        return
    seed_path = (task.task_dir / task.seed_copy_from).resolve()
    if not seed_path.exists():
        raise RuntimeError(f"Seed path does not exist for task {task.id}: {seed_path}")
    for entry in seed_path.iterdir():
        if entry.name == "__pycache__":
            continue
        target = workspace_path / entry.name
        if entry.is_dir():
            shutil.copytree(entry, target, ignore=shutil.ignore_patterns("__pycache__"))
        else:
            shutil.copy2(entry, target)


def snapshot_workspace_files(workspace_path: Path) -> dict[str, str]:
    snapshot: dict[str, str] = {}
    if not workspace_path.exists():
        return snapshot
    for path in sorted(workspace_path.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(workspace_path).as_posix()
        if _should_ignore_relpath(rel):
            continue
        snapshot[rel] = _file_hash(path)
    return snapshot


def detect_modified_files(before: dict[str, str], after: dict[str, str]) -> list[str]:
    modified = []
    all_paths = sorted(set(before) | set(after))
    for path in all_paths:
        if before.get(path) != after.get(path):
            modified.append(path)
    return modified


def _file_hash(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            hasher.update(chunk)
    return hasher.hexdigest()


def _should_ignore_relpath(rel: str) -> bool:
    parts = rel.split("/")
    if "__pycache__" in parts:
        return True
    return any(part.endswith(".pyc") for part in parts)
