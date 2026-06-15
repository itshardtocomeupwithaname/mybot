from __future__ import annotations

import argparse
import json
import time
from dataclasses import replace, asdict
from datetime import datetime
from pathlib import Path

from mybot.app.config import load_settings
from mybot.eval.loader import filter_tasks, load_all_tasks
from mybot.eval.models import EvalSummary, TaskResult
from mybot.eval.report import make_run_output_dir, write_json_report, write_markdown_report
from mybot.eval.runner import run_task
from mybot.llm.client import create_llm_client


REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_TASKS_ROOT = REPO_ROOT / "eval" / "suites"
DEFAULT_RESULTS_DIR = REPO_ROOT / "eval" / "results"
DEFAULT_WORKDIR = REPO_ROOT


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run suite-based evals for mybot.")
    parser.add_argument("--config", type=Path, default=None, help="Path to config.json")
    parser.add_argument("--tasks-root", type=Path, default=DEFAULT_TASKS_ROOT, help="Task suite root")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_RESULTS_DIR, help="Directory for eval reports")
    parser.add_argument("--workdir", type=Path, default=DEFAULT_WORKDIR, help="Workspace root used for eval runs")
    parser.add_argument("--suite", action="append", default=[], help="Only run matching suite(s)")
    parser.add_argument("--task-id", action="append", default=[], help="Only run matching task id(s)")
    parser.add_argument("--resume-from", type=Path, default=None, help="Resume from existing output directory")
    return parser


def _load_completed(results_path: Path) -> set[str]:
    if not results_path.exists():
        return set()
    done: set[str] = set()
    with results_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    rec = json.loads(line)
                    done.add(rec["task_id"])
                except (json.JSONDecodeError, KeyError):
                    pass
    return done


def _append_result(results_path: Path, task_id: str, result: dict) -> None:
    with results_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"task_id": task_id, **result}, ensure_ascii=False, default=str) + "\n")


def _write_interim_report(results_path: Path, output_dir: Path, model_id: str, total: int, started_at: str) -> None:
    rows: list[dict] = []
    with results_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    n = len(rows)
    passed = sum(1 for r in rows if r.get("success"))
    total_req = sum(r.get("request_count", 0) for r in rows)
    total_tools = sum(r.get("tool_call_count", 0) for r in rows)
    total_ms = sum(r.get("duration_ms", 0) for r in rows)
    avg_req = total_req / n if n else 0
    avg_tools = total_tools / n if n else 0
    avg_s = (total_ms / n / 1000) if n else 0
    print(f"  [interim {n}/{total}] pass={passed}/{n} fail={n-passed} avg_req={avg_req:.1f} avg_tools={avg_tools:.1f} avg_time={avg_s:.0f}s")


def build_summary(results) -> EvalSummary:
    total = len(results)
    passed = sum(1 for r in results if (r.success if hasattr(r, "success") else r.get("success")))
    failed = total - passed
    def _get(r, key, default=0):
        return getattr(r, key, None) if hasattr(r, key) else r.get(key, default)
    scores = []
    for r in results:
        score = _get(r, "score", 0)
        max_score = _get(r, "max_score", 1)
        scores.append(score / max_score if max_score else 0)
    avg_score = sum(scores) / len(scores) if scores else 0.0
    return EvalSummary(
        total=total,
        passed=passed,
        failed=failed,
        avg_score=avg_score,
        avg_requests=(sum(_get(r, "request_count", 0) for r in results) / total) if total else 0.0,
        avg_duration_ms=(sum(_get(r, "duration_ms", 0) for r in results) / total) if total else 0.0,
    )


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    settings = load_settings(args.config)
    settings = replace(settings, workdir=args.workdir.resolve(), stream_output=False, mcp_servers={})
    tasks = load_all_tasks(args.tasks_root.resolve())
    tasks = filter_tasks(tasks, list(args.suite), list(args.task_id))
    if not tasks:
        raise RuntimeError("No eval tasks selected")
    client = create_llm_client(settings)

    started_at = datetime.now().astimezone()

    if args.resume_from:
        output_dir = args.resume_from.resolve()
        output_dir.mkdir(parents=True, exist_ok=True)
        run_root = settings.workdir / "eval_runs" / output_dir.name
        skip_tasks = _load_completed(output_dir / "results.jsonl")
        pending = [t for t in tasks if t.id not in skip_tasks]
        print(f"Resuming from {output_dir.name}: {len(skip_tasks)} done, {len(pending)} remaining")
        tasks = pending
        if not tasks:
            print("All tasks already completed. Generating final report...")
            _write_interim_report(output_dir / "results.jsonl", output_dir, settings.model_id, 0, started_at.isoformat())
            return 0
    else:
        output_dir = make_run_output_dir(args.output_dir.resolve(), settings.model_id, started_at)
        run_root = settings.workdir / "eval_runs" / output_dir.name
        skip_tasks = set()
        (output_dir / "results.jsonl").write_text("", encoding="utf-8")

    results_path = output_dir / "results.jsonl"
    total = len(tasks)
    completed_count = len(skip_tasks)

    print(f"Output: {output_dir}")
    print(f"Run root: {run_root}")
    print(f"Tasks: {total}")
    print()

    for i, task in enumerate(tasks, 1):
        seq = completed_count + i
        print(f"[{seq}/{seq + total - i}] {task.id} ({task.title}) ...", end=" ", flush=True)
        t0 = time.perf_counter()
        try:
            result = run_task(
                task,
                settings=settings,
                client=client,
                run_root=run_root,
                selected_suites=list(args.suite),
                selected_tasks=list(args.task_id),
            )
            elapsed = time.perf_counter() - t0
            status = "PASS" if result.success else "FAIL"
            tool_count = len(result.tool_calls)
            detail = f"{result.request_count}req {tool_count}tools"
            if not result.success:
                detail += f" score={result.score}/{result.max_score}"
            if result.error:
                detail += f" err={result.error[:60]}"
            print(f"{status} {elapsed:.1f}s [{detail}]")

            _append_result(results_path, task.id, {
                "success": result.success,
                "score": result.score,
                "max_score": result.max_score,
                "duration_ms": result.duration_ms,
                "request_count": result.request_count,
                "input_tokens": result.input_tokens,
                "output_tokens": result.output_tokens,
                "tool_call_count": tool_count,
                "error": result.error,
                "final_answer": result.final_answer[:200],
                "failure_category": result.failure_category,
                "modified_files": result.modified_files,
                "checks": [asdict(check) for check in result.checks],
            })

            if i % 10 == 0 or i == total:
                _write_interim_report(results_path, output_dir, settings.model_id, total, started_at.isoformat())

        except Exception as exc:
            elapsed = time.perf_counter() - t0
            print(f"CRASH {elapsed:.1f}s 0req 0tools {type(exc).__name__}: {exc}")
            _append_result(results_path, task.id, {
                "success": False, "score": 0, "max_score": 1,
                "duration_ms": int(elapsed * 1000), "request_count": 0,
                "input_tokens": 0, "output_tokens": 0,
                "tool_call_count": 0,
                "error": f"{type(exc).__name__}: {exc}",
                "final_answer": "", "failure_category": "runtime_error",
            })

    # Final report
    _write_interim_report(results_path, output_dir, settings.model_id, total, started_at.isoformat())
    rows = [json.loads(l) for l in results_path.read_text(encoding="utf-8").strip().split("\n") if l]
    failed_tasks = [r for r in rows if not r.get("success")]
    if failed_tasks:
        print("  Failed tasks:")
        for r in failed_tasks:
            err = r.get("error")
            print(f"    {r['task_id']}: {(err or '?')[:100]}")
    summary = build_summary([r for r in rows])
    print(f"\nDone: {summary.passed}/{summary.total} passed ({summary.failed} failed)")
    print(f"Results: {results_path}")
    return 0 if summary.failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
