from __future__ import annotations

import shutil
import subprocess
import time
import os
import stat
from pathlib import Path

from mybot.eval.swebench.loader import SwebenchInstance


def safe_instance_dir_name(instance_id: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in instance_id)


def safe_repo_dir_name(repo: str) -> str:
    return "__".join(part for part in repo.split("/") if part)


def repo_url(repo: str) -> str:
    return f"https://github.com/{repo}.git"


def _run_git(args: list[str], *, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(cwd) if cwd is not None else None,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if proc.returncode != 0:
        command = " ".join(["git", *args])
        detail = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f"git command failed ({proc.returncode}): {command}\n{detail}")
    return proc


def prepare_workspace(
    instance: SwebenchInstance,
    *,
    run_root: Path,
    force: bool = False,
    repo_cache_dir: Path | None = None,
) -> Path:
    instance_root = run_root / safe_instance_dir_name(instance.instance_id)
    repo_dir = instance_root / "repo"
    if repo_dir.exists():
        if not force:
            raise RuntimeError(f"workspace already exists: {repo_dir} (use --force to replace it)")
        _remove_tree(instance_root)
    instance_root.mkdir(parents=True, exist_ok=True)

    if repo_cache_dir is not None:
        cache_dir = ensure_repo_cache(instance.repo, repo_cache_dir)
        _create_worktree(cache_dir, repo_dir, instance.base_commit)
    else:
        _clone_repo_with_retries(instance.repo, repo_dir)
        _run_git(["checkout", instance.base_commit], cwd=repo_dir)
    return repo_dir


def ensure_repo_cache(repo: str, repo_cache_dir: Path) -> Path:
    repo_cache_dir.mkdir(parents=True, exist_ok=True)
    cache_dir = repo_cache_dir / safe_repo_dir_name(repo)
    if cache_dir.exists() and (cache_dir / ".git").exists():
        return cache_dir
    _clone_cache_with_retries(repo, cache_dir)
    return cache_dir


def _create_worktree(cache_dir: Path, worktree_dir: Path, commit: str) -> None:
    _run_git(["worktree", "add", "--force", str(worktree_dir), commit], cwd=cache_dir)


def _clone_cache_with_retries(repo: str, cache_dir: Path, attempts: int = 5) -> None:
    args = _git_network_args([
        "clone", "--progress", repo_url(repo), str(cache_dir),
    ])
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        if cache_dir.exists():
            _remove_tree(cache_dir)
        try:
            _run_git(args)
            return
        except Exception as exc:
            last_error = exc
            if attempt < attempts:
                time.sleep(2 * attempt)
    if last_error is not None:
        raise last_error


def _clone_repo_with_retries(repo: str, repo_dir: Path, attempts: int = 3) -> None:
    args = _git_network_args([
        "clone", "--progress", repo_url(repo), str(repo_dir),
    ])
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        if repo_dir.exists():
            _remove_tree(repo_dir)
        try:
            _run_git(args)
            return
        except Exception as exc:
            last_error = exc
            if attempt < attempts:
                time.sleep(2 * attempt)
    if last_error is not None:
        raise last_error


def _remove_tree(path: Path) -> None:
    def _on_error(func, failed_path, _exc_info):
        try:
            os.chmod(failed_path, stat.S_IWRITE)
            func(failed_path)
        except PermissionError:
            time.sleep(1)
            os.chmod(failed_path, stat.S_IWRITE)
            func(failed_path)
    shutil.rmtree(path, onerror=_on_error)


def _git_network_args(args: list[str]) -> list[str]:
    return ["-c", "http.version=HTTP/1.1", "-c", "core.compression=0", "-c", "http.postBuffer=524288000", *args]
