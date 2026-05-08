"""Slash command handlers, REPL main loop, and Typer CLI commands."""

from __future__ import annotations

import logging
import sys
import uuid
from pathlib import Path
from typing import Optional

import typer
from rich.align import Align
from rich.console import Group
from rich.markdown import Markdown
from rich.panel import Panel
from rich.rule import Rule
from rich.table import Table
from rich.text import Text

from mybot.cli._console import console

from mybot.runtime.agent import agent_loop, _history_path_for_session, _prepare_request_context
from mybot.app.agents_init import initialize_agents_file_with_analysis, refresh_agents_file_with_analysis
from mybot.app.config import (
    credentials_configured,
    ensure_config_file,
    load_settings,
    state_dir,
    system_prompt,
)
from mybot.app.doctor import format_doctor_report, run_doctor
from mybot.llm.client import create_llm_client
from mybot.app.logging_setup import setup_logging
from mybot.remote.mcp_manager import MCPManager
from mybot.remote.service import run_service
from mybot.app.skills_loader import sync_bundled_into_workspace
from mybot.cli.slash_commands import format_slash_help, format_status
from mybot.app.steering_sync import sync_steering_templates
from mybot.sessions import (
    DEFAULT_SESSION_TITLE,
    Session,
    SessionManager,
    clip_session_title,
)
from mybot.runtime.token_tracker import TokenTracker
from mybot.tools.definitions import build_tool_registry

from mybot.cli.config_wizard import _resolve_cfg_path, run_interactive_config
from mybot.cli.plan_handlers import (
    _MODE_METADATA_KEY,
    _PLAN_METADATA_KEY,
    _PLAN_STATUS_METADATA_KEY,
    _active_step_prompt,
    _advance_plan_if_useful_progress,
    _approved_plan_prompt,
    _create_repl_prompt_session,
    _current_plan_index,
    _handle_slash_build,
    _handle_slash_clear_plan,
    _handle_slash_plan,
    _maybe_generate_plan_in_plan_mode,
    _replan_current_plan,
)
from mybot.cli.session_handlers import (
    _handle_slash_new,
    _handle_slash_session,
)

log = logging.getLogger(__name__)

MYBOT_ASCII_BANNER = """\
 ███╗   ███╗██╗   ██╗██████╗  ██████╗ ████████╗
 ████╗ ████║╚██╗ ██╔╝██╔══██╗██╔═══██╗╚══██╔══╝
 ██╔████╔██║ ╚████╔╝ ██████╔╝██║   ██║   ██║
 ██║╚██╔╝██║  ╚██╔╝  ██╔══██╗██║   ██║   ██║
 ██║ ╚═╝ ██║   ██║   ██████╔╝╚██████╔╝   ██║
 ╚═╝     ╚═╝   ╚═╝   ╚═════╝  ╚═════╝    ╚═╝"""

app = typer.Typer(
    name="mybot",
    help="Local coding agent (Anthropic, tools, context compaction).",
    rich_markup_mode="rich",
    add_completion=False,
    context_settings={"help_option_names": ["-h", "--help"]},
)


def _handle_slash_help(query: str) -> bool:
    if query.strip().lower() != "/help":
        return False
    console.print(format_slash_help(mode="cli"))
    return True


def _handle_slash_status(query: str, settings, session: Session) -> bool:
    if query.strip().lower() != "/status":
        return False
    console.print(format_status(mode="cli", settings=settings, session=session))
    return True


def _handle_slash_init_agents(query: str, settings, *, client=None, tool_handlers=None, tools=None) -> bool:
    if query.strip().lower() != "/init-agents":
        return False
    console.print("[dim]正在分析项目结构...[/]")
    result = initialize_agents_file_with_analysis(
        settings.workdir,
        settings=settings,
        client=client,
        tool_handlers=tool_handlers,
        tools=tools,
    )
    if result.created:
        console.print(f"[green]已创建 AGENTS.md[/]\n[dim]{result.path}[/]\n")
    else:
        console.print(f"[yellow]AGENTS.md 已存在[/]\n[dim]{result.path}[/]\n")
    return True


def _handle_slash_refresh_agents(query: str, settings, *, client=None, tool_handlers=None, tools=None) -> bool:
    if query.strip().lower() != "/refresh-agents":
        return False
    console.print("[dim]正在刷新项目分析...[/]")
    result = refresh_agents_file_with_analysis(
        settings.workdir,
        settings=settings,
        client=client,
        tool_handlers=tool_handlers,
        tools=tools,
    )
    if result.updated:
        console.print(f"[green]已刷新 AGENTS.md[/]\n[dim]{result.path}[/]\n")
    elif result.reason == "missing":
        console.print("[yellow]当前工作区还没有 AGENTS.md，请先执行 /init-agents[/]\n")
    elif result.reason == "missing_markers":
        console.print("[yellow]现有 AGENTS.md 缺少 AUTO 区块标记，无法安全刷新。[/]\n")
    else:
        console.print(f"[yellow]无法刷新 AGENTS.md[/]\n[dim]{result.path}[/]\n")
    return True


def _handle_slash_mcp(query: str, mcp_manager: MCPManager | None) -> bool:
    raw = query.strip()
    if not raw.lower().startswith("/mcp"):
        return False

    if mcp_manager is None:
        console.print("[dim]未配置 MCP 服务器。[/]")
        return True

    infos = mcp_manager.get_server_info()
    if not infos:
        console.print("[dim]未配置 MCP 服务器。[/]")
        return True

    table = Table(title="MCP 服务器", show_header=True, header_style="bold dim")
    table.add_column("Server", style="cyan")
    table.add_column("Transport", style="dim")
    table.add_column("Status", style="bold")
    table.add_column("Tools", style="dim")

    for info in infos:
        status = info["status"]
        if status == "online":
            status_str = "[green]● online[/]"
        elif status == "failed":
            status_str = "[red]○ failed[/]"
        else:
            status_str = f"[dim]{status}[/]"
        tool_names = ", ".join(info["tools"]) if info["tools"] else "(none)"
        table.add_row(info["name"], info["transport"], status_str, tool_names)

    console.print(table)
    return True


def _handle_slash_compact(
    query: str,
    session: Session,
    settings,
    client,
    mcp_tools: list,
    tools: list,
) -> bool:
    """处理 /compact 指令。手动触发 auto-compaction。返回 True 表示已处理。"""
    if not query.strip().lower().startswith("/compact"):
        return False

    history_path = _history_path_for_session(settings, session)
    system = system_prompt(settings, mcp_tools=mcp_tools)
    prev_consolidated = session.last_consolidated
    try:
        _prepare_request_context(
            session,
            settings=settings,
            client=client,
            system=system,
            tools=tools,
            history_path=history_path,
        )
    except Exception as exc:
        console.print(f"[red]Compact failed:[/] {exc}\n")
        return True

    active = len(session.messages) - session.last_consolidated
    if session.last_consolidated > prev_consolidated:
        compacted = session.last_consolidated - prev_consolidated
        console.print(
            f"[green]Compacted.[/] {compacted} messages summarized → "
            f"{active} active messages remain. "
            f"[dim]History: {history_path.name}[/]\n"
        )
    else:
        console.print(
            f"[dim]No compaction needed. {active} active messages, within threshold.[/]\n"
        )
    return True


def _run_repl(cfg_path: Path) -> None:
    ensure_config_file(cfg_path)
    if not credentials_configured(cfg_path):
        if not sys.stdin.isatty():
            console.print()
            console.print(
                Panel(
                    Text.from_markup(
                        "[yellow]尚未配置 model_id / api_key。[/]\n\n"
                        f"[dim]配置文件[/]\n[cyan]{cfg_path.resolve()}[/]\n\n"
                        "请在交互式终端运行 [bold]mybot init[/]，或直接编辑上述文件后重试。\n"
                        "[dim]（非交互环境无法启动 REPL。）[/]"
                    ),
                    title="[yellow]需要配置[/]",
                    border_style="yellow",
                    padding=(1, 2),
                )
            )
            raise typer.Exit(code=2)
        run_interactive_config(cfg_path, reconfigure=False)
    try:
        settings = load_settings(cfg_path)
    except RuntimeError as e:
        console.print(f"[bold red]Config error:[/] {e}")
        raise typer.Exit(code=1) from e

    settings.workdir.mkdir(parents=True, exist_ok=True)
    settings.state_dir.mkdir(parents=True, exist_ok=True)
    sync_steering_templates(settings.workdir, state_dir())
    sync_bundled_into_workspace(settings.workdir)
    setup_logging(settings.log_level, log_file=settings.log_file)
    log.info("workdir=%s", settings.workdir)
    log.info("state_dir=%s", settings.state_dir)

    mcp_manager: MCPManager | None = None
    if settings.mcp_servers:
        try:
            mcp_manager = MCPManager(settings.mcp_servers, settings.workdir)
            connected = mcp_manager.start()
            if connected:
                console.print(f"[green]MCP 服务器已连接:[/] {', '.join(connected)}")
            failed = [
                info["name"] for info in mcp_manager.get_server_info()
                if info["status"] != "online"
            ]
            if failed:
                console.print(
                    f"[yellow]MCP 服务器连接失败:[/] {', '.join(failed)}"
                )
        except Exception as exc:
            log.warning("MCP 初始化失败，跳过: %s", exc, exc_info=True)
            console.print(f"[yellow]MCP 初始化失败，已跳过: {exc}[/]")
            mcp_manager = None

    client = create_llm_client(settings)
    handlers, tools = build_tool_registry(settings, client, mcp_manager=mcp_manager)

    manager = SessionManager(settings.state_dir)
    chat_id = uuid.uuid4().hex
    session = manager.get_or_create(chat_id)
    history: list = session.messages
    log.info("session chat_id=%s", session.key)

    mcp_tools = mcp_manager.get_tools() if mcp_manager else []

    status_lines = [
        "[dim]Workspace[/]",
        f"[cyan]{settings.workdir}[/]",
    ]
    cmd_table = Table(show_header=False, box=None, padding=(0, 2), expand=True)
    cmd_table.add_column("Category", style="dim", width=10)
    cmd_table.add_column("Commands", style="bold")
    cmd_table.add_row("Session", "/session  /new")
    cmd_table.add_row("Modes", "Tab  /plan  /build  /clear-plan")
    cmd_table.add_row("Tools", "/compact  /mcp  /init-agents  /refresh-agents")
    cmd_table.add_row("Exit", "q  exit  bye  Ctrl+C")

    banner_text = Text(MYBOT_ASCII_BANNER, style="bold bright_cyan")
    welcome_body = Group(
        Align.center(banner_text),
        Text(""),
        Text.from_markup("\n".join(status_lines)),
        Text(""),
        cmd_table,
    )
    console.print()
    console.print(
        Panel(
            welcome_body,
            subtitle="[dim]Interactive session · local coding agent[/]",
            border_style="cyan",
            padding=(1, 2),
            width=min(92, console.width),
        )
    )
    console.print(Rule(style="dim"))
    console.print(
        f"[dim]当前[/] [bold]{session.title}[/] [dim]· chat_id[/] [cyan]{session.key}[/] [dim]·[/] [bold]/session[/] [dim]管理会话[/]\n"
    )

    tracker = TokenTracker(model_id=settings.model_id)
    session.metadata.setdefault(_MODE_METADATA_KEY, "build")
    prompt_session = _create_repl_prompt_session(session)

    try:
        while True:
            try:
                query = prompt_session.prompt()
            except (EOFError, KeyboardInterrupt):
                break

            if query.strip().lower() in ("q", "exit", "bye"):
                break
            if not query.strip():
                console.print("[dim]Please enter a message.[/]\n")
                continue

            if _handle_slash_help(query):
                continue

            if _handle_slash_status(query, settings, session):
                continue

            if _handle_slash_init_agents(query, settings, client=client, tool_handlers=handlers, tools=tools):
                continue

            if _handle_slash_refresh_agents(query, settings, client=client, tool_handlers=handlers, tools=tools):
                continue

            if _handle_slash_plan(query, session=session, settings=settings, client=client):
                manager.save(session)
                continue

            if _handle_slash_build(query, session=session):
                manager.save(session)
                continue

            if _handle_slash_clear_plan(query, session=session):
                manager.save(session)
                continue

            new_result = _handle_slash_new(query, manager, session)
            if new_result is not None:
                session, history = new_result
                continue

            if _handle_slash_mcp(query, mcp_manager):
                continue

            if _handle_slash_compact(query, session, settings, client, mcp_tools, tools):
                manager.save(session)
                continue

            switched = _handle_slash_session(query, manager, session)
            if switched is not None:
                session, history = switched
                continue

            if _maybe_generate_plan_in_plan_mode(query=query, session=session, settings=settings, client=client):
                manager.save(session)
                continue

            system = system_prompt(settings, mcp_tools=mcp_tools)
            approved_plan = _approved_plan_prompt(session)
            if approved_plan:
                system = system + "\n\n" + approved_plan
            active_step_block = _active_step_prompt(session)
            if active_step_block:
                system = system + "\n\n" + active_step_block

            history.append({"role": "user", "content": query})
            if len(history) == 1 and session.title == DEFAULT_SESSION_TITLE:
                session.title = clip_session_title(query)

            try:
                _before_step_index = _current_plan_index(session)
                agent_loop(
                    session,
                    settings=settings,
                    client=client,
                    system=system,
                    tool_handlers=handlers,
                    tools=tools,
                    console=console,
                    tracker=tracker,
                )
                if tracker.request_count > 0:
                    console.print("\n" + tracker.format_line())
                _advance_plan_if_useful_progress(session, history, workspace=settings.workdir)
                _after_step_index = _current_plan_index(session)
                session.metadata["current_plan_same_step_count"] = (
                    1 if _before_step_index != _after_step_index
                    else int(session.metadata.get("current_plan_same_step_count", 0)) + 1
                )
                if session.metadata.get("current_plan_same_step_count", 0) >= 3:
                    _replan_current_plan(session=session, settings=settings, client=client, history=history)
                if session.metadata.get(_PLAN_STATUS_METADATA_KEY) == "approved":
                    session.metadata[_PLAN_STATUS_METADATA_KEY] = "consumed"

            except KeyboardInterrupt:
                console.print("[dim]⏹ Interrupted.[/]\n")
            except Exception as exc:
                t_name = type(exc).__name__
                console.print(
                    f"\n[red]Agent error ({t_name}):[/] {exc}\n"
                    "[dim]You can retry or start a new conversation.[/]\n"
                )
                log.warning("agent_loop failed: %s", exc, exc_info=True)
                if history and history[-1].get("role") == "user":
                    history.pop()
                continue

            manager.save(session)

            response_content = history[-1]["content"]
            if not settings.stream_output and isinstance(response_content, list):
                for block in response_content:
                    if hasattr(block, "text"):
                        console.print()
                        console.print(
                            Panel(
                                Markdown(block.text),
                                title="[bold bright_magenta]Assistant[/] [dim]›[/]",
                                border_style="blue",
                                padding=(0, 1),
                            )
                        )
            console.print("\n")
    finally:
        manager.save(session)
        if mcp_manager is not None:
            mcp_manager.stop()


@app.command("init")
def init_command(
    config: Optional[Path] = typer.Option(
        None,
        "--config",
        "-c",
        help="Path to config.json (default: ~/.mybot/config.json).",
        exists=False,
        file_okay=True,
        dir_okay=False,
        resolve_path=True,
    ),
) -> None:
    """交互式写入 provider、model_id、api_key，以及可选的 base_url。"""
    cfg_path = _resolve_cfg_path(config)
    ensure_config_file(cfg_path)
    run_interactive_config(cfg_path, reconfigure=True)
    console.print()
    console.print(
        Panel.fit(
            Text.from_markup(
                f"[green]配置已写入磁盘。[/]\n\n"
                f"[dim]路径[/]\n[cyan]{cfg_path.resolve()}[/]\n\n"
                "[dim]可直接运行[/] [bold]mybot[/] [dim]进入会话。[/]"
            ),
            title="[bold green]完成[/]",
            subtitle="[dim]Setup complete[/]",
            border_style="green",
            padding=(1, 2),
        )
    )
    console.print()


@app.command("serve")
def serve_command(
    config: Optional[Path] = typer.Option(
        None,
        "--config",
        "-c",
        help="Path to config.json (default: ~/.mybot/config.json).",
        exists=False,
        file_okay=True,
        dir_okay=False,
        resolve_path=True,
    ),
) -> None:
    """启动远程消息服务，平台由 config.json 中的 server.transport 决定。"""
    cfg_path = _resolve_cfg_path(config)
    ensure_config_file(cfg_path)
    if not credentials_configured(cfg_path):
        console.print(
            Panel(
                Text.from_markup(
                    "[yellow]尚未配置 model_id / api_key。[/]\n\n"
                    f"[dim]配置文件[/]\n[cyan]{cfg_path.resolve()}[/]\n\n"
                    "请先运行 [bold]mybot init[/] 完成模型配置后再启动服务。"
                ),
                title="[yellow]需要配置[/]",
                border_style="yellow",
                padding=(1, 2),
            )
        )
        raise typer.Exit(code=2)
    try:
        run_service(cfg_path)
    except RuntimeError as exc:
        console.print(f"[bold red]Service error:[/] {exc}")
        raise typer.Exit(code=1) from exc


@app.command("doctor")
def doctor_command(
    config: Optional[Path] = typer.Option(
        None,
        "--config",
        "-c",
        help="Path to config.json (default: ~/.mybot/config.json).",
        exists=False,
        file_okay=True,
        dir_okay=False,
        resolve_path=True,
    ),
) -> None:
    """检查配置、依赖、工作区和 API endpoint 连通性。"""
    cfg_path = _resolve_cfg_path(config)
    ensure_config_file(cfg_path)
    report = run_doctor(cfg_path)
    console.print(format_doctor_report(report))
    if not report.ok:
        raise typer.Exit(code=1)


@app.callback(invoke_without_command=True)
def _cli(
    ctx: typer.Context,
    config: Optional[Path] = typer.Option(
        None,
        "--config",
        "-c",
        help="Path to config.json (default: ~/.mybot/config.json).",
        exists=False,
        file_okay=True,
        dir_okay=False,
        resolve_path=True,
    ),
) -> None:
    """mybot CLI：默认进入 REPL；可用 --config / -c 指定配置文件。"""
    if ctx.invoked_subcommand is not None:
        return

    cfg_path = _resolve_cfg_path(config)
    _run_repl(cfg_path)
    console.print("[dim]Goodbye.[/]\n")


def main() -> None:
    """Console script entry: ``mybot``."""
    app()
