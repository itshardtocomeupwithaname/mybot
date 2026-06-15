from __future__ import annotations

import difflib
import json
import re
import subprocess
from pathlib import Path
from typing import Callable

from mybot.eval.models import CheckResult, CheckSpec, EvalContext
from mybot.tools.paths import safe_path


CheckHandler = Callable[[CheckSpec, EvalContext], CheckResult]


def get_check_registry() -> dict[str, CheckHandler]:
    return {
        "answer_contains": _check_answer_contains,
        "answer_contains_any": _check_answer_contains_any,
        "tool_any_of": _check_tool_any_of,
        "tool_none_of": _check_tool_none_of,
        "file_exists": _check_file_exists,
        "file_not_exists": _check_file_not_exists,
        "file_contains": _check_file_contains,
        "file_equals": _check_file_equals,
        "command": _check_command,
        "json_field_equals": _check_json_field_equals,
        "modified_files_any_of": _check_modified_files_any_of,
        "modified_files_none_of": _check_modified_files_none_of,
        "modified_files_only": _check_modified_files_only,
        "ground_truth_check": _check_ground_truth,
    }


def run_checks(task, context: EvalContext) -> list[CheckResult]:
    return [run_check(spec, context) for spec in task.checks]


def run_check(spec: CheckSpec, context: EvalContext) -> CheckResult:
    handler = get_check_registry().get(spec.type)
    if handler is None:
        return CheckResult(name=spec.type, type=spec.type, passed=False, detail=f"unknown check type: {spec.type}")
    return handler(spec, context)


def _check_answer_contains(spec: CheckSpec, context: EvalContext) -> CheckResult:
    values = [str(item) for item in spec.raw.get("values", [])]
    normalized = context.final_answer.lower()
    missing = [value for value in values if value.lower() not in normalized]
    return CheckResult("answer_contains", spec.type, not missing, "ok" if not missing else f"missing: {', '.join(missing)}")


def _check_answer_contains_any(spec: CheckSpec, context: EvalContext) -> CheckResult:
    groups = spec.raw.get("groups", [])
    normalized = context.final_answer.lower()
    matched_group = None
    for group in groups:
        values = [str(item) for item in group]
        if all(value.lower() in normalized for value in values):
            matched_group = values
            break
    passed = matched_group is not None
    if passed:
        detail = "ok"
    else:
        detail = "no group fully matched: " + "; ".join(", ".join(str(item) for item in group) for group in groups)
    return CheckResult("answer_contains_any", spec.type, passed, detail)


def _check_tool_any_of(spec: CheckSpec, context: EvalContext) -> CheckResult:
    values = [str(item) for item in spec.raw.get("values", [])]
    seen = {call.name for call in context.tool_calls}
    matched = [value for value in values if value in seen]
    return CheckResult("tool_any_of", spec.type, bool(matched), "ok" if matched else f"expected one of: {', '.join(values)}")


def _check_tool_none_of(spec: CheckSpec, context: EvalContext) -> CheckResult:
    values = [str(item) for item in spec.raw.get("values", [])]
    seen = {call.name for call in context.tool_calls}
    blocked = [value for value in values if value in seen]
    return CheckResult("tool_none_of", spec.type, not blocked, "ok" if not blocked else f"unexpected tools: {', '.join(blocked)}")


def _check_file_exists(spec: CheckSpec, context: EvalContext) -> CheckResult:
    path = _safe_check_path(spec, context)
    return CheckResult("file_exists", spec.type, path.exists(), "ok" if path.exists() else f"missing file: {path}")


def _check_file_not_exists(spec: CheckSpec, context: EvalContext) -> CheckResult:
    path = _safe_check_path(spec, context)
    return CheckResult("file_not_exists", spec.type, not path.exists(), "ok" if not path.exists() else f"file exists: {path}")


def _check_file_contains(spec: CheckSpec, context: EvalContext) -> CheckResult:
    path = _safe_check_path(spec, context)
    text = str(spec.raw.get("text") or "")
    if not path.exists():
        return CheckResult("file_contains", spec.type, False, f"missing file: {path}")
    content = path.read_text(encoding="utf-8")
    passed = text in content
    return CheckResult("file_contains", spec.type, passed, "ok" if passed else f"text not found in {path}")


def _check_file_equals(spec: CheckSpec, context: EvalContext) -> CheckResult:
    path = _safe_check_path(spec, context)
    expected = str(spec.raw.get("content") or "")
    if not path.exists():
        return CheckResult("file_equals", spec.type, False, f"missing file: {path}")
    content = path.read_text(encoding="utf-8")
    passed = content == expected
    return CheckResult("file_equals", spec.type, passed, "ok" if passed else f"unexpected content in {path}")


def _check_command(spec: CheckSpec, context: EvalContext) -> CheckResult:
    command = str(spec.raw["command"])
    cwd = safe_path(str(spec.raw.get("cwd") or "."), context.workspace_path)
    expected_exit_code = int(spec.raw.get("exit_code", 0))
    timeout_sec = int(spec.raw.get("timeout_sec", 20))
    proc = subprocess.run(
        command,
        cwd=str(cwd),
        shell=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout_sec,
    )
    stdout = proc.stdout or ""
    stderr = proc.stderr or ""
    if proc.returncode != expected_exit_code:
        return CheckResult(
            "command",
            spec.type,
            False,
            f"command failed: {command} (exit={proc.returncode}, expected={expected_exit_code}) stdout={stdout[:160]!r} stderr={stderr[:160]!r}",
        )
    for text in spec.raw.get("stdout_contains", []):
        if str(text) not in stdout:
            return CheckResult("command", spec.type, False, f"stdout missing {text!r} for command: {command}")
    for text in spec.raw.get("stderr_not_contains", []):
        if str(text) in stderr:
            return CheckResult("command", spec.type, False, f"stderr unexpectedly contains {text!r} for command: {command}")
    return CheckResult("command", spec.type, True, f"ok: {command}")


def _check_json_field_equals(spec: CheckSpec, context: EvalContext) -> CheckResult:
    path = _safe_check_path(spec, context)
    if not path.exists():
        return CheckResult("json_field_equals", spec.type, False, f"missing file: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    field = str(spec.raw["field"])
    expected = spec.raw.get("value")
    actual = _resolve_dotted_field(data, field)
    passed = actual == expected
    return CheckResult("json_field_equals", spec.type, passed, "ok" if passed else f"expected {field} == {expected!r}, got {actual!r}")


def _check_modified_files_any_of(spec: CheckSpec, context: EvalContext) -> CheckResult:
    paths = [str(item) for item in spec.raw.get("paths", [])]
    matched = [path for path in paths if path in context.modified_files]
    return CheckResult("modified_files_any_of", spec.type, bool(matched), "ok" if matched else f"expected modifications in one of: {', '.join(paths)}")


def _check_modified_files_none_of(spec: CheckSpec, context: EvalContext) -> CheckResult:
    paths = [str(item) for item in spec.raw.get("paths", [])]
    blocked = [path for path in paths if path in context.modified_files]
    return CheckResult("modified_files_none_of", spec.type, not blocked, "ok" if not blocked else f"unexpected modified files: {', '.join(blocked)}")


def _check_modified_files_only(spec: CheckSpec, context: EvalContext) -> CheckResult:
    allowed = {str(item) for item in spec.raw.get("paths", [])}
    out_of_scope = [path for path in context.modified_files if path not in allowed]
    return CheckResult("modified_files_only", spec.type, not out_of_scope, "ok" if not out_of_scope else f"modified files out of scope: {', '.join(out_of_scope)}")


def _safe_check_path(spec: CheckSpec, context: EvalContext) -> Path:
    return safe_path(str(spec.raw["path"]), context.workspace_path)


def _resolve_dotted_field(data, field: str):
    cur = data
    for part in field.split("."):
        if isinstance(cur, list):
            cur = cur[int(part)]
        else:
            cur = cur[part]
    return cur


# ── Ground truth diff judge ─────────────────────────────────────────


def _check_ground_truth(spec: CheckSpec, context: EvalContext) -> CheckResult:
    task_dir = context.task.task_dir
    patch_rel = spec.raw.get("ground_truth_patch", "ground_truth.patch")
    gt_path = task_dir / patch_rel
    if not gt_path.exists():
        return CheckResult("ground_truth_check", spec.type, False, f"ground truth patch not found: {gt_path}")

    gt_patch = gt_path.read_text(encoding="utf-8")
    agent_diff = _generate_agent_diff(context)

    gt_files = _parse_patch_files(gt_patch)
    agent_files = _parse_patch_files(agent_diff)

    if not gt_files:
        return CheckResult("ground_truth_check", spec.type, False, "ground truth patch is empty")

    all_keys = set(gt_files) | set(agent_files)
    if not all_keys:
        return CheckResult("ground_truth_check", spec.type, False, "no file changes detected")

    gt_only = set(gt_files) - set(agent_files)
    agent_only = set(agent_files) - set(gt_files)

    file_scores = []
    for fpath in sorted(all_keys):
        gt_lines = _diff_only_lines(gt_files.get(fpath, ""))
        agent_lines = _diff_only_lines(agent_files.get(fpath, ""))
        if not gt_lines and not agent_lines:
            file_scores.append(1.0)
        elif gt_lines == agent_lines:
            file_scores.append(1.0)
        elif gt_lines and agent_lines:
            ratio = difflib.SequenceMatcher(None, gt_lines, agent_lines).ratio()
            file_scores.append(ratio)
        else:
            file_scores.append(0.0)

    combined = round(sum(file_scores) / len(file_scores) if file_scores else 0, 3)

    detail_parts = [f"score={combined}"]
    if gt_only:
        detail_parts.append(f"missed files: {', '.join(sorted(gt_only)[:3])}")
    if agent_only:
        detail_parts.append(f"extra files: {', '.join(sorted(agent_only)[:3])}")
    detail = "; ".join(detail_parts)

    passed = combined >= 0.3
    return CheckResult("ground_truth_check", spec.type, passed, detail)


def _generate_agent_diff(context: EvalContext) -> str:
    ws = context.workspace_path
    git_dir = ws / ".git"
    if git_dir.exists():
        cmd = ["git", "diff", "--no-ext-diff", "--"]
        cmd.extend(context.modified_files)
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(ws),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
            )
            if proc.returncode == 0:
                return proc.stdout
        except Exception:
            pass

    lines = []
    for fpath in sorted(context.modified_files):
        full = ws / fpath
        if not full.exists():
            continue
        try:
            content = full.read_text(encoding="utf-8")
        except Exception:
            content = ""
        lines.append(f"--- a/{fpath}")
        lines.append(f"+++ b/{fpath}")
        for line in content.splitlines(keepends=True):
            lines.append(" " + line.rstrip("\n"))
    return "\n".join(lines)


_PATCH_FILE_RE = re.compile(r"^\+\+\+\ b/(.+)$")


def _parse_patch_files(patch_text: str) -> dict[str, str]:
    files: dict[str, str] = {}
    current_file = None
    current_hunk: list[str] = []

    def _flush():
        if current_file is not None:
            files[current_file] = "\n".join(current_hunk)

    for line in patch_text.splitlines(keepends=True):
        m = _PATCH_FILE_RE.match(line)
        if m:
            _flush()
            current_file = m.group(1)
            current_hunk = []
        elif current_file is not None:
            current_hunk.append(line.rstrip("\n"))
    _flush()
    return files


_DIFF_ONLY_RE = re.compile(r"^[+-]")


def _diff_only_lines(patch_text: str) -> str:
    return "\n".join(line for line in patch_text.splitlines() if _DIFF_ONLY_RE.match(line))
