"""Backward-compatibility re-exports.

The actual implementations now live in:
- ``mybot.tools.schemas`` — tool schema declarations
- ``mybot.tools.registry`` — handler factory and registry builder
"""

from mybot.tools.registry import ToolHandlers, build_tool_registry  # noqa: F401
from mybot.tools.schemas import RUN_SUBAGENT_TOOL, TOOLS  # noqa: F401
