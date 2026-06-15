from __future__ import annotations

import hashlib
import shutil
import subprocess
from pathlib import Path

from mybot.eval.models import EvalTask
from mybot.app.config import state_dir, user_skills_dir
from mybot.app.skills_loader import sync_bundled_into_user_skills
from mybot.app.steering_sync import sync_steering_templates
from mybot.tools.paths import safe_path


REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_REPO_CACHE_DIR = REPO_ROOT / "eval" / "cache" / "repos"


def prepare_task_workspace(task: EvalTask, run_root: Path) -> Path:
    workspace_path = safe_path(task.workspace_target_dir, run_root)
    if workspace_path.exists():
        shutil.rmtree(workspace_path)
    workspace_path.mkdir(parents=True, exist_ok=True)
    if task.task_type == "git_repo_task":
        _prepare_git_repo_workspace(task, workspace_path)
    else:
        _copy_seed_if_needed(task, workspace_path)
    sync_steering_templates(workspace_path, state_dir())
    sync_bundled_into_user_skills(user_skills_dir())
    return workspace_path


def _prepare_git_repo_workspace(task: EvalTask, workspace_path: Path) -> None:
    """Prepare a real repo workspace, using a local bare cache when available."""
    task_dir = task.task_dir
    seed_config = _load_seed_config(task_dir)
    repo_url = seed_config.get("git_repo") or ""
    git_ref = seed_config.get("git_ref") or ""
    if not repo_url or not git_ref:
        raise RuntimeError(f"git_repo_task {task.id} missing seed.git_repo or seed.git_ref")

    seed_path = task_dir / "seed"
    if seed_path.exists():
        for item in seed_path.iterdir():
            if item.is_file():
                shutil.copy2(item, workspace_path / item.name)

    cache_path = _ensure_repo_cache(repo_url)
    tmp = workspace_path / "_clone_tmp"
    print(f"    Cloning cached repo @ {git_ref[:12]}...", flush=True)
    r1 = _run_git_with_retry(["git", "clone", str(cache_path), str(tmp)], timeout=180)
    if r1.returncode != 0:
        raise RuntimeError(f"git clone from cache failed: {r1.stderr[:200]}")
    r2 = _ensure_ref_available(tmp, git_ref, repo_url, cache_path)
    if r2.returncode != 0:
        raise RuntimeError(f"git fetch ref failed: {r2.stderr[:200]}")
    r3 = subprocess.run(
        ["git", "checkout", git_ref],
        cwd=str(tmp), capture_output=True, text=True, timeout=60,
    )
    if r3.returncode != 0:
        raise RuntimeError(f"git checkout failed: {r3.stderr[:200]}")
    _move_contents(tmp, workspace_path)
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"    Repo ready ({len(list(workspace_path.iterdir()))} entries)", flush=True)
    _run_setup_commands(task, workspace_path)


def _repo_cache_path(repo_url: str) -> Path:
    digest = hashlib.sha256(repo_url.encode("utf-8")).hexdigest()[:16]
    name = repo_url.rstrip("/").rsplit("/", 1)[-1]
    if name.endswith(".git"):
        name = name[:-4]
    safe_name = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in name).strip("-") or "repo"
    return DEFAULT_REPO_CACHE_DIR / f"{safe_name}-{digest}.git"


def _ensure_repo_cache(repo_url: str) -> Path:
    cache_path = _repo_cache_path(repo_url)
    if cache_path.exists():
        print(f"    Using repo cache: {cache_path}", flush=True)
        return cache_path
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_cache = cache_path.with_name(cache_path.name + ".tmp")
    if tmp_cache.exists():
        shutil.rmtree(tmp_cache)
    print(f"    Creating repo cache from {repo_url}...", flush=True)
    proc = _run_git_with_retry(["git", "clone", "--bare", repo_url, str(tmp_cache)], timeout=300)
    if proc.returncode != 0:
        shutil.rmtree(tmp_cache, ignore_errors=True)
        raise RuntimeError(f"git cache clone failed: {proc.stderr[:200]}")
    tmp_cache.rename(cache_path)
    return cache_path


def _ensure_ref_available(repo_path: Path, git_ref: str, repo_url: str, cache_path: Path):
    check = subprocess.run(
        ["git", "cat-file", "-e", f"{git_ref}^{{commit}}"],
        cwd=str(repo_path),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )
    if check.returncode == 0:
        return check
    print(f"    Fetching missing ref {git_ref[:12]} into cache...", flush=True)
    cache_fetch = _run_git_with_retry(["git", "fetch", repo_url, git_ref], cwd=cache_path, timeout=180)
    if cache_fetch.returncode != 0:
        return cache_fetch
    return _run_git_with_retry(["git", "fetch", "origin", git_ref], cwd=repo_path, timeout=180)


def _run_git_with_retry(args: list[str], *, cwd: Path | None = None, timeout: int = 120, attempts: int = 3):
    last = None
    for attempt in range(1, attempts + 1):
        proc = subprocess.run(
            args,
            cwd=str(cwd) if cwd else None,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        if proc.returncode == 0:
            return proc
        last = proc
        print(f"    Git command failed ({attempt}/{attempts}), retrying: {proc.stderr[:120]}", flush=True)
    return last


def _run_setup_commands(task: EvalTask, workspace_path: Path) -> None:
    for command in task.setup_commands:
        print(f"    Setup: {command}", flush=True)
        proc = subprocess.run(
            command,
            cwd=str(workspace_path),
            shell=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"setup command failed: {command} (exit={proc.returncode}) "
                f"stdout={proc.stdout[:300]!r} stderr={proc.stderr[:300]!r}"
            )


def _move_contents(src: Path, dst: Path):
    for item in src.iterdir():
        target = dst / item.name
        if target.exists():
            if target.is_dir():
                shutil.rmtree(target)
            else:
                target.unlink()
        shutil.move(str(item), str(target))


def _load_seed_config(task_dir: Path) -> dict:
    task_json = task_dir / "task.json"
    if task_json.exists():
        import json
        data = json.loads(task_json.read_text(encoding="utf-8"))
        return data.get("seed") or {}
    return {}


def _copy_seed_if_needed(task: EvalTask, workspace_path: Path) -> None:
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
    ignored_dirs = {
        ".git",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".tox",
        ".venv",
        "__pycache__",
        "build",
        "dist",
        "htmlcov",
        "node_modules",
    }
    if any(part in ignored_dirs for part in parts):
        return True
    ignored_suffixes = (
        ".egg-info",
        ".pyc",
        ".pyo",
        ".tmp",
        ".log",
    )
    return any(part.endswith(ignored_suffixes) for part in parts)
