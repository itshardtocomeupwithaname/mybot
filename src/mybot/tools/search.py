"""glob 文件匹配 + grep 内容搜索，纯 Python 实现，跨平台。"""

from __future__ import annotations

import glob as _glob
import re
from pathlib import Path


def run_glob(pattern: str, workdir: Path) -> str:
    """
    在 workdir 下按 glob 模式匹配文件路径，返回相对路径列表。
    支持 ** 递归匹配。上限 200 条。
    """
    try:
        matches = _glob.glob(pattern, root_dir=str(workdir), recursive=True)
        if not matches:
            return "No matches."
        matches.sort()
        lines = matches[:200]
        result = "\n".join(lines)
        if len(matches) > 200:
            result += f"\n... ({len(matches) - 200} more)"
        return result
    except Exception as e:
        return f"Error: {e}"


def run_grep(
    pattern: str,
    workdir: Path,
    glob_filter: str | None = None,
    context: int = 0,
) -> str:
    """
    在 workdir 下递归搜索文件内容，返回匹配行（file:line_no: text）。
    - pattern: 正则表达式
    - glob_filter: 文件类型过滤（如 "*.py"），None 则搜索所有文件
    - context: 每个匹配前后保留 N 行上下文
    上限 200 条匹配，50000 字符截断。
    """
    try:
        regex = re.compile(pattern)
    except re.error as e:
        return f"Error: invalid regex: {e}"

    matches: list[str] = []

    if glob_filter:
        paths = workdir.rglob(glob_filter)
    else:
        paths = workdir.rglob("*")

    for fp in paths:
        if not fp.is_file():
            continue
        try:
            lines = fp.read_text(encoding="utf-8", errors="replace").splitlines()
        except (UnicodeDecodeError, PermissionError):
            continue

        rel = fp.relative_to(workdir)
        for i, line in enumerate(lines):
            if regex.search(line):
                lineno = i + 1
                if context > 0:
                    start = max(0, i - context)
                    end = min(len(lines), i + context + 1)
                    for j in range(start, end):
                        prefix = ">>>" if j == i else "   "
                        matches.append(f"{rel}:{j + 1}:{prefix} {lines[j]}")
                    matches.append("")  # blank line between groups
                else:
                    matches.append(f"{rel}:{lineno}: {line}")

                if len(matches) >= 200:
                    break
        if len(matches) >= 200:
            break

    if not matches:
        return "No matches."

    result = "\n".join(matches)
    if len(result) > 50000:
        result = result[:50000] + "\n... (truncated)"
    return result
