#!/usr/bin/env python3
"""
Extract clean real GitHub PR tasks for mybot eval.

The extractor is intentionally conservative: by default it keeps only PRs that
modify source Python files and do not modify tests. Test-modifying PRs are often
coverage-only or require changing tests, which conflicts with bug-fix evals.

Usage:
    python eval/scripts/extract_real_task.py --repo pallets/flask --pr 5903 --suite real_repos_clean
    python eval/scripts/extract_real_task.py --config eval/scripts/tasks_config.json --suite real_repos_clean
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
SUITES_DIR = REPO_ROOT / "eval" / "suites"
DEFAULT_SUITE = "real_repos_clean"

PROMPT_TPL = (
    "当前工作目录已经是目标仓库根目录。"
    "请直接阅读 ISSUE.md 和相关源码，修复 ISSUE.md 描述的问题。"
    "不要执行 cd，不要联网搜索，不要使用子代理。"
    "这个任务来自真实 GitHub issue/PR。"
    "不要修改 ISSUE.md，不要修改测试文件。"
    "完成前必须确保 pytest 通过。完成后只回复 `done`，不要回复其他内容。"
)

SETUP_COMMANDS = {
    "pallets/click": ["python -m pip install -e . --no-build-isolation"],
    "pallets/flask": ["python -m pip install -e . --no-build-isolation"],
    "encode/httpx": ["python -m pip install -e . --no-build-isolation"],
    "encode/starlette": ["python -m pip install -e . --no-build-isolation"],
    "pydantic/pydantic": ["python -m pip install -e . --no-build-isolation"],
    "Textualize/rich": ["python -m pip install -e . --no-build-isolation"],
}

EXEC_CONF = {
    "strategy": "real_repo_fixup",
    "max_requests": 80,
    "phase_limits": {"diagnose": 18, "edit": 30, "verify": 32},
    "allow_replan": False,
    "replan_limit": 0,
    "guard_profile": "default",
}


def run(cmd: str, cwd: Path | None = None, check: bool = True, timeout: int = 120):
    proc = subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        shell=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    if check and proc.returncode != 0:
        print(f"  FAIL: {cmd}", file=sys.stderr)
        print(f"  stderr: {proc.stderr[:400]}", file=sys.stderr)
        raise RuntimeError(f"command failed: {cmd}")
    return proc


def check_gh_auth() -> None:
    proc = run("gh auth status", check=False)
    if proc.returncode != 0:
        raise RuntimeError("run `gh auth login` first")


def fetch_pr(repo: str, pr_number: int) -> dict:
    print(f"  Fetching PR #{pr_number} from {repo}...")
    meta = run(
        f"gh pr view {pr_number} --repo {repo} "
        "--json title,body,baseRefName,baseRefOid,headRefOid,files"
    )
    info = json.loads(meta.stdout.strip())
    diff = run(f"gh pr diff {pr_number} --repo {repo}")
    info["diff"] = diff.stdout
    return info


def is_test_file(path: str) -> bool:
    lowered = path.lower()
    return "test" in lowered or lowered.startswith("tests/") or "/tests/" in lowered


def is_doc_or_meta_file(path: str) -> bool:
    lowered = path.lower()
    name = lowered.rsplit("/", 1)[-1]
    return lowered.endswith((".md", ".rst", ".txt")) or name in {"changelog.md", "changes.rst", "readme.md"}


def is_source_file(path: str) -> bool:
    lowered = path.lower()
    return lowered.endswith((".py", ".pyi")) and not is_test_file(path)


def find_test_files(files: list[dict]) -> list[str]:
    return [f["path"] for f in files if is_test_file(f["path"])]


def find_source_files(files: list[dict]) -> list[str]:
    return [f["path"] for f in files if is_source_file(f["path"])]


def find_doc_or_meta_files(files: list[dict]) -> list[str]:
    return [f["path"] for f in files if is_doc_or_meta_file(f["path"])]


def find_all_non_test_files(files: list[dict]) -> list[str]:
    return [f["path"] for f in files if not is_test_file(f["path"])]


def guess_test_cmd(test_files: list[str]) -> str | None:
    if not test_files:
        return None
    candidate = min(test_files, key=len)
    return f"pytest {candidate} -x -v"


def make_task(
    repo: str,
    pr_number: int,
    suite: str,
    *,
    test_cmd: str | None = None,
    allow_tests: bool = False,
) -> tuple[dict, str, dict]:
    info = fetch_pr(repo, pr_number)
    task_id = f"{repo.replace('/', '_')}_pr{pr_number}"
    title = info["title"]
    test_files = find_test_files(info["files"])
    source_files = find_source_files(info["files"])
    doc_or_meta_files = find_doc_or_meta_files(info["files"])
    all_non_test_files = find_all_non_test_files(info["files"])

    if test_files and not allow_tests:
        raise RuntimeError("PR modifies tests; skip for clean bug-fix eval")
    if not source_files:
        raise RuntimeError("PR has no source .py/.pyi changes")

    test_cmd = test_cmd or guess_test_cmd(test_files)
    prompt = PROMPT_TPL
    if test_cmd:
        prompt += f" 测试命令: {test_cmd}。"
    prompt += " 优先检查这些真实 PR 修改过的源码路径: " + ", ".join(all_non_test_files[:8]) + "。"

    print(f"    {task_id}: {title}")
    print(f"    source: {source_files}")
    print(f"    tests:  {test_files}")
    print(f"    docs:   {doc_or_meta_files}")
    print(f"    cmd:    {test_cmd}")

    checks = [
        {"type": "answer_contains_any", "groups": [["done"], ["完成"]]},
        {"type": "tool_any_of", "values": ["read_file", "replace_in_file", "write_file", "apply_patch", "bash"]},
        {"type": "modified_files_none_of", "paths": ["ISSUE.md"]},
    ]
    if test_cmd:
        checks.append(
            {
                "type": "command",
                "command": test_cmd,
                "cwd": ".",
                "exit_code": 0,
                "stderr_not_contains": ["FAILED"],
                "timeout_sec": 120,
            }
        )
    checks.append({"type": "modified_files_only", "paths": all_non_test_files})
    checks.append({"type": "ground_truth_check", "ground_truth_patch": "ground_truth.patch"})

    task = {
        "id": task_id,
        "title": title,
        "suite": suite,
        "task_type": "git_repo_task",
        "prompt": prompt,
        "workspace": {"target_dir": f"eval_runs/{task_id}"},
        "execution": dict(EXEC_CONF),
        "seed": {
            "git_repo": f"https://github.com/{repo}.git",
            "git_ref": info.get("baseRefOid") or info.get("baseRefName", ""),
        },
        "setup": {"commands": SETUP_COMMANDS.get(repo, [])},
        "ground_truth": {"patch_file": "ground_truth.patch"},
        "checks": checks,
        "metadata": {
            "repo": repo,
            "pr": pr_number,
            "base_ref": info.get("baseRefName"),
            "source_files": source_files,
            "all_non_test_files": all_non_test_files,
            "test_files": test_files,
            "doc_or_meta_files": doc_or_meta_files,
        },
    }
    return task, info["diff"], info


def format_issue(task: dict, pr_info: dict) -> str:
    metadata = task.get("metadata", {})
    body = (pr_info.get("body") or "").strip()
    if not body:
        body = "No PR body was provided. Use the title, changed source paths, and tests to infer the issue."
    lines = [
        f"# {task['title']}",
        "",
        f"Repository: {metadata.get('repo')}",
        f"PR: #{metadata.get('pr')}",
        f"Base ref: {metadata.get('base_ref')}",
        "",
        "## Problem Description",
        "",
        body,
        "",
        "## Relevant Source Files",
        "",
    ]
    for path in metadata.get("source_files", []):
        lines.append(f"- `{path}`")
    if metadata.get("test_files"):
        lines.extend(["", "## Related Test Files", ""])
        for path in metadata["test_files"]:
            lines.append(f"- `{path}`")
    return "\n".join(lines).rstrip() + "\n"


_CHANGELOG_FILE_NAMES = frozenset({"changelog.md", "changes.rst"})


def _is_changelog_path(path: str) -> bool:
    lowered = path.lower().strip("/")
    name = lowered.rsplit("/", 1)[-1] if "/" in lowered else lowered
    return name in _CHANGELOG_FILE_NAMES


def _strip_changelog_hunks(diff_content: str) -> str:
    """Remove hunks for changelog/doc-only files from the diff."""
    lines = diff_content.splitlines(keepends=True)
    result: list[str] = []
    skip = False
    for line in lines:
        if line.startswith("diff --git "):
            skip = False
            parts = line.split()
            file_path = parts[-1]
            if _is_changelog_path(file_path):
                skip = True
        if not skip:
            result.append(line)
    return "".join(result)


def write_task(task_dir: Path, task_config: dict, diff_content: str, pr_info: dict) -> None:
    task_dir.mkdir(parents=True, exist_ok=True)
    seed_dir = task_dir / "seed"
    seed_dir.mkdir(exist_ok=True)
    (seed_dir / "ISSUE.md").write_text(format_issue(task_config, pr_info), encoding="utf-8")
    clean_diff = _strip_changelog_hunks(diff_content)
    (task_dir / "ground_truth.patch").write_text(clean_diff, encoding="utf-8")
    (task_dir / "task.json").write_text(json.dumps(task_config, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract clean real GitHub PR tasks")
    parser.add_argument("--repo", help="GitHub repo, e.g. pallets/click")
    parser.add_argument("--pr", type=int, help="PR number")
    parser.add_argument("--suite", default=DEFAULT_SUITE)
    parser.add_argument("--config", help="Batch config JSON file")
    parser.add_argument("--allow-tests", action="store_true", help="Allow PRs that modify tests")
    parser.add_argument("--test-cmd", default=None, help="Explicit pytest command for a single PR")
    args = parser.parse_args()

    check_gh_auth()
    suite_dir = SUITES_DIR / args.suite

    if args.config:
        with open(args.config, encoding="utf-8") as f:
            config = json.load(f)
        tasks = config.get("tasks", [])
        written = 0
        skipped = 0
        for item in tasks:
            suite = item.get("suite", args.suite)
            try:
                task, diff, info = make_task(
                    item["repo"],
                    int(item["pr"]),
                    suite,
                    test_cmd=item.get("test_cmd"),
                    allow_tests=bool(item.get("allow_tests", args.allow_tests)),
                )
            except Exception as exc:
                skipped += 1
                print(f"  SKIP {item['repo']}#{item['pr']}: {exc}")
                continue
            write_task(suite_dir / task["id"], task, diff, info)
            written += 1
        print(f"Done: {written} tasks -> {suite_dir} ({skipped} skipped)")
        return 0

    if args.repo and args.pr:
        task, diff, info = make_task(args.repo, args.pr, args.suite, test_cmd=args.test_cmd, allow_tests=args.allow_tests)
        write_task(suite_dir / task["id"], task, diff, info)
        print(f"Done: {suite_dir / task['id']}")
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
