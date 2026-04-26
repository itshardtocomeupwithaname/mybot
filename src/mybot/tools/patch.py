from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from mybot.tools.paths import safe_path


@dataclass
class _PatchOp:
    action: str
    path: str
    lines: list[str]


def run_apply_patch(patch: str, workdir: Path) -> str:
    """Apply a small file-oriented patch inside workdir."""
    try:
        ops = _parse_patch(patch)
        changed: list[str] = []
        for op in ops:
            fp = safe_path(op.path, workdir)
            if op.action == "add":
                _apply_add(fp, op)
                changed.append(f"added {op.path}")
            elif op.action == "delete":
                _apply_delete(fp, op)
                changed.append(f"deleted {op.path}")
            elif op.action == "update":
                _apply_update(fp, op)
                changed.append(f"updated {op.path}")
            else:
                return f"Error: Unknown patch action: {op.action}"
        return "Applied patch:\n" + "\n".join(f"- {item}" for item in changed)
    except Exception as e:
        return f"Error: {e}"


def _parse_patch(patch: str) -> list[_PatchOp]:
    lines = patch.splitlines()
    if not lines or lines[0].strip() != "*** Begin Patch":
        raise ValueError("Patch must start with '*** Begin Patch'")
    if lines[-1].strip() != "*** End Patch":
        raise ValueError("Patch must end with '*** End Patch'")

    ops: list[_PatchOp] = []
    current: _PatchOp | None = None
    for raw in lines[1:-1]:
        if raw.startswith("*** Add File: "):
            current = _start_op(ops, current, "add", raw.removeprefix("*** Add File: "))
        elif raw.startswith("*** Delete File: "):
            current = _start_op(ops, current, "delete", raw.removeprefix("*** Delete File: "))
        elif raw.startswith("*** Update File: "):
            current = _start_op(ops, current, "update", raw.removeprefix("*** Update File: "))
        else:
            if current is None:
                if raw.strip():
                    raise ValueError(f"Patch content appears before a file header: {raw}")
                continue
            current.lines.append(raw)

    if current is not None:
        ops.append(current)
    if not ops:
        raise ValueError("Patch contains no file operations")
    return ops


def _start_op(
    ops: list[_PatchOp], current: _PatchOp | None, action: str, path: str
) -> _PatchOp:
    if current is not None:
        ops.append(current)
    clean_path = path.strip()
    if not clean_path:
        raise ValueError("Patch file path cannot be empty")
    return _PatchOp(action=action, path=clean_path, lines=[])


def _apply_add(fp: Path, op: _PatchOp) -> None:
    if fp.exists():
        raise ValueError(f"File already exists: {op.path}")
    content_lines: list[str] = []
    for line in op.lines:
        if not line.startswith("+"):
            raise ValueError(f"Add File lines must start with '+': {op.path}")
        content_lines.append(line[1:])
    fp.parent.mkdir(parents=True, exist_ok=True)
    fp.write_text("\n".join(content_lines) + ("\n" if content_lines else ""), encoding="utf-8")


def _apply_delete(fp: Path, op: _PatchOp) -> None:
    if op.lines and any(line.strip() for line in op.lines):
        raise ValueError(f"Delete File cannot include body lines: {op.path}")
    if not fp.exists():
        raise ValueError(f"File does not exist: {op.path}")
    if fp.is_dir():
        raise ValueError(f"Refusing to delete directory: {op.path}")
    fp.unlink()


def _apply_update(fp: Path, op: _PatchOp) -> None:
    if not fp.exists():
        raise ValueError(f"File does not exist: {op.path}")
    original = fp.read_text(encoding="utf-8")
    had_trailing_newline = original.endswith("\n")
    content = original.splitlines()
    hunks = _split_hunks(op.lines, op.path)
    for hunk in hunks:
        old_lines, new_lines = _hunk_old_new(hunk, op.path)
        idx = _find_subsequence(content, old_lines)
        if idx < 0:
            raise ValueError(f"Hunk context not found in {op.path}")
        content[idx : idx + len(old_lines)] = new_lines
    text = "\n".join(content)
    if had_trailing_newline or text:
        text += "\n"
    fp.write_text(text, encoding="utf-8")


def _split_hunks(lines: list[str], path: str) -> list[list[str]]:
    hunks: list[list[str]] = []
    current: list[str] = []
    for line in lines:
        if line.startswith("@@"):
            if current:
                hunks.append(current)
            current = []
            continue
        if not line:
            current.append(" ")
        else:
            current.append(line)
    if current:
        hunks.append(current)
    if not hunks:
        raise ValueError(f"Update File requires at least one hunk: {path}")
    return hunks


def _hunk_old_new(hunk: list[str], path: str) -> tuple[list[str], list[str]]:
    old_lines: list[str] = []
    new_lines: list[str] = []
    for line in hunk:
        prefix = line[:1]
        text = line[1:]
        if prefix == " ":
            old_lines.append(text)
            new_lines.append(text)
        elif prefix == "-":
            old_lines.append(text)
        elif prefix == "+":
            new_lines.append(text)
        else:
            raise ValueError(f"Invalid hunk line in {path}: {line}")
    if not old_lines:
        raise ValueError(f"Update hunk must include context or removed lines: {path}")
    return old_lines, new_lines


def _find_subsequence(lines: list[str], needle: list[str]) -> int:
    if not needle:
        return -1
    last = len(lines) - len(needle)
    for idx in range(last + 1):
        if lines[idx : idx + len(needle)] == needle:
            return idx
    return -1
