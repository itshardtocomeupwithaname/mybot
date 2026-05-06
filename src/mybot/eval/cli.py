from __future__ import annotations

import argparse
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from mybot.app.config import load_settings
from mybot.eval.loader import filter_tasks, load_all_tasks
from mybot.eval.report import make_run_output_dir, write_json_report, write_markdown_report
from mybot.eval.runner import run_tasks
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
    return parser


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
    output_dir = make_run_output_dir(args.output_dir.resolve(), settings.model_id, started_at)
    run_root = settings.workdir / "eval_runs" / output_dir.name
    run = run_tasks(
        tasks,
        settings=settings,
        client=client,
        run_root=run_root,
        started_at=started_at,
        selected_suites=list(args.suite),
        selected_tasks=list(args.task_id),
    )
    run = type(run)(
        run_id=output_dir.name,
        started_at=run.started_at,
        provider=run.provider,
        model_id=run.model_id,
        selected_suites=run.selected_suites,
        selected_tasks=run.selected_tasks,
        summary=run.summary,
        results=run.results,
    )
    json_path = write_json_report(run, output_dir)
    md_path = write_markdown_report(run, output_dir)
    print(f"Eval complete: {run.summary.passed}/{run.summary.total} passed")
    print(f"JSON report: {json_path}")
    print(f"Markdown report: {md_path}")
    return 0 if run.summary.failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
