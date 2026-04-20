"""glob 文件匹配 + grep 内容搜索，优先使用 rg，失败时回退纯 Python 实现。"""

from __future__ import annotations

import fnmatch
import glob as _glob
import re
import shutil
import subprocess
from pathlib import Path

_MAX_OUTPUT_CHARS = 50000
_DEFAULT_MAX_RESULTS = 200
_DEFAULT_MAX_MATCHES = 200
_IGNORED_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "__pycache__",
    ".pytest_cache",
    "build",
    "dist",
}


def run_glob(
    pattern: str,
    workdir: Path,
    path: str = ".",
    max_results: int = _DEFAULT_MAX_RESULTS,
    include_dirs: bool = False,
) -> str:
    root = _resolve_search_root(workdir, path)
    if isinstance(root, str):
        return root

    matches = _run_glob_rg(pattern, root, workdir, include_dirs)
    if matches is None:
        matches = _run_glob_python(pattern, root, workdir, include_dirs)
    if isinstance(matches, str):
        return matches
    return _format_list_result(matches, max_results=max_results)


def run_grep(
    pattern: str,
    workdir: Path,
    path: str = ".",
    include: str | None = None,
    exclude: str | None = None,
    case_sensitive: bool = False,
    max_matches: int = _DEFAULT_MAX_MATCHES,
    context: int = 0,
) -> str:
    root = _resolve_search_root(workdir, path)
    if isinstance(root, str):
        return root

    rg_result = _run_grep_rg(
        pattern,
        root,
        workdir,
        include=include,
        exclude=exclude,
        case_sensitive=case_sensitive,
        max_matches=max_matches,
        context=context,
    )
    if rg_result is None:
        return _run_grep_python(
            pattern,
            root,
            workdir,
            include=include,
            exclude=exclude,
            case_sensitive=case_sensitive,
            max_matches=max_matches,
            context=context,
        )
    return rg_result


def _resolve_search_root(workdir: Path, path: str) -> Path | str:
    root = (workdir / path).resolve()
    try:
        root.relative_to(workdir.resolve())
    except ValueError:
        return f"Error: path escapes workspace: {path}"
    if not root.exists():
        return f"Error: path not found: {path}"
    if not root.is_dir():
        return f"Error: path is not a directory: {path}"
    return root


def _run_glob_rg(pattern: str, root: Path, workdir: Path, include_dirs: bool) -> list[str] | None | str:
    if shutil.which("rg") is None:
        return None
    command = ["rg", "--files", "--glob", pattern]
    for name in sorted(_IGNORED_DIRS):
        command.extend(["--glob", f"!{name}/**"])
    if include_dirs:
        command.append("--glob")
        command.append("**/")
    try:
        proc = subprocess.run(
            command,
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            check=False,
        )
    except Exception:
        return None
    if proc.returncode not in (0, 1):
        return None
    matches = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    if include_dirs:
        dir_matches = []
        for found in matches:
            p = (root / found).resolve().parent
            try:
                rel = p.relative_to(workdir.resolve()).as_posix()
            except ValueError:
                continue
            if rel and rel not in dir_matches:
                dir_matches.append(rel)
        return sorted(dir_matches)
    return sorted(_to_workspace_relative(root, workdir, matches))


def _run_glob_python(pattern: str, root: Path, workdir: Path, include_dirs: bool) -> list[str] | str:
    try:
        matches = _glob.glob(pattern, root_dir=str(root), recursive=True)
        filtered: list[str] = []
        for match in sorted(matches):
            candidate = (root / match).resolve()
            if _is_ignored(candidate, workdir):
                continue
            if candidate.is_dir() and not include_dirs:
                continue
            if candidate.is_file() or candidate.is_dir():
                filtered.append(candidate.relative_to(workdir.resolve()).as_posix())
        return filtered
    except Exception as e:
        return f"Error: {e}"


def _run_grep_rg(
    pattern: str,
    root: Path,
    workdir: Path,
    *,
    include: str | None,
    exclude: str | None,
    case_sensitive: bool,
    max_matches: int,
    context: int,
) -> str | None:
    if shutil.which("rg") is None:
        return None
    command = [
        "rg",
        "--line-number",
        "--color",
        "never",
        "--max-count",
        str(max_matches),
    ]
    if not case_sensitive:
        command.append("--ignore-case")
    if context > 0:
        command.extend(["--context", str(context)])
    if include:
        command.extend(["--glob", include])
    if exclude:
        command.extend(["--glob", f"!{exclude}"])
    for name in sorted(_IGNORED_DIRS):
        command.extend(["--glob", f"!{name}/**"])
    command.extend([pattern, "."])
    try:
        proc = subprocess.run(
            command,
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            check=False,
        )
    except Exception:
        return None
    if proc.returncode not in (0, 1):
        return None
    if proc.returncode == 1 or not proc.stdout.strip():
        return "No matches."

    lines = []
    match_count = 0
    for raw in proc.stdout.splitlines():
        if not raw.strip() or raw.startswith("--"):
            continue
        parsed = _parse_rg_line(raw)
        if parsed is None:
            continue
        rel_path, line_no, sep, text = parsed
        abs_path = (root / rel_path).resolve()
        if _is_ignored(abs_path, workdir):
            continue
        workspace_rel = abs_path.relative_to(workdir.resolve()).as_posix()
        prefix = ">>>" if sep == ":" else "..."
        lines.append(f"{workspace_rel}:{line_no}: {prefix} {text}")
        if sep == ":":
            match_count += 1
    if not lines:
        return "No matches."
    result = "\n".join(lines)
    if len(result) > _MAX_OUTPUT_CHARS:
        result = result[:_MAX_OUTPUT_CHARS] + "\n... (truncated)"
    if match_count >= max_matches:
        result += f"\n... (stopped after {max_matches} matches)"
    return result


def _run_grep_python(
    pattern: str,
    root: Path,
    workdir: Path,
    *,
    include: str | None,
    exclude: str | None,
    case_sensitive: bool,
    max_matches: int,
    context: int,
) -> str:
    try:
        flags = 0 if case_sensitive else re.IGNORECASE
        regex = re.compile(pattern, flags)
    except re.error as e:
        return f"Error: invalid regex: {e}"

    lines_out: list[str] = []
    match_count = 0
    for fp in root.rglob("*"):
        if not fp.is_file() or _is_ignored(fp, workdir):
            continue
        rel_from_root = fp.relative_to(root).as_posix()
        if include and not fnmatch.fnmatch(rel_from_root, include):
            continue
        if exclude and fnmatch.fnmatch(rel_from_root, exclude):
            continue
        try:
            lines = fp.read_text(encoding="utf-8", errors="replace").splitlines()
        except (UnicodeDecodeError, PermissionError, OSError):
            continue

        rel = fp.relative_to(workdir.resolve()).as_posix()
        for i, line in enumerate(lines):
            if not regex.search(line):
                continue
            match_count += 1
            lineno = i + 1
            if context > 0:
                start = max(0, i - context)
                end = min(len(lines), i + context + 1)
                for j in range(start, end):
                    prefix = ">>>" if j == i else "..."
                    lines_out.append(f"{rel}:{j + 1}: {prefix} {lines[j]}")
            else:
                lines_out.append(f"{rel}:{lineno}: >>> {line}")
            if match_count >= max_matches:
                break
        if match_count >= max_matches:
            break

    if not lines_out:
        return "No matches."

    result = "\n".join(lines_out)
    if len(result) > _MAX_OUTPUT_CHARS:
        result = result[:_MAX_OUTPUT_CHARS] + "\n... (truncated)"
    if match_count >= max_matches:
        result += f"\n... (stopped after {max_matches} matches)"
    return result


def _parse_rg_line(line: str) -> tuple[str, int, str, str] | None:
    match = re.match(r"^(.*?)([:\-])(\d+)([:\-])(.*)$", line)
    if not match:
        return None
    path, sep1, line_no, sep2, text = match.groups()
    sep = ":" if sep1 == ":" and sep2 == ":" else "-"
    return path, int(line_no), sep, text.strip()


def _to_workspace_relative(root: Path, workdir: Path, matches: list[str]) -> list[str]:
    rels = []
    for match in matches:
        try:
            rels.append((root / match).resolve().relative_to(workdir.resolve()).as_posix())
        except ValueError:
            continue
    return rels


def _is_ignored(path: Path, workdir: Path) -> bool:
    try:
        rel_parts = path.resolve().relative_to(workdir.resolve()).parts
    except ValueError:
        return True
    return any(part in _IGNORED_DIRS for part in rel_parts)


def _format_list_result(items: list[str], *, max_results: int) -> str:
    if not items:
        return "No matches."
    shown = items[: max(1, max_results)]
    result = "\n".join(shown)
    if len(items) > len(shown):
        result += f"\n... ({len(items) - len(shown)} more)"
    return result[:_MAX_OUTPUT_CHARS]
