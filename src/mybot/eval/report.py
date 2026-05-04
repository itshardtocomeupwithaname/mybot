from __future__ import annotations

import json
import uuid
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from mybot.eval.models import EvalRunResult


def make_run_output_dir(base_dir: Path, model_id: str, started_at: datetime) -> Path:
    safe_model = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in model_id).strip("-") or "model"
    stamp = started_at.strftime("%Y-%m-%dT%H-%M-%S-%f")[:-3]
    suffix = uuid.uuid4().hex[:6]
    path = base_dir / f"{stamp}-{safe_model}-{suffix}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def write_json_report(run: EvalRunResult, output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    payload = asdict(run)
    path = output_dir / "report.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def write_markdown_report(run: EvalRunResult, output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Eval Report",
        "",
        f"- run_id: {run.run_id}",
        f"- provider: {run.provider}",
        f"- model_id: {run.model_id}",
        f"- total: {run.summary.total}",
        f"- passed: {run.summary.passed}",
        f"- failed: {run.summary.failed}",
        f"- avg_score: {run.summary.avg_score:.2f}",
        f"- avg_requests: {run.summary.avg_requests:.2f}",
        f"- avg_duration_ms: {run.summary.avg_duration_ms:.2f}",
        "",
        "| task | suite | type | success | score | requests | modified |",
        "|------|-------|------|---------|-------|----------|----------|",
    ]
    for result in run.results:
        modified = ", ".join(result.modified_files) if result.modified_files else "-"
        lines.append(
            f"| {result.task_id} | {result.suite} | {result.task_type} | {'yes' if result.success else 'no'} | {result.score}/{result.max_score} | {result.request_count} | {modified} |"
        )
    failed = [result for result in run.results if not result.success]
    if failed:
        lines.extend(["", "## Failed Tasks", ""])
        for result in failed:
            lines.append(f"### {result.task_id}")
            lines.append("")
            if result.error:
                lines.append(f"- error: `{result.error}`")
            if result.failure_category:
                lines.append(f"- failure_category: `{result.failure_category}`")
            if result.phase_summary:
                lines.append("- phase_summary:")
                for item in result.phase_summary:
                    lines.append(f"  - {item}")
            for check in result.checks:
                if not check.passed:
                    lines.append(f"- failed check `{check.type}`: {check.detail}")
            lines.append("")
    path = output_dir / "report.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
