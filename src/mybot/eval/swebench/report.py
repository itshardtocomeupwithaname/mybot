from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from mybot.eval.swebench.loader import SwebenchInstance


def _local_eval_markdown(local_eval: dict[str, Any] | None) -> list[str]:
    if not local_eval or local_eval.get("status") in (None, "no_gold_patch"):
        return []
    lines: list[str] = [
        "",
        "## Local Evaluation",
        "",
        f"- Status: `{local_eval['status']}`",
        f"- Reason: {local_eval.get('reason', '')}",
    ]
    fm = local_eval.get("file_match")
    if fm:
        lines.append("")
        lines.append("### File Match")
        lines.append(f"- Files match: `{fm['files_match']}`")
        if fm["missing_files"]:
            lines.append(f"- Missing files: `{', '.join(fm['missing_files'])}`")
        if fm["extra_files"]:
            lines.append(f"- Extra files: `{', '.join(fm['extra_files'])}`")
    ds = local_eval.get("diff_similarity")
    if ds:
        lines.append("")
        lines.append("### Diff Similarity")
        lines.append(f"- Score: `{ds['score']}`")
    sc = local_eval.get("source_comparison")
    if sc and sc.get("file_comparisons"):
        lines.append("")
        lines.append("### Source Comparison")
        lines.append(f"- All match: `{sc['all_match']}`")
        lines.append(f"- Gold apply OK: `{sc['gold_apply_ok']}`")
        lines.append(f"- Generated apply OK: `{sc['gen_apply_ok']}`")
        for fp, comp in sc["file_comparisons"].items():
            if comp.get("match") is not None:
                lines.append(f"- `{fp}`: match=`{comp['match']}` similarity=`{comp.get('similarity')}`")
            else:
                lines.append(f"- `{fp}`: error=`{comp.get('error')}`")
    return lines


def _test_verification_markdown(tv: dict[str, Any] | None) -> list[str]:
    if not tv or tv.get("status") in (None, "no_tests"):
        return []
    lines: list[str] = [
        "",
        "## Local Test Verification",
        "",
        f"- Status: `{tv['status']}`",
        f"- Reason: {tv.get('reason', '')}",
        f"- Install OK: `{tv.get('install_ok')}`",
        f"- Baseline: `{tv.get('baseline_reason', 'N/A')}`",
        f"- Patch applied: `{tv.get('patch_applied')}`",
        f"- Fix: `{tv.get('fix_reason', 'N/A')}`",
        f"- Regression: `{tv.get('regression_reason', 'N/A')}`",
    ]
    fail_tests = tv.get("fail_to_pass_tests", [])
    pass_tests = tv.get("pass_to_pass_tests", [])
    if fail_tests:
        lines.append("")
        lines.append(f"### FAIL_TO_PASS ({len(fail_tests)} tests)")
        for t in fail_tests:
            lines.append(f"- `{t}`")
    if pass_tests:
        lines.append("")
        lines.append(f"### PASS_TO_PASS ({len(pass_tests)} tests)")
        for t in pass_tests:
            lines.append(f"- `{t}`")
    return lines


def write_instance_report(
    *,
    report_dir: Path,
    instance: SwebenchInstance,
    repo_dir: Path,
    patch_text: str,
    git_status: str,
    modified_files: list[str],
    run_result: dict[str, Any],
    local_evaluation: dict[str, Any] | None = None,
    test_verification: dict[str, Any] | None = None,
) -> dict[str, Any]:
    report_dir.mkdir(parents=True, exist_ok=True)
    patch_path = report_dir / "patch.diff"
    final_answer_path = report_dir / "final_answer.txt"
    json_path = report_dir / "report.json"
    markdown_path = report_dir / "report.md"

    patch_path.write_text(patch_text, encoding="utf-8")
    final_answer_path.write_text(str(run_result.get("final_answer") or ""), encoding="utf-8")

    report = {
        "instance": asdict(instance),
        "repo_dir": str(repo_dir),
        "patch_path": str(patch_path),
        "patch_non_empty": bool(patch_text.strip()),
        "git_status": git_status,
        "modified_files": modified_files,
        "resolved": None,
        "evaluation": "not_run",
        "local_evaluation": local_evaluation,
        "test_verification": test_verification,
        "run_result": run_result,
    }
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    markdown_lines: list[str] = [
        f"# SWE-bench Result: {instance.instance_id}",
        "",
        f"- Repo: `{instance.repo}`",
        f"- Base commit: `{instance.base_commit}`",
        f"- Patch non-empty: `{report['patch_non_empty']}`",
        f"- Modified files: `{len(modified_files)}`",
        f"- Run status: `{run_result.get('status')}`",
        f"- Requests: `{run_result.get('request_count')}`",
        f"- Duration ms: `{run_result.get('duration_ms')}`",
        "- Official evaluation: `not_run`",
    ]
    if local_evaluation and local_evaluation.get("status") not in (None, "no_gold_patch"):
        local_status = local_evaluation["status"]
        lines_ = [
            f"- Local evaluation: `{local_status}`",
            f"- Local reason: {local_evaluation.get('reason', '')}",
        ]
        markdown_lines.extend(lines_)
    if test_verification and test_verification.get("status") not in (None, "no_tests"):
        markdown_lines.append(f"- Local test: `{test_verification['status']}`")
    markdown_lines.extend([
        "",
        "## Modified Files",
        "",
        *(f"- `{path}`" for path in modified_files),
    ])
    markdown_lines.extend(_local_eval_markdown(local_evaluation))
    markdown_lines.extend(_test_verification_markdown(test_verification))
    markdown_lines.extend([
        "",
        "## Error",
        "",
        str(run_result.get("error") or ""),
    ])

    markdown_path.write_text("\n".join(markdown_lines) + "\n", encoding="utf-8")
    return report
