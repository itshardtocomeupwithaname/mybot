"""CLI package: Typer + Rich REPL, split into focused modules.

Public API:
- ``app`` — Typer application instance
- ``main`` — console script entry point
- ``console`` — shared Rich Console
- ``run_interactive_config`` — config wizard entry point
"""

from mybot.cli._console import console  # noqa: F401


def __getattr__(name: str):
    if name in {"app", "main"}:
        from mybot.cli.commands import app, main

        return {"app": app, "main": main}[name]
    if name == "run_interactive_config":
        from mybot.cli.config_wizard import run_interactive_config

        return run_interactive_config
    raise AttributeError(name)
