from __future__ import annotations

import difflib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from mybot.eval.swebench.loader import SwebenchInstance


def parse_modified_files(patch_text: str) -> set[str]:
    files: set[str] = set()
    for line in patch_text.splitlines():
        for prefix in ("--- ", "+++ "):
            if line.startswith(prefix):
                path = line[len(prefix):]
                if path.startswith("a/") or path.startswith("b/"):
                    path = path[2:]
                if path != "/dev/null":
                    files.add(path)
    return files


def is_test_file(filepath: str) -> bool:
    parts = filepath.replace("\\", "/").split("/")
    return any(
        part.startswith("test_") or part.endswith("_test.py") or part == "tests"
        for part in parts
    )


def normalize_diff(diff_text: str) -> str:
    lines: list[str] = []
    for line in diff_text.splitlines():
        if line.startswith("@@ "):
            line = re.sub(r'@@ -\d+(?:,\d+)? \+\d+(?:,\d+)? @@', '@@ ... @@', line)
        lines.append(line.rstrip())
    return "\n".join(lines) + ("\n" if diff_text and not diff_text.endswith("\n") else "")


def compute_similarity(text1: str, text2: str) -> float:
    if not text1 and not text2:
        return 1.0
    if not text1 or not text2:
        return 0.0
    return difflib.SequenceMatcher(None, text1, text2).ratio()


def _reset_repo(repo_dir: Path) -> None:
    subprocess.run(
        ["git", "checkout", "-f", "HEAD"],
        cwd=repo_dir,
        capture_output=True,
    )
    subprocess.run(
        ["git", "clean", "-fd"],
        cwd=repo_dir,
        capture_output=True,
    )


def _git_apply_patch(repo_dir: Path, patch_text: str) -> bool:
    if not patch_text.strip():
        return False
    proc = subprocess.run(
        ["git", "apply", "-"],
        cwd=repo_dir,
        input=patch_text,
        capture_output=True,
        text=True,
    )
    return proc.returncode == 0


def _apply_and_compare_source_files(
    repo_dir: Path,
    gold_patch: str,
    generated_patch: str,
    target_files: set[str],
) -> dict[str, Any]:
    _reset_repo(repo_dir)

    comparisons: dict[str, Any] = {}
    all_match = True
    any_compared = False
    gold_apply_ok = True
    gen_apply_ok = True

    for filepath in sorted(target_files):
        repo_file = repo_dir / filepath
        if not repo_file.exists():
            continue

        gold_applied = _git_apply_patch(repo_dir, gold_patch)
        gold_content = repo_file.read_text(encoding="utf-8") if gold_applied and repo_file.exists() else None
        if not gold_applied:
            gold_apply_ok = False
        _reset_repo(repo_dir)

        gen_applied = _git_apply_patch(repo_dir, generated_patch)
        gen_content = repo_file.read_text(encoding="utf-8") if gen_applied and repo_file.exists() else None
        if not gen_applied:
            gen_apply_ok = False
        _reset_repo(repo_dir)

        if gold_applied and gen_applied and gold_content is not None and gen_content is not None:
            content_match = gold_content == gen_content
            comparisons[filepath] = {
                "match": content_match,
                "similarity": round(compute_similarity(gold_content, gen_content), 4),
            }
            all_match = all_match and content_match
            any_compared = True
        else:
            reasons: list[str] = []
            if not gold_applied:
                reasons.append("gold_apply_failed")
            if not gen_applied:
                reasons.append("gen_apply_failed")
            comparisons[filepath] = {
                "match": None,
                "error": "+".join(reasons),
            }
            if gold_applied or gen_applied:
                all_match = False

    return {
        "all_match": all_match and any_compared,
        "any_compared": any_compared,
        "gold_apply_ok": gold_apply_ok,
        "gen_apply_ok": gen_apply_ok,
        "file_comparisons": comparisons,
    }


def _composite_verdict(
    files_match: bool,
    diff_similarity: float,
    source_match: bool | None,
    missing_files: list[str],
    extra_files: list[str],
    source_file_similarities: dict[str, float] | None = None,
) -> tuple[str, str]:
    if source_match is True:
        return ("resolved", "Generated patch produces identical source code to gold patch.")

    if source_match is False:
        if source_file_similarities and all(s >= 0.95 for s in source_file_similarities.values()):
            avg_sim = sum(source_file_similarities.values()) / len(source_file_similarities)
            return ("likely_resolved", f"Source differs trivially from gold (avg similarity {avg_sim:.1%}).")
        return ("unresolved", "Patch modifies same files but resulting source differs from gold patch.")

    if not files_match:
        parts: list[str] = []
        if missing_files:
            parts.append(f"missing files: {', '.join(missing_files)}")
        if extra_files:
            parts.append(f"unexpected files: {', '.join(extra_files)}")
        detail = "; ".join(parts)
        return ("unresolved", f"Patch modifies different files — {detail}.")

    if files_match and diff_similarity > 0.7:
        pct = f"{diff_similarity:.1%}"
        return ("likely_resolved", f"Same files modified and diff similarity is {pct}.")

    return ("unknown", "Could not determine resolution status from available strategies.")


def _parse_test_list(test_str: str | None) -> list[str]:
    if not test_str:
        return []
    try:
        parsed = json.loads(test_str)
        if isinstance(parsed, list):
            return [str(t) for t in parsed]
    except (json.JSONDecodeError, TypeError):
        pass
    return []


def _install_deps(repo_dir: Path, timeout: int = 120) -> tuple[bool, str]:
    log_parts: list[str] = []
    for cmd in [
        [sys.executable, "-m", "pip", "install", "--quiet", "-e", "."],
        [sys.executable, "-m", "pip", "install", "--quiet", "-e", ".[dev]"],
        [sys.executable, "-m", "pip", "install", "--quiet", "-e", ".[test]"],
    ]:
        try:
            proc = subprocess.run(cmd, cwd=repo_dir, capture_output=True, text=True, timeout=timeout)
            log_parts.append(f"$ {' '.join(cmd[-3:])}: exit={proc.returncode}")
            if proc.returncode == 0:
                result = _fix_known_dep_issues(repo_dir, log_parts, timeout)
                return result if result is not None else (True, "\n".join(log_parts))
        except subprocess.TimeoutExpired:
            log_parts.append(f"$ {' '.join(cmd[-3:])}: TIMEOUT")
    return False, "\n".join(log_parts)


def _fix_known_dep_issues(repo_dir: Path, log_parts: list[str], timeout: int) -> tuple[bool, str] | None:
    """Post-install: detect and fix known dependency compatibility issues."""
    try:
        list_proc = subprocess.run(
            [sys.executable, "-m", "pip", "list", "--format=json"],
            capture_output=True, text=True, timeout=30,
        )
        if list_proc.returncode != 0:
            return None
        import json
        pkgs = {p["name"].lower(): p["version"] for p in json.loads(list_proc.stdout)}

        fixes: list[list[str]] = []
        flask_ver = pkgs.get("flask", "")
        werkzeug_ver = pkgs.get("werkzeug", "")
        if flask_ver and werkzeug_ver:
            flask_major = flask_ver.split(".")[0] if flask_ver else ""
            werk_major = werkzeug_ver.split(".")[0] if werkzeug_ver else ""
            if flask_major.isdigit() and int(flask_major) <= 2 and werk_major.isdigit() and int(werk_major) >= 3:
                fixes.append([sys.executable, "-m", "pip", "install", "--quiet", "werkzeug<3.0"])

        for fix_cmd in fixes:
            fix_proc = subprocess.run(fix_cmd, cwd=repo_dir, capture_output=True, text=True, timeout=timeout)
            log_parts.append(f"$ dep-fix {' '.join(fix_cmd[-3:])}: exit={fix_proc.returncode}")
        return True, "\n".join(log_parts)
    except Exception:
        return None


def _run_pytest_tests(
    repo_dir: Path,
    test_ids: list[str],
    timeout: int = 180,
    *,
    _tried_file_fallback: bool = False,
) -> tuple[bool, str, str]:
    if not test_ids:
        return True, "no_tests_to_run", ""
    log: list[str] = []
    any_passed = False
    any_failed = False
    all_skipped = True
    for tid in test_ids:
        cmd = [sys.executable, "-m", "pytest", tid, "-x", "-q", "--no-header", "-p", "no:cacheprovider", "-W", "ignore::DeprecationWarning"]
        try:
            proc = subprocess.run(cmd, cwd=repo_dir, capture_output=True, text=True, timeout=timeout)
            out = (proc.stderr or "") + (proc.stdout or "")
            if proc.returncode == 0:
                log.append(f"  {tid}: PASS")
                any_passed = True
                all_skipped = False
            elif proc.returncode == 5:
                log.append(f"  {tid}: SKIP (no tests collected)")
            else:
                tail = out.strip()[-300:] if out.strip() else str(proc.returncode)
                log.append(f"  {tid}: FAIL (exit={proc.returncode})")
                any_failed = True
                all_skipped = False
                if tail:
                    log.append(f"    {tail}")
        except subprocess.TimeoutExpired:
            log.append(f"  {tid}: TIMEOUT")
            any_failed = True
            all_skipped = False

    if all_skipped and not _tried_file_fallback:
        # All specific test IDs skipped; try running the parent test files
        file_ids = list({tid.split("::")[0] for tid in test_ids if "::" in tid})
        if file_ids:
            log.append("  (all skipped, retrying at file level)")
            return _run_pytest_tests(repo_dir, file_ids, timeout=timeout, _tried_file_fallback=True)
    raw_log = "\n".join(log)
    if any_failed:
        return False, "some_failed", raw_log
    if all_skipped:
        return False, "all_skipped", raw_log
    return True, "passed", raw_log
def run_local_test_verification(
    instance: SwebenchInstance,
    repo_dir: Path,
    generated_patch: str,
    *,
    install_timeout: int = 120,
    test_timeout: int = 180,
) -> dict[str, Any]:
    fail_to_pass = _parse_test_list(instance.fail_to_pass)
    pass_to_pass = _parse_test_list(instance.pass_to_pass)

    if not fail_to_pass and not pass_to_pass:
        return {"status": "no_tests", "reason": "Instance has no FAIL_TO_PASS or PASS_TO_PASS test lists."}

    result: dict[str, Any] = {
        "fail_to_pass_tests": fail_to_pass,
        "pass_to_pass_tests": pass_to_pass,
        "has_test_patch": bool(instance.test_patch),
    }

    _reset_repo(repo_dir)

    # Apply test_patch (if any) so that FAIL_TO_PASS test files exist
    test_patch_applied = False
    if instance.test_patch:
        test_patch_ok = _git_apply_patch(repo_dir, instance.test_patch)
        result["test_patch_applied"] = test_patch_ok
        test_patch_applied = test_patch_ok

    install_ok, install_log = _install_deps(repo_dir, timeout=install_timeout)
    result["install_ok"] = install_ok
    result["install_log"] = install_log
    if not install_ok:
        result["status"] = "install_failed"
        result["reason"] = "Could not install project dependencies."
        return result

    baseline_ok, baseline_reason, baseline_log = _run_pytest_tests(repo_dir, fail_to_pass, timeout=test_timeout)
    result["baseline_passed"] = baseline_ok
    result["baseline_reason"] = baseline_reason
    result["baseline_log"] = baseline_log

    if baseline_ok:
        result["status"] = "baseline_unexpected"
        result["reason"] = "FAIL_TO_PASS tests passed without the fix patch (bug may not be reproducible in this env)."
        return result

    if baseline_reason == "all_skipped":
        result["status"] = "tests_not_found"
        result["reason"] = "FAIL_TO_PASS test files not found in the cloned repository."
        return result

    # Revert test_patch + generated_patch, then apply both for fix verification
    _reset_repo(repo_dir)
    patch_applied = _git_apply_patch(repo_dir, generated_patch)
    result["patch_applied"] = patch_applied
    if not patch_applied:
        result["status"] = "patch_failed"
        result["reason"] = "Generated patch could not be applied."
        return result

    if test_patch_applied:
        if not _git_apply_patch(repo_dir, instance.test_patch):
            result["status"] = "test_patch_failed"
            result["reason"] = "Test patch could not be applied for fix verification."
            return result

    fix_ok, fix_reason, fix_log = _run_pytest_tests(repo_dir, fail_to_pass, timeout=test_timeout)
    result["fix_passed"] = fix_ok
    result["fix_reason"] = fix_reason
    result["fix_log"] = fix_log

    if fix_reason == "all_skipped":
        result["status"] = "tests_not_found"
        result["reason"] = "FAIL_TO_PASS test files not found after applying patch."
        return result

    if not fix_ok:
        result["status"] = "fix_failed"
        result["reason"] = "FAIL_TO_PASS tests still fail after applying the generated patch."
        return result

    if pass_to_pass:
        regression_ok, regression_reason, regression_log = _run_pytest_tests(repo_dir, pass_to_pass, timeout=test_timeout)
        result["regression_passed"] = regression_ok
        result["regression_reason"] = regression_reason
        result["regression_log"] = regression_log
        if regression_reason == "all_skipped":
            result["status"] = "tests_not_found"
            result["reason"] = "PASS_TO_PASS test files not found after applying patch."
            return result
        if not regression_ok:
            result["status"] = "regression_failed"
            result["reason"] = f"Patch passes FAIL_TO_PASS but breaks PASS_TO_PASS tests."
            return result
    else:
        result["regression_passed"] = None
        result["regression_log"] = ""

    result["status"] = "resolved"
    result["reason"] = f"FAIL_TO_PASS tests pass after patch{', PASS_TO_PASS tests also pass' if pass_to_pass else ''}."
    return result


def evaluate_patch_locally(
    instance: SwebenchInstance,
    repo_dir: Path,
    generated_patch: str,
) -> dict[str, Any]:
    gold_patch = instance.patch
    if not gold_patch:
        return {
            "status": "no_gold_patch",
            "reason": "Instance has no gold patch for comparison.",
        }

    generated_patch = generated_patch or ""
    result: dict[str, Any] = {}

    gold_files = parse_modified_files(gold_patch)
    gen_files = parse_modified_files(generated_patch)

    gold_source_files = {f for f in gold_files if not is_test_file(f)}
    gen_source_files = {f for f in gen_files if not is_test_file(f)}

    files_match = gold_source_files == gen_source_files
    missing_files = sorted(gold_source_files - gen_source_files)
    extra_files = sorted(gen_source_files - gold_source_files)

    result["file_match"] = {
        "gold_source_files": sorted(gold_source_files),
        "generated_source_files": sorted(gen_source_files),
        "files_match": files_match,
        "missing_files": missing_files,
        "extra_files": extra_files,
    }

    gold_normalized = normalize_diff(gold_patch)
    gen_normalized = normalize_diff(generated_patch)
    diff_similarity = compute_similarity(gold_normalized, gen_normalized)

    result["diff_similarity"] = {
        "score": round(diff_similarity, 4),
    }

    source_comparison = _apply_and_compare_source_files(
        repo_dir, gold_patch, generated_patch, gold_source_files | gen_source_files
    )
    result["source_comparison"] = source_comparison

    source_match = source_comparison.get("all_match") if source_comparison.get("any_compared") else None

    source_file_similarities: dict[str, float] = {}
    for fp, comp in source_comparison.get("file_comparisons", {}).items():
        sim = comp.get("similarity")
        if sim is not None:
            source_file_similarities[fp] = sim

    status, reason = _composite_verdict(
        files_match=files_match,
        diff_similarity=diff_similarity,
        source_match=source_match,
        missing_files=missing_files,
        extra_files=extra_files,
        source_file_similarities=source_file_similarities or None,
    )
    result["status"] = status
    result["reason"] = reason

    return result
