from __future__ import annotations

from mybot.eval.task_types.workspace_task import run_workspace_task

from .base import EvalExecutionStrategy


class DirectExecuteStrategy(EvalExecutionStrategy):
    def execute(self, task, *, settings, client, workspace_path, mcp_manager=None):
        return run_workspace_task(task, settings=settings, client=client, workspace_path=workspace_path, mcp_manager=mcp_manager)
