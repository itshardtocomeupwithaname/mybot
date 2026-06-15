from __future__ import annotations

import subprocess
from pathlib import Path


def _run_git_capture(args: list[str], *, cwd: Path) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        check=True,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    return proc.stdout


def collect_patch(repo_dir: Path) -> str:
    return _run_git_capture(["diff", "--binary"], cwd=repo_dir)


def collect_status(repo_dir: Path) -> str:
    return _run_git_capture(["status", "--short"], cwd=repo_dir)


def modified_files_from_status(status: str) -> list[str]:
    files: list[str] = []
    for line in status.splitlines():
        if not line.strip():
            continue
        path_part = line[3:].strip() if len(line) > 3 else ""
        if " -> " in path_part:
            path_part = path_part.split(" -> ", 1)[1].strip()
        if path_part:
            files.append(path_part)
    return files
