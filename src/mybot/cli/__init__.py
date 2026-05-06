"""CLI package: Typer + Rich REPL, split into focused modules.

Public API:
- ``app`` — Typer application instance
- ``main`` — console script entry point
- ``console`` — shared Rich Console
- ``run_interactive_config`` — config wizard entry point
"""

from mybot.cli._console import console  # noqa: F401
from mybot.cli.commands import app, main  # noqa: F401
from mybot.cli.config_wizard import run_interactive_config  # noqa: F401
