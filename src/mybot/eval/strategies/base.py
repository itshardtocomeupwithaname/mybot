from __future__ import annotations

from abc import ABC, abstractmethod


class EvalExecutionStrategy(ABC):
    @abstractmethod
    def execute(self, task, *, settings, client, workspace_path, mcp_manager=None):
        raise NotImplementedError
