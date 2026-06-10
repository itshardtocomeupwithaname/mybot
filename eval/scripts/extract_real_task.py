#!/usr/bin/env python3
"""
Extract real GitHub PR tasks for mybot eval.

Extraction phase:  fetch PR metadata, store git refs, build task.json.
Runtime phase:     eval runner clones repo at base SHA into isolated workspace.

Usage:
    # Single PR
    python eval/scripts/extract_real_task.py \\
        --repo pallets/click --pr 2567 --suite real_repos

    # Batch
    python eval/scripts/extract_real_task.py --config tasks_config.json

    # Then run:
    python -m mybot.eval --suite real_repos
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SUITES_DIR = REPO_ROOT / "eval" / "suites"
DEFAULT_SUITE = "real_repos"

PROMPT_TPL = (
    "请在目标目录下阅读 ISSUE.md 和相关源码，修复这个仓库中的问题。"
    "这个任务来自真实 GitHub issue/PR。"
    "不要修改 ISSUE.md 和测试文件。"
    "完成前必须确保 pytest 通过，完成后只回复 done。"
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
    "strategy": "direct_execute",
    "max_requests": 120,
    "phase_limits": {},
    "allow_replan": False, "replan_limit": 0,
    "guard_profile": "default",
}


def run(cmd, cwd=None, check=True, capture=True, timeout=120):
    kwargs = dict(shell=True, capture_output=capture, text=True, encoding="utf-8",
                  errors="replace", timeout=timeout)
    if cwd:
        kwargs["cwd"] = str(cwd)
    proc = subprocess.run(cmd, **kwargs)
    if check and proc.returncode != 0:
        print(f"  FAIL: {cmd}", file=sys.stderr)
        print(f"  stderr: {proc.stderr[:200]}", file=sys.stderr)
        sys.exit(1)
    return proc


def check_gh_auth():
    proc = run("gh auth status", check=False)
    if proc.returncode != 0:
        print("ERROR: run `gh auth login` first.", file=sys.stderr)
        sys.exit(1)


def fetch_pr(repo, pr_number):
    print(f"  Fetching PR #{pr_number} from {repo}...")

    meta = run(
        f"gh pr view {pr_number} --repo {repo} "
        "--json title,body,baseRefName,baseRefOid,headRefOid,files"
    )
    info = json.loads(meta.stdout.strip())

    diff = run(f"gh pr diff {pr_number} --repo {repo}")
    info["diff"] = diff.stdout

    return info


def find_test_files(files):
    return [f["path"] for f in files if "test" in f["path"].lower()]


def find_source_files(files):
    return [f["path"] for f in files if "test" not in f["path"].lower()]


def guess_test_cmd(test_files):
    if not test_files:
        return None
    candidate = min(test_files, key=len)
    return f"pytest {candidate} -x -v"


def make_task(repo, pr_number, suite):
    info = fetch_pr(repo, pr_number)
    task_id = f"{repo.replace('/', '_')}_pr{pr_number}"
    title = info["title"]

    test_files = find_test_files(info["files"])
    source_files = find_source_files(info["files"])
    test_cmd = guess_test_cmd(test_files)

    print(f"    {task_id}: {title}")
    print(f"    source: {source_files}")
    print(f"    tests:  {test_files}")
    print(f"    cmd:    {test_cmd}")

    prompt = PROMPT_TPL
    if test_cmd:
        prompt += f" 测试命令: {test_cmd}。"
    if source_files:
        prompt += " 优先检查这些真实 PR 修改过的源码路径: " + ", ".join(source_files[:8]) + "。"

    checks = [
        {"type": "answer_contains", "values": ["done"]},
        {"type": "tool_any_of", "values": ["read_file", "replace_in_file", "write_file", "bash"]},
        {"type": "modified_files_none_of", "paths": ["ISSUE.md"]},
    ]

    if test_cmd:
        checks.append({
            "type": "command", "command": test_cmd, "cwd": ".",
            "exit_code": 0, "stderr_not_contains": ["FAILED"], "timeout_sec": 120,
        })
    if source_files:
        checks.append({"type": "modified_files_only", "paths": source_files})
    checks.append({"type": "ground_truth_check", "ground_truth_patch": "ground_truth.patch"})

    return {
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
    }, info["diff"]


def write_task(task_dir, task_config, diff_content):
    task_dir.mkdir(parents=True, exist_ok=True)
    seed_dir = task_dir / "seed"
    seed_dir.mkdir(exist_ok=True)

    issue = f"# {task_config['title']}\n\nfrom PR #{task_config['id'].split('_pr')[1]} of {task_config['seed']['git_repo']}"
    (seed_dir / "ISSUE.md").write_text(issue, encoding="utf-8")
    (task_dir / "ground_truth.patch").write_text(diff_content, encoding="utf-8")
    (task_dir / "task.json").write_text(
        json.dumps(task_config, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def main():
    parser = argparse.ArgumentParser(description="Extract real GitHub PR tasks")
    parser.add_argument("--repo", help="GitHub repo, e.g. pallets/click")
    parser.add_argument("--pr", type=int, help="PR number")
    parser.add_argument("--suite", default=DEFAULT_SUITE)
    parser.add_argument("--config", help="Batch config JSON file")
    args = parser.parse_args()

    check_gh_auth()
    suite_dir = SUITES_DIR / args.suite

    if args.config:
        with open(args.config, encoding="utf-8") as f:
            config = json.load(f)
        tasks = config.get("tasks", [])
        print(f"Extracting {len(tasks)} tasks...")
        for t in tasks:
            tc, diff = make_task(t["repo"], t["pr"], t.get("suite", args.suite))
            write_task(suite_dir / tc["id"], tc, diff)
        print(f"Done: {len(tasks)} tasks -> {suite_dir}")
    elif args.repo and args.pr:
        tc, diff = make_task(args.repo, args.pr, args.suite)
        write_task(suite_dir / tc["id"], tc, diff)
        print(f"Done: {suite_dir / tc['id']}")
    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
