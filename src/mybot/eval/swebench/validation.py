from __future__ import annotations

import re
import os
import subprocess
import sys
from pathlib import Path
from typing import Any


_VALIDATION_FAILURE_PATTERNS = [
    re.compile(pattern, re.IGNORECASE)
    for pattern in [
        r"\bFAILED\b",
        r"\bERRORS?\b",
        r"\bAssertionError\b",
        r"\bTraceback \(most recent call last\)",
        r"\b\d+\s+failed\b",
        r"\b\d+\s+errors?\b",
        r"E\s+assert\b",
        r"non-zero exit status",
        r"returned non-zero",
        r"validation failed",
        r"tests? failed",
    ]
]


def validation_feedback(
    result: dict[str, Any],
    *,
    repo_dir: Path | None = None,
    max_chars: int = 6000,
) -> str:
    text = validation_text(result)
    if not text:
        return ""

    feedback_parts: list[str] = []
    failure_feedback = failure_context(text, max_chars=max_chars)
    if failure_feedback:
        feedback_parts.append(failure_feedback)

    incomplete_feedback = incomplete_validation_feedback(text)
    if incomplete_feedback:
        feedback_parts.insert(0, incomplete_feedback)

    if repo_dir is not None:
        related_feedback = related_tests_feedback(repo_dir, text)
        if related_feedback:
            feedback_parts.insert(0, related_feedback)

    feedback = "\n".join(part for part in feedback_parts if part.strip()).strip()
    if len(feedback) > max_chars:
        feedback = feedback[-max_chars:]
    return feedback


def validation_text(result: dict[str, Any]) -> str:
    chunks = [
        str(result.get("final_answer") or ""),
        str(result.get("adapter_stdout") or ""),
        str(result.get("adapter_stderr") or ""),
    ]
    history_path = result.get("history_path")
    if history_path:
        try:
            history_text = Path(str(history_path)).read_text(encoding="utf-8", errors="replace")
        except OSError:
            history_text = ""
        if history_text:
            chunks.append("\n".join(history_text.splitlines()[-500:]))
    return "\n".join(chunk for chunk in chunks if chunk.strip())


def failure_context(text: str, *, max_chars: int = 6000) -> str:
    lines = text.splitlines()
    selected: list[str] = []
    for index, line in enumerate(lines):
        if any(pattern.search(line) for pattern in _VALIDATION_FAILURE_PATTERNS):
            start = max(0, index - 4)
            end = min(len(lines), index + 8)
            block = lines[start:end]
            if selected:
                selected.append("...")
            selected.extend(block)
            if len("\n".join(selected)) >= max_chars:
                break
    return "\n".join(selected).strip()


def incomplete_validation_feedback(text: str) -> str:
    has_pytest_run = has_project_test_run(text)
    has_repro_only = bool(re.search(r"_repro\.py|_tmp_repro|reproduction", text, re.IGNORECASE)) and not has_pytest_run
    if has_repro_only:
        return "VALIDATION INCOMPLETE: Only a reproduction script was run. Project test suite was NOT executed."
    return ""


def related_tests_feedback(repo_dir: Path, text: str) -> str:
    changed_sources = changed_python_source_files(repo_dir)
    if not changed_sources:
        return ""

    related_tests = infer_related_test_files(repo_dir, changed_sources)
    if not related_tests:
        return ""

    missing = [test for test in related_tests if not mentions_path(text, test)]
    failed = [test for test in related_tests if related_test_reported_failed(text, test)]
    if not missing and not failed:
        return ""

    source_list = ", ".join(path.as_posix() for path in changed_sources[:5])
    if failed:
        test_list = ", ".join(path.as_posix() for path in failed[:8])
        return (
            "VALIDATION FAILED: The patch changes source files that have direct existing test files, "
            "and the previous attempt reported those related tests as failed or blocked. "
            f"Changed source files: {source_list}. Related tests needing a passing run: {test_list}. "
            "Fix the test environment or revise the patch; do not treat failed related tests as sufficient validation."
        )

    test_list = ", ".join(path.as_posix() for path in missing[:8])
    return (
        "VALIDATION INCOMPLETE: The patch changes source files that have direct existing test files, "
        "but the previous attempt did not show those tests being run. "
        f"Changed source files: {source_list}. Expected related existing tests: {test_list}. "
        "Run the relevant existing tests after editing and revise the patch if they fail."
    )


def run_related_tests_feedback(
    repo_dir: Path,
    *,
    timeout: int = 180,
    max_tests: int = 3,
    max_chars: int = 6000,
) -> str:
    changed_sources = changed_python_source_files(repo_dir)
    if not changed_sources:
        return ""

    related_tests = infer_related_test_files(repo_dir, changed_sources)[:max_tests]
    if not related_tests:
        return ""

    command = [sys.executable, "-m", "pytest", *[test.as_posix() for test in related_tests], "-q", "-x"]
    env = os.environ.copy()
    env.setdefault("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    src_dir = repo_dir / "src"
    if src_dir.exists():
        existing = env.get("PYTHONPATH")
        env["PYTHONPATH"] = str(src_dir) if not existing else f"{src_dir}{os.pathsep}{existing}"

    try:
        proc = subprocess.run(
            command,
            cwd=repo_dir,
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            check=False,
            errors="replace",
        )
    except subprocess.TimeoutExpired as exc:
        output = "\n".join(part for part in [exc.stdout or "", exc.stderr or ""] if part)
        return _format_related_test_run_feedback(
            command,
            status="timed out",
            output=output,
            max_chars=max_chars,
        )
    except OSError as exc:
        return _format_related_test_run_feedback(
            command,
            status=f"could not start: {type(exc).__name__}: {exc}",
            output="",
            max_chars=max_chars,
        )

    if proc.returncode == 0:
        return ""

    output = "\n".join(part for part in [proc.stdout, proc.stderr] if part)
    return _format_related_test_run_feedback(
        command,
        status=f"failed with exit code {proc.returncode}",
        output=output,
        max_chars=max_chars,
    )


def _format_related_test_run_feedback(command: list[str], *, status: str, output: str, max_chars: int) -> str:
    rendered_command = " ".join(command)
    output = output.strip()
    if len(output) > max_chars:
        output = output[-max_chars:]
    return (
        "RELATED TESTS FAILED: The SWE-bench adapter automatically ran directly related existing tests after "
        f"the patch, and the command `{rendered_command}` {status}. Revise the patch or fix the test environment.\n"
        f"{output}"
    ).strip()


def changed_python_source_files(repo_dir: Path) -> list[Path]:
    try:
        proc = subprocess.run(
            ["git", "diff", "--name-only", "--diff-filter=ACMR"],
            cwd=repo_dir,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except OSError:
        return []

    files: list[Path] = []
    for raw in proc.stdout.splitlines():
        path = Path(raw.strip())
        if is_python_source_file(path):
            files.append(path)
    return files


def is_python_source_file(path: Path) -> bool:
    if path.suffix != ".py":
        return False
    parts = {part.lower() for part in path.parts}
    name = path.name.lower()
    return "test" not in parts and "tests" not in parts and not name.startswith("test_") and not name.endswith("_test.py")


def infer_related_test_files(repo_dir: Path, source_files: list[Path]) -> list[Path]:
    test_files = existing_python_test_files(repo_dir)
    by_name: dict[str, list[Path]] = {}
    for test_file in test_files:
        by_name.setdefault(test_file.name.lower(), []).append(test_file)

    related: list[Path] = []
    seen: set[str] = set()
    for source_file in source_files:
        stem = source_file.stem.lower()
        candidates = [f"test_{stem}.py", f"{stem}_test.py", f"test{stem}.py"]
        for candidate in candidates:
            for test_file in by_name.get(candidate, []):
                key = test_file.as_posix()
                if key not in seen:
                    related.append(test_file)
                    seen.add(key)
    return related


def existing_python_test_files(repo_dir: Path) -> list[Path]:
    files: list[Path] = []
    for path in repo_dir.rglob("*.py"):
        rel = path.relative_to(repo_dir)
        if any(part in {".git", ".tox", ".venv", "venv", "build", "dist"} for part in rel.parts):
            continue
        name = path.name.lower()
        parts = {part.lower() for part in rel.parts}
        if "tests" in parts or name.startswith("test_") or name.endswith("_test.py"):
            files.append(rel)
    return files


def has_project_test_run(text: str) -> bool:
    return bool(re.search(r"python\s+-m\s+pytest|\bpytest\b|pytest\.main|unittest\.main", text))


def mentions_path(text: str, path: Path) -> bool:
    normalized_text = text.replace("\\", "/").lower()
    normalized_path = path.as_posix().lower()
    if normalized_path in normalized_text:
        return True
    return path.name.lower() in normalized_text and has_project_test_run(text)


def related_test_reported_failed(text: str, path: Path) -> bool:
    normalized_path = path.as_posix().lower()
    name = path.name.lower()
    lines = text.replace("\\", "/").splitlines()
    failure_terms = re.compile(
        r"\b(failed|failure|error|errors|traceback|attributeerror|typeerror|incompatible|environment issue|blocked)\b",
        re.IGNORECASE,
    )
    for index, line in enumerate(lines):
        lower_line = line.lower()
        if normalized_path not in lower_line and name not in lower_line:
            continue
        window = "\n".join(lines[index : min(len(lines), index + 4)])
        if failure_terms.search(window) and not re.search(r"\bpassed\b", window, re.IGNORECASE):
            return True
    return False
