from __future__ import annotations

import json
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

from mybot.app.config import load_settings
from mybot.eval.models import EvalTask, ExecutionConfig
from mybot.eval.strategies import get_strategy
from mybot.eval.swebench.loader import SwebenchInstance
from mybot.eval.swebench.validation import run_related_tests_feedback, validation_feedback
from mybot.llm.client import create_llm_client


def build_prompt(instance: SwebenchInstance) -> str:
    return f"""You are solving a SWE-bench task in this repository. Produce a minimal source patch that fixes the issue without unrelated behavior changes.

Instance:
- instance_id: {instance.instance_id}
- repo: {instance.repo}
- base_commit: {instance.base_commit}

Issue:
{instance.problem_statement}

Required workflow:
1. Understand the issue and state the expected behavior in your own words before editing.
2. Inspect the repository and identify the source files, functions, and classes most likely involved.
3. Create or run a minimal reproduction when feasible. Confirm the bug exists before relying on the reproduction as validation.
4. Make the smallest production-code change that fixes the reproduced behavior.
5. Identify existing project tests related to every changed source file, function, or class.
6. Run the reproduction after editing.
7. Run existing related project tests after editing. Do not stop after running only a reproduction script or only tests you added.
8. If a target behavior passes but related tests fail, revise the patch instead of accepting a regression.
9. Keep iterating until the reproduction and directly related existing tests pass, or until you can clearly identify a real environment blocker.

Test selection requirements:
- For every changed source file, look for direct existing tests using filename and symbol matching.
- If you change `package/foo.py`, look for tests like `test_foo.py` and tests mentioning changed functions/classes.
- If you change a core module, run that core module's existing tests even if the issue appears through a higher-level API.
- If you add or edit tests, still run existing tests that predate your patch; newly added tests alone are not enough.
- Prefer focused commands first, such as `python -m pytest path/to/test_file.py -x -q`, then broaden if needed.
- In your final response, list the exact existing project test files or test functions you ran, not just a general statement.

Patch constraints:
- Prefer small, targeted patches over broad behavior changes.
- Do not modify tests unless the issue explicitly requires it or you are adding focused regression coverage.
- Temporary reproduction scripts are okay during work but should not be part of the final patch unless appropriate.
- Be especially conservative around warnings, callbacks/events, dtype or array coercion, serialization, parsing, validation, and public API behavior.
- Do not change public behavior unrelated to the issue.

Final response format:
- Expected behavior:
- Files changed:
- Fix summary:
- Reproduction command(s) run:
- Existing project tests run:
- Result:
- Known blockers, if any:

The final patch will be evaluated automatically.
"""


def run_mybot_task(
    *,
    repo_dir: Path,
    prompt: str,
    output_json: Path,
    config: Path | None,
    max_requests: int | None,
    approval_policy: str,
    enable_subagent: bool,
    enable_compaction: bool,
    timeout: int | None = None,
    max_attempts: int = 1,
    auto_run_related_tests: bool = True,
) -> dict[str, Any]:
    max_attempts = max(1, max_attempts)
    attempts: list[dict[str, Any]] = []
    next_prompt = prompt

    for attempt in range(1, max_attempts + 1):
        attempt_json = output_json if max_attempts == 1 else output_json.with_name(
            f"{output_json.stem}.attempt{attempt}{output_json.suffix}"
        )
        result = _run_mybot_once(
            repo_dir=repo_dir,
            prompt=next_prompt,
            output_json=attempt_json,
            config=config,
            max_requests=max_requests,
            approval_policy=approval_policy,
            enable_subagent=enable_subagent,
            enable_compaction=enable_compaction,
            timeout=timeout,
        )
        feedback = _validation_feedback(result, repo_dir=repo_dir)
        if auto_run_related_tests and result.get("status") == "success":
            related_feedback = run_related_tests_feedback(repo_dir)
            if related_feedback:
                feedback = "\n".join(part for part in [feedback, related_feedback] if part).strip()
        attempts.append(
            {
                "attempt": attempt,
                "status": result.get("status"),
                "timed_out": result.get("timed_out"),
                "request_count": result.get("request_count"),
                "validation_feedback": feedback,
                "output_json": str(attempt_json),
                "history_path": result.get("history_path"),
            }
        )

        is_last_attempt = attempt == max_attempts
        if is_last_attempt or (result.get("status") == "success" and not feedback):
            result["attempts"] = attempts
            result["attempt_count"] = attempt
            if attempt_json != output_json:
                output_json.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            return result

        next_prompt = _retry_prompt(prompt, attempt=attempt + 1, feedback=feedback or _run_error_feedback(result))

    raise AssertionError("unreachable")


def _run_mybot_once(
    *,
    repo_dir: Path,
    prompt: str,
    output_json: Path,
    config: Path | None,
    max_requests: int | None,
    approval_policy: str,
    enable_subagent: bool,
    enable_compaction: bool,
    timeout: int | None,
) -> dict[str, Any]:
    output_json.parent.mkdir(parents=True, exist_ok=True)
    settings = load_settings(config)
    settings = replace(
        settings,
        workdir=repo_dir,
        stream_output=False,
        mcp_servers={},
    )
    client = create_llm_client(settings)

    task = EvalTask(
        id=output_json.parent.name,
        title=output_json.parent.name,
        suite="swebench",
        task_type="git_repo_task",
        prompt=prompt,
        task_dir=repo_dir / ".mybot_task",
        workspace_target_dir=".",
        seed_copy_from=None,
        setup_commands=[],
        execution=ExecutionConfig(
            strategy="real_repo_fixup",
            max_requests=max_requests or 80,
            phase_limits={"diagnose": 18, "edit": 30, "verify": 32},
            allow_replan=False,
            replan_limit=0,
            guard_profile=approval_policy,
        ),
        checks=[],
    )

    started_at = time.perf_counter()
    timed_out = False
    try:
        strategy = get_strategy(task.execution.strategy)
        exec_result = strategy.execute(
            task,
            settings=settings,
            client=client,
            workspace_path=repo_dir,
        )
        status = "success" if exec_result.error is None else "error"
    except Exception as exc:
        exec_result = None
        status = "error"
        error_str = f"{type(exc).__name__}: {exc}"

    elapsed_ms = int((time.perf_counter() - started_at) * 1000)
    if timeout is not None and elapsed_ms >= timeout * 1000:
        timed_out = True
        status = "error"
        error_str = f"task timed out after {timeout}s"

    if exec_result is not None:
        result = {
            "status": status,
            "error": exec_result.error,
            "final_answer": exec_result.final_answer,
            "request_count": exec_result.request_count,
            "duration_ms": exec_result.duration_ms,
            "input_tokens": exec_result.input_tokens,
            "output_tokens": exec_result.output_tokens,
            "strategy": exec_result.strategy,
            "failure_category": exec_result.failure_category,
            "phase_summary": exec_result.phase_summary,
            "timed_out": timed_out,
            "history_path": None,
        }
    else:
        result = {
            "status": status,
            "error": error_str,
            "final_answer": "",
            "request_count": 0,
            "duration_ms": elapsed_ms,
            "input_tokens": 0,
            "output_tokens": 0,
            "strategy": "real_repo_fixup",
            "failure_category": None,
            "phase_summary": None,
            "timed_out": timed_out,
            "history_path": None,
        }

    output_json.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def _validation_feedback(result: dict[str, Any], *, repo_dir: Path | None = None, max_chars: int = 6000) -> str:
    return validation_feedback(result, repo_dir=repo_dir, max_chars=max_chars)


def _run_error_feedback(result: dict[str, Any]) -> str:
    parts = []
    if result.get("timed_out"):
        parts.append("The previous mybot attempt timed out.")
    if result.get("error"):
        parts.append(f"Run-task error: {result['error']}")
    if result.get("adapter_stderr"):
        parts.append(str(result["adapter_stderr"])[-2000:])
    return "\n".join(parts).strip() or "The previous attempt did not complete successfully."


def _retry_prompt(base_prompt: str, *, attempt: int, feedback: str) -> str:
    return f"""{base_prompt.rstrip()}

Previous Attempt Feedback (attempt {attempt - 1} failed local validation):
{feedback.strip()}

CRITICAL REQUIREMENTS for this attempt:
- A passing reproduction script alone is NOT sufficient validation. You MUST also run the project's existing test suite to confirm no regressions.
- After applying your patch, find and run the relevant project tests (e.g. `python -m pytest <test_file> -x -q`). If pytest has environment issues, fix them or use a direct test runner approach.
- If project tests fail, your patch is incomplete. Revise the patch to satisfy both the reproduction AND the existing tests.
- Do not skip project tests claiming "environment issue" — find a way to run them.
- Do NOT consider the task complete until you have run at least one `python -m pytest` command on the project's actual test files and confirmed the relevant tests pass.
- Do not run only newly added tests. Also run existing tests that directly correspond to every source file you changed.
- Use filename and symbol matching to find direct tests. For example, if you changed `package/foo.py`, look for `test_foo.py` and tests mentioning changed functions/classes.
- If you changed a core module, running only higher-level API tests is not enough; also run the core module's existing tests.
- If your final response mentions a related existing test file, you must have actually run it. Do not list unrun tests as validation.
- In your final response, explicitly list the existing project test files or test functions you ran.
- Keep the fix minimal. Do not discard useful previous work unless it caused the failure.
"""
