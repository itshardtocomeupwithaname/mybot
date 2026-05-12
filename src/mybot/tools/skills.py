from __future__ import annotations

from pathlib import Path

from mybot.app.skills_loader import SKILL_FILENAME, build_skills_summary, list_skill_entries

_DEFAULT_READ_LIMIT = 200
_MAX_TEXT_CHARS = 50000


def run_list_skills(workdir: Path) -> str:
    try:
        summary = build_skills_summary(workdir)
        return summary if summary else "<skills></skills>"
    except Exception as e:
        return f"Error: {e}"


def _resolve_skill_resource(skill_root: Path, resource: str) -> Path:
    rel = resource or SKILL_FILENAME
    candidate = Path(rel)
    if candidate.is_absolute():
        raise ValueError(f"Skill resource must be relative: {resource}")
    target = (skill_root / candidate).resolve()
    root = skill_root.resolve()
    if not target.is_relative_to(root):
        raise ValueError(f"Skill resource escapes skill directory: {resource}")
    return target


def run_read_skill(
    name: str,
    workdir: Path,
    resource: str = SKILL_FILENAME,
    limit: int | None = None,
    offset: int = 1,
    show_line_numbers: bool = True,
) -> str:
    try:
        entries = {entry.name: entry for entry in list_skill_entries(workdir)}
        entry = entries.get(name)
        if entry is None:
            return f"Error: Skill not found: {name}"

        fp = _resolve_skill_resource(entry.path, resource)
        if not fp.is_file():
            return f"Error: Skill resource is not a file: {resource}"

        lines = fp.read_text(encoding="utf-8").splitlines()
        total = len(lines)
        start = max(1, offset)
        if start > total and total > 0:
            return f"Error: offset {start} is beyond end of skill resource ({total} lines)"

        window = _DEFAULT_READ_LIMIT if limit is None else max(1, limit)
        end = min(total, start + window - 1)
        selected = lines[start - 1 : end]

        if show_line_numbers:
            body = "\n".join(f"{idx}: {line}" for idx, line in enumerate(selected, start=start))
        else:
            body = "\n".join(selected)

        header = (
            f"Skill: {entry.name}\n"
            f"Source: {entry.source}\n"
            f"Resource: {resource or SKILL_FILENAME}\n"
            f"Path: {fp}\n"
            f"Lines: {start}-{end if total else 0} of {total}"
        )
        if end < total:
            header += f"\nMore: {total - end} additional lines not shown"
        text = f"{header}\n\n{body}" if body else header
        return text[:_MAX_TEXT_CHARS]
    except Exception as e:
        return f"Error: {e}"
