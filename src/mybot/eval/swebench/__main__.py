from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Optional

import typer

from mybot.eval.swebench.evaluate import evaluate_patch_locally, run_local_test_verification
from mybot.eval.swebench.harness import run_official_harness
from mybot.eval.swebench.loader import DEFAULT_DATASET, DEFAULT_SPLIT, load_instances, load_instances_file
from mybot.eval.swebench.patch import collect_patch, collect_status, modified_files_from_status
from mybot.eval.swebench.predictions import prediction_record, write_predictions_jsonl
from mybot.eval.swebench.report import write_instance_report
from mybot.eval.swebench.runner import build_prompt, run_mybot_task
from mybot.eval.swebench.workspace import prepare_workspace, safe_instance_dir_name


app = typer.Typer(help="Generate mybot patches for SWE-bench instances.")


def _default_run_root() -> Path:
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%S")
    return Path("eval_runs") / "swebench" / timestamp


@app.command("run")
def run_command(
    instance_id: Optional[str] = typer.Option(None, "--instance-id", help="SWE-bench instance id."),
    limit: Optional[int] = typer.Option(None, "--limit", min=1, help="Maximum number of instances to run."),
    dataset: str = typer.Option(DEFAULT_DATASET, "--dataset", help="Hugging Face dataset name."),
    split: str = typer.Option(DEFAULT_SPLIT, "--split", help="Dataset split."),
    instances_file: Optional[Path] = typer.Option(
        None,
        "--instances-file",
        help="Local JSON/JSONL file with SWE-bench instance records. Bypasses Hugging Face loading.",
    ),
    predictions_path: Optional[Path] = typer.Option(
        None,
        "--predictions-path",
        help="Existing predictions.jsonl to evaluate with --run-harness without generating patches.",
    ),
    run_root: Optional[Path] = typer.Option(None, "--run-root", help="Directory for cloned repos and reports."),
    repo_cache_dir: Optional[Path] = typer.Option(
        None,
        "--repo-cache-dir",
        help="Directory for cached bare Git mirrors. Defaults to eval_runs/swebench_repo_cache.",
    ),
    use_repo_cache: bool = typer.Option(True, "--repo-cache/--no-repo-cache", help="Reuse bare repo mirrors across instances."),
    config: Optional[Path] = typer.Option(None, "--config", "-c", help="Path to mybot config.json."),
    max_requests: Optional[int] = typer.Option(80, "--max-requests", min=1, help="Maximum LLM requests per instance."),
    model_name: str = typer.Option("mybot", "--model-name", help="model_name_or_path value for predictions.jsonl."),
    approval_policy: str = typer.Option("risk_aware_auto", "--approval-policy", help="mybot bash approval policy."),
    force: bool = typer.Option(False, "--force", help="Replace existing per-instance workspace."),
    resume: bool = typer.Option(True, "--resume/--no-resume", help="Reuse existing per-instance reports in run_root."),
    enable_subagent: bool = typer.Option(True, "--enable-subagent/--disable-subagent"),
    enable_compaction: bool = typer.Option(True, "--enable-compaction/--disable-compaction"),
    task_timeout: Optional[int] = typer.Option(600, "--task-timeout", min=60, help="Per-task timeout in seconds."),
    max_attempts: int = typer.Option(1, "--max-attempts", min=1, help="Maximum local-validation repair attempts per instance."),
    auto_run_related_tests: bool = typer.Option(
        True,
        "--auto-run-related-tests/--no-auto-run-related-tests",
        help="After each patch attempt, run inferred related existing tests and feed failures into retries.",
    ),
    local_eval: bool = typer.Option(
        True,
        "--local-eval/--no-local-eval",
        help="Compare generated patch against gold patch locally after each instance.",
    ),
    run_local_tests: bool = typer.Option(
        False,
        "--run-local-tests/--no-run-local-tests",
        help="Run FAIL_TO_PASS/PASS_TO_PASS tests locally to verify the patch (requires deps install).",
    ),
    run_harness: bool = typer.Option(False, "--run-harness", help="Run official SWE-bench harness after patch generation."),
    harness_run_id: Optional[str] = typer.Option(None, "--harness-run-id", help="Run id passed to official harness."),
    harness_max_workers: int = typer.Option(1, "--harness-max-workers", min=1, help="Official harness max_workers."),
) -> None:
    """Run mybot on SWE-bench instances and write patch.diff reports."""
    if predictions_path is not None:
        if not run_harness:
            raise typer.BadParameter("--predictions-path requires --run-harness")
        root = (run_root or predictions_path.parent).resolve()
        run_id = harness_run_id or root.name
        typer.echo(f"Running official SWE-bench harness on existing predictions: {predictions_path}")
        harness_result = run_official_harness(
            predictions_path=predictions_path,
            dataset=dataset,
            split=split,
            run_id=run_id,
            max_workers=harness_max_workers,
            output_dir=root,
        )
        typer.echo(f"Official harness exit_code={harness_result['exit_code']} success={harness_result['success']}")
        raise typer.Exit(code=0 if harness_result["success"] else 1)

    if instance_id is None and limit is None:
        raise typer.BadParameter("Provide --instance-id or --limit to avoid accidental large runs.")

    root = (run_root or _default_run_root()).resolve()
    cache_dir = (repo_cache_dir or Path("eval_runs") / "swebench_repo_cache").resolve() if use_repo_cache else None
    if instances_file is not None:
        instances = load_instances_file(instances_file, instance_id=instance_id, limit=limit)
    else:
        instances = load_instances(dataset=dataset, split=split, instance_id=instance_id, limit=limit)
    typer.echo(f"Loaded {len(instances)} SWE-bench instance(s). Run root: {root}")
    prediction_records: list[dict[str, str]] = []
    predictions_out = root / "predictions.jsonl"

    for index, instance in enumerate(instances, start=1):
        report_dir = root / safe_instance_dir_name(instance.instance_id)
        run_json = report_dir / "run-task.json"
        report_json = report_dir / "report.json"

        if resume and not force and report_json.exists():
            existing = json.loads(report_json.read_text(encoding="utf-8"))
            if existing.get("run_result", {}).get("status") == "success":
                typer.echo(f"[{index}/{len(instances)}] {instance.instance_id}: reusing existing report")
                patch_text = _read_existing_patch(existing, report_dir)
                prediction_records.append(
                    prediction_record(
                        instance_id=instance.instance_id,
                        model_name=model_name,
                        patch_text=patch_text,
                    )
                )
                write_predictions_jsonl(prediction_records, predictions_out)
                continue
            typer.echo(f"[{index}/{len(instances)}] {instance.instance_id}: retrying previous error report")

        try:
            typer.echo(f"[{index}/{len(instances)}] {instance.instance_id}: preparing repo")
            repo_dir = prepare_workspace(
                instance,
                run_root=root,
                force=force or report_json.exists(),
                repo_cache_dir=cache_dir,
            )

            typer.echo(f"[{index}/{len(instances)}] {instance.instance_id}: running mybot")
            run_result = run_mybot_task(
                repo_dir=repo_dir,
                prompt=build_prompt(instance),
                output_json=run_json,
                config=config,
                max_requests=max_requests,
                approval_policy=approval_policy,
                enable_subagent=enable_subagent,
                enable_compaction=enable_compaction,
                timeout=task_timeout,
                max_attempts=max_attempts,
                auto_run_related_tests=auto_run_related_tests and max_attempts > 1,
            )

            patch_text = collect_patch(repo_dir)
            git_status = collect_status(repo_dir)
            modified_files = modified_files_from_status(git_status)

            local_evaluation = None
            if local_eval:
                local_evaluation = evaluate_patch_locally(
                    instance=instance,
                    repo_dir=repo_dir,
                    generated_patch=patch_text,
                )

            test_verification = None
            if run_local_tests and patch_text.strip():
                test_verification = run_local_test_verification(
                    instance=instance,
                    repo_dir=repo_dir,
                    generated_patch=patch_text,
                )

            report = write_instance_report(
                report_dir=report_dir,
                instance=instance,
                repo_dir=repo_dir,
                patch_text=patch_text,
                git_status=git_status,
                modified_files=modified_files,
                run_result=run_result,
                local_evaluation=local_evaluation,
                test_verification=test_verification,
            )
            status_line = (
                f"patch_non_empty={report['patch_non_empty']} "
                f"modified_files={len(modified_files)}"
            )
            if local_evaluation and local_evaluation.get("status") not in (None, "no_gold_patch"):
                status_line += f" local_eval={local_evaluation['status']}"
            if test_verification and test_verification.get("status") not in (None, "no_tests"):
                status_line += f" test={test_verification['status']}"
            typer.echo(f"[{index}/{len(instances)}] {instance.instance_id}: {status_line}")
        except Exception as exc:
            patch_text = ""
            _write_error_report(report_dir=report_dir, instance=instance, error=exc)
            typer.echo(f"[{index}/{len(instances)}] {instance.instance_id}: error={type(exc).__name__}: {exc}")

        prediction_records.append(
            prediction_record(
                instance_id=instance.instance_id,
                model_name=model_name,
                patch_text=patch_text,
            )
        )
        write_predictions_jsonl(prediction_records, predictions_out)

    typer.echo(f"Wrote SWE-bench predictions: {predictions_out}")

    if run_harness:
        run_id = harness_run_id or root.name
        typer.echo(f"Running official SWE-bench harness: run_id={run_id}")
        harness_result = run_official_harness(
            predictions_path=predictions_out,
            dataset=dataset,
            split=split,
            run_id=run_id,
            max_workers=harness_max_workers,
            output_dir=root,
        )
        typer.echo(f"Official harness exit_code={harness_result['exit_code']} success={harness_result['success']}")


def _read_existing_patch(report: dict, report_dir: Path) -> str:
    raw_path = report.get("patch_path")
    patch_path = Path(str(raw_path)) if raw_path else report_dir / "patch.diff"
    if not patch_path.is_absolute():
        patch_path = report_dir / patch_path
    return patch_path.read_text(encoding="utf-8") if patch_path.exists() else ""


def _write_error_report(*, report_dir: Path, instance, error: Exception) -> None:
    write_instance_report(
        report_dir=report_dir,
        instance=instance,
        repo_dir=report_dir / "repo",
        patch_text="",
        git_status="",
        modified_files=[],
        run_result={
            "status": "error",
            "strategy": "build-only",
            "final_answer": "",
            "error": f"{type(error).__name__}: {error}",
            "duration_ms": None,
            "request_count": 0,
            "input_tokens": None,
            "output_tokens": None,
            "session_id": None,
            "history_path": None,
        },
    )


if __name__ == "__main__":
    app()
