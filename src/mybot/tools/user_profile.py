from __future__ import annotations

import shutil
from pathlib import Path

from mybot.app.config import USER_PROFILE_FILENAME
from mybot.app.steering_sync import TEMPLATES_DIR

_DEFAULT_READ_LIMIT = 200
_MAX_TEXT_CHARS = 50000


def _profile_path(user_root: Path) -> Path:
    return (user_root / USER_PROFILE_FILENAME).resolve()


def _ensure_user_profile(user_root: Path) -> Path:
    fp = _profile_path(user_root)
    if fp.is_file():
        return fp

    template = TEMPLATES_DIR / USER_PROFILE_FILENAME
    if not template.is_file():
        raise FileNotFoundError(f"User profile template missing: {template}")

    fp.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(template, fp)
    return fp


def run_read_user_profile(
    user_root: Path,
    limit: int | None = None,
    offset: int = 1,
    show_line_numbers: bool = True,
) -> str:
    try:
        fp = _ensure_user_profile(user_root)
        lines = fp.read_text(encoding="utf-8").splitlines()
        total = len(lines)
        start = max(1, offset)
        if start > total and total > 0:
            return f"Error: offset {start} is beyond end of USER.md ({total} lines)"

        window = _DEFAULT_READ_LIMIT if limit is None else max(1, limit)
        end = min(total, start + window - 1)
        selected = lines[start - 1 : end]

        if show_line_numbers:
            body = "\n".join(f"{idx}: {line}" for idx, line in enumerate(selected, start=start))
        else:
            body = "\n".join(selected)

        header = f"User profile: {fp}\nLines: {start}-{end if total else 0} of {total}"
        if end < total:
            header += f"\nMore: {total - end} additional lines not shown"
        text = f"{header}\n\n{body}" if body else header
        return text[:_MAX_TEXT_CHARS]
    except Exception as e:
        return f"Error: {e}"


def run_update_user_profile(
    old_text: str,
    new_text: str,
    user_root: Path,
    expected_count: int | None = None,
    replace_all: bool = False,
) -> str:
    try:
        fp = _ensure_user_profile(user_root)
        content = fp.read_text(encoding="utf-8")
        match_count = content.count(old_text)
        if match_count == 0:
            return "Error: Text not found in USER.md"
        if expected_count is not None and match_count != expected_count:
            return f"Error: expected {expected_count} matches, found {match_count} in USER.md"
        if not replace_all and expected_count is None and match_count != 1:
            return (
                f"Error: expected exactly 1 match in USER.md, found {match_count}. "
                "Use expected_count or replace_all to make the intent explicit."
            )

        replace_count = match_count if replace_all else 1
        updated = content.replace(old_text, new_text, replace_count)
        fp.write_text(updated, encoding="utf-8")
        return (
            f"Replaced {replace_count} occurrence(s) in USER.md "
            f"at {fp} (matched {match_count} occurrence(s))"
        )
    except Exception as e:
        return f"Error: {e}"
