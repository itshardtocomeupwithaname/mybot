from __future__ import annotations

from mybot.eval.task_types.repo_inspect_task import run_repo_inspect_task

from .base import EvalExecutionStrategy


class InspectOnlyStrategy(EvalExecutionStrategy):
    def execute(self, task, *, settings, client, workspace_path, mcp_manager=None):
        return run_repo_inspect_task(task, settings=settings, client=client, workspace_path=workspace_path, mcp_manager=mcp_manager)
