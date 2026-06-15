from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any


VALID_SUITES = {
    "local_swebench",
    "real_repos",
    "real_repos_clean",
}

VALID_TASK_TYPES = {
    "workspace_task",
    "repo_inspect_task",
    "single_file_fix_task",
    "git_repo_task",
}

VALID_EXECUTION_STRATEGIES = {
    "direct_execute",
    "inspect_only",
    "plan_then_execute",
    "plan_then_execute_fixup",
    "real_repo_fixup",
}


@dataclass(frozen=True)
class ExecutionConfig:
    strategy: str
    max_requests: int
    phase_limits: dict[str, int]
    allow_replan: bool
    replan_limit: int
    guard_profile: str


@dataclass(frozen=True)
class CheckSpec:
    type: str
    raw: dict[str, Any]


@dataclass(frozen=True)
class EvalTask:
    id: str
    title: str
    suite: str
    task_type: str
    prompt: str
    task_dir: Path
    workspace_target_dir: str
    seed_copy_from: str | None
    setup_commands: list[str]
    execution: ExecutionConfig
    checks: list[CheckSpec]


@dataclass(frozen=True)
class ToolCallRecord:
    name: str
    input: dict[str, Any]
    status: str
    output_preview: str


@dataclass(frozen=True)
class CheckResult:
    name: str
    type: str
    passed: bool
    detail: str


@dataclass(frozen=True)
class TaskExecutionResult:
    workspace_path: Path
    final_answer: str
    tool_calls: list[ToolCallRecord]
    request_count: int
    input_tokens: int
    output_tokens: int
    duration_ms: int
    error: str | None
    strategy: str = "direct_execute"
    failure_category: str | None = None
    phase_summary: list[str] | None = None


@dataclass(frozen=True)
class EvalContext:
    task: EvalTask
    run_root: Path
    workspace_path: Path
    final_answer: str
    tool_calls: list[ToolCallRecord]
    modified_files: list[str]
    request_count: int
    input_tokens: int
    output_tokens: int
    error: str | None


@dataclass(frozen=True)
class TaskResult:
    task_id: str
    title: str
    suite: str
    task_type: str
    success: bool
    score: int
    max_score: int
    duration_ms: int
    request_count: int
    input_tokens: int
    output_tokens: int
    final_answer: str
    error: str | None
    workspace_path: str
    tool_calls: list[ToolCallRecord]
    checks: list[CheckResult]
    modified_files: list[str]
    strategy: str = "direct_execute"
    failure_category: str | None = None
    phase_summary: list[str] | None = None


@dataclass(frozen=True)
class EvalSummary:
    total: int
    passed: int
    failed: int
    avg_score: float
    avg_requests: float
    avg_duration_ms: float


@dataclass(frozen=True)
class EvalRunResult:
    run_id: str
    started_at: str
    provider: str
    model_id: str
    selected_suites: list[str]
    selected_tasks: list[str]
    summary: EvalSummary
    results: list[TaskResult]
