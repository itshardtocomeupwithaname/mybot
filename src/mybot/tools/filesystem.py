from __future__ import annotations

import json
from pathlib import Path

from mybot.tools.paths import safe_path

_DEFAULT_READ_LIMIT = 2000
_MAX_TEXT_CHARS = 50000


def _resolve_requested_path(path: str, workdir: Path) -> Path:
    requested = Path(path).expanduser()
    if requested.is_absolute():
        return requested.resolve()
    return (workdir / requested).resolve()


def run_read(
    path: str,
    workdir: Path,
    limit: int | None = None,
    offset: int = 1,
    show_line_numbers: bool = True,
    approval_override: bool = False,
) -> str:
    try:
        try:
            fp = safe_path(path, workdir)
        except ValueError:
            if not approval_override:
                return json.dumps(
                    {
                        "kind": "file_read.authorization_required",
                        "path": path,
                        "workdir": str(workdir),
                        "limit": limit,
                        "offset": offset,
                        "show_line_numbers": show_line_numbers,
                    },
                    ensure_ascii=False,
                )
            fp = _resolve_requested_path(path, workdir)
        lines = fp.read_text(encoding="utf-8").splitlines()
        total = len(lines)
        start = max(1, offset)
        if start > total and total > 0:
            return f"Error: offset {start} is beyond end of file ({total} lines)"

        window = _DEFAULT_READ_LIMIT if limit is None else max(1, limit)
        end = min(total, start + window - 1)
        selected = lines[start - 1 : end]

        if show_line_numbers:
            body = "\n".join(f"{idx}: {line}" for idx, line in enumerate(selected, start=start))
        else:
            body = "\n".join(selected)

        header = f"File: {path}\nLines: {start}-{end if total else 0} of {total}"
        if end < total:
            header += f"\nMore: {total - end} additional lines not shown. Use offset={end + 1} to continue."
        else:
            header += f"\nEnd of file - total {total} lines"
        text = f"{header}\n\n{body}" if body else header
        return text[:_MAX_TEXT_CHARS]
    except Exception as e:
        return f"Error: {e}"


def run_write(path: str, content: str, workdir: Path) -> str:
    try:
        fp = safe_path(path, workdir)
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(content, encoding="utf-8")
        return f"Wrote {len(content)} bytes to {path}"
    except Exception as e:
        return f"Error: {e}"


def run_replace_in_file(
    path: str,
    old_text: str,
    new_text: str,
    workdir: Path,
    expected_count: int | None = None,
    replace_all: bool = False,
) -> str:
    try:
        fp = safe_path(path, workdir)
        content = fp.read_text(encoding="utf-8")
        match_count = content.count(old_text)
        if match_count == 0:
            return f"Error: Text not found in {path}"
        if replace_all and expected_count is not None and match_count != expected_count:
            return f"Error: expected {expected_count} matches, found {match_count} in {path}"
        if expected_count is not None and match_count != expected_count:
            return f"Error: expected {expected_count} matches, found {match_count} in {path}"
        if not replace_all and expected_count is None and match_count != 1:
            return (
                f"Error: expected exactly 1 match in {path}, found {match_count}. "
                "Use expected_count or replace_all to make the intent explicit."
            )

        replace_count = match_count if replace_all else 1
        updated = content.replace(old_text, new_text, replace_count)
        fp.write_text(updated, encoding="utf-8")
        return (
            f"Replaced {replace_count} occurrence(s) in {path} "
            f"(matched {match_count} occurrence(s))"
        )
    except Exception as e:
        return f"Error: {e}"
