"""CLI package: Typer + Rich REPL, split into focused modules."""

from __future__ import annotations

# Re-export all symbols that tests and other modules import from `mybot.cli`.
# This preserves backward compatibility after the monolithic cli.py was split.

from mybot.cli.plan_handlers import (  # noqa: F401
    _MODE_METADATA_KEY,
    _PLAN_METADATA_KEY,
    _PLAN_STATUS_METADATA_KEY,
    _active_step_prompt,
    _advance_plan_if_useful_progress,
    _approved_plan_prompt,
    _create_repl_prompt_session,
    _current_mode,
    _current_plan_index,
    _current_plan_status,
    _handle_slash_build,
    _handle_slash_clear_plan,
    _handle_slash_plan,
    _last_real_user_message,
    _maybe_generate_plan_in_plan_mode,
    _prompt_prefix,
    _recent_tool_names,
    _replan_current_plan,
    _render_plan_for_user,
    _toggle_agent_mode,
    console as plan_console,
)

from mybot.cli.session_handlers import (  # noqa: F401
    _apply_new_session,
    _apply_session_batch_delete,
    _apply_session_delete,
    _apply_session_pick,
    _handle_slash_new,
    _handle_slash_session,
    _interactive_session_choice,
    _parse_delete_indices,
    _print_session_table,
    _session_ts,
)

from mybot.cli.config_wizard import (  # noqa: F401
    _config_step_rule,
    _config_wizard_intro,
    _resolve_cfg_path,
    run_interactive_config,
)

from mybot.cli._console import console  # noqa: F401

from mybot.cli.commands import (  # noqa: F401
    MYBOT_ASCII_BANNER,
    _handle_slash_compact,
    _handle_slash_help,
    _handle_slash_mcp,
    _handle_slash_status,
    _run_repl,
    app,
    init_command,
    main,
    serve_command,
    doctor_command,
)
