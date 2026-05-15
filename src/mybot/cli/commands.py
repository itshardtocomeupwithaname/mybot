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
from rich.prompt import Prompt
from rich.rule import Rule
from rich.table import Table
from rich.text import Text

from mybot.cli._console import console

from mybot.runtime.agent import agent_loop, _history_path_for_session, _prepare_request_context
from mybot.app.agents_init import format_analysis_notice, upsert_agents_file_with_analysis
from mybot.app.config import (
    credentials_configured,
    ensure_config_file,
    load_and_sync_config_keys,
    load_settings,
    save_config_dict,
    state_dir,
    system_prompt,
    user_skills_dir,
)
from mybot.app.doctor import format_doctor_report, run_doctor
from mybot.llm.client import create_llm_client
from mybot.llm.model_ref import model_ref_from_settings
from mybot.app.logging_setup import setup_logging
from mybot.remote.mcp_manager import MCPManager
from mybot.remote.service import run_service
from mybot.app.skills_loader import sync_bundled_into_user_skills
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


def _handle_slash_init(query: str, settings, *, client=None, tool_handlers=None, tools=None) -> bool:
    if query.strip().lower() != "/init":
        return False
    with console.status("[dim]mybot is thinking...[/dim]", spinner="dots"):
        result = upsert_agents_file_with_analysis(
            settings.workdir,
            settings=settings,
            client=client,
            tool_handlers=tool_handlers,
            tools=tools,
        )
    if result.action == "created":
        console.print(f"[green]已创建 AGENTS.md[/]\n[dim]{result.path}[/]\n")
    elif result.action == "refreshed":
        console.print(f"[green]已刷新 AGENTS.md[/]\n[dim]{result.path}[/]\n")
    elif result.reason == "missing_markers":
        console.print("[yellow]现有 AGENTS.md 缺少 AUTO 区块标记，无法安全刷新。[/]\n")
    else:
        console.print(f"[yellow]无法初始化 AGENTS.md[/]\n[dim]{result.path}[/]\n")
    notice = format_analysis_notice(result.analysis_status, result.analysis_reason)
    if notice and result.action in {"created", "refreshed"}:
        style = "dim" if result.analysis_status == "completed" else "yellow"
        console.print(f"[{style}]{notice}[/]\n")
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


def _model_profiles_table(data: dict) -> Table:
    active = str(data.get("active_model") or "").strip()
    models = data.get("models") if isinstance(data.get("models"), dict) else {}
    table = Table(title="模型档案", show_header=True, header_style="bold dim")
    table.add_column("#", justify="right", style="dim")
    table.add_column("Active", style="green", width=6)
    table.add_column("Name", style="cyan")
    table.add_column("API Type")
    table.add_column("Model")
    table.add_column("Base URL", style="dim")
    for i, (name, profile) in enumerate(models.items(), start=1):
        row = profile if isinstance(profile, dict) else {}
        table.add_row(
            str(i),
            "*" if name == active else "",
            str(name),
            str(row.get("api_type") or ""),
            str(row.get("model_id") or ""),
            str(row.get("base_url") or ""),
        )
    return table


def _activate_model_profile(
    cfg_path: Path,
    name: str,
    *,
    mcp_manager: MCPManager | None,
) -> tuple[object, object, dict, list, TokenTracker] | None:
    data = load_and_sync_config_keys(cfg_path)
    models = data.get("models") if isinstance(data.get("models"), dict) else {}
    if name not in models:
        console.print(f"[red]模型档案不存在:[/] {name}")
        return None
    if str(data.get("active_model") or "").strip() == name:
        console.print("[dim]已在该模型档案。[/]")
        return None
    data["active_model"] = name
    save_config_dict(cfg_path, data)
    return _reload_model_runtime(cfg_path, mcp_manager=mcp_manager)


def _reload_model_runtime(
    cfg_path: Path,
    *,
    mcp_manager: MCPManager | None,
) -> tuple[object, object, dict, list, TokenTracker] | None:
    try:
        new_settings = load_settings(cfg_path)
    except RuntimeError as exc:
        console.print(f"[bold red]Config error:[/] {exc}")
        return None

    new_client = create_llm_client(new_settings)
    new_handlers, new_tools = build_tool_registry(new_settings, new_client, mcp_manager=mcp_manager)
    new_tracker = TokenTracker(model_id=new_settings.model_id)
    console.print(
        f"[green]当前模型:[/] [bold]{new_settings.active_model}[/] "
        f"[dim]({new_settings.api_type} / {new_settings.model_id})[/]"
    )
    return new_settings, new_client, new_handlers, new_tools, new_tracker


def _handle_slash_model(
    query: str,
    *,
    cfg_path: Path,
    mcp_manager: MCPManager | None,
) -> tuple[object, object, dict, list, TokenTracker] | None | bool:
    raw = query.strip()
    if raw.lower() != "/model" and not raw.lower().startswith("/model "):
        return False

    parts = raw.split(maxsplit=1)
    action = parts[1].strip().lower() if len(parts) >= 2 else ""
    data = load_and_sync_config_keys(cfg_path)
    models = data.get("models") if isinstance(data.get("models"), dict) else {}

    if action in ("", "list"):
        if not models:
            console.print("[yellow]尚未配置任何模型档案。[/]")
        else:
            console.print(_model_profiles_table(data))
        choice = Prompt.ask(
            "[dim]序号=切换 · add=添加/覆盖 · 回车=取消[/]",
            default="",
            show_default=False,
        ).strip()
        if not choice:
            return None
        action = choice.lower()

    if action.isdigit():
        if not models:
            console.print("[yellow]尚未配置任何模型档案。[/]")
            return None
        n = int(action)
        names = list(models.keys())
        if n < 1 or n > len(names):
            console.print(f"[yellow]序号超出范围：1–{len(names)}[/]")
            return None
        return _activate_model_profile(cfg_path, names[n - 1], mcp_manager=mcp_manager)

    if action == "add":
        run_interactive_config(cfg_path, reconfigure=True)
        return _reload_model_runtime(cfg_path, mcp_manager=mcp_manager)
    else:
        console.print("[yellow]无效输入。[/] [dim]用法：/model 后输入序号切换，或输入 add 添加。[/]")
        return None


def _run_repl(cfg_path: Path) -> None:
    ensure_config_file(cfg_path)
    if not credentials_configured(cfg_path):
        if not sys.stdin.isatty():
            console.print()
            console.print(
                Panel(
                    Text.from_markup(
                        "[yellow]尚未配置模型档案。[/]\n\n"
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
    sync_bundled_into_user_skills(user_skills_dir())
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
    cmd_table.add_row("Tools", "/compact  /mcp  /init  /model")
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

            if _handle_slash_init(query, settings, client=client, tool_handlers=handlers, tools=tools):
                continue

            model_result = _handle_slash_model(query, cfg_path=cfg_path, mcp_manager=mcp_manager)
            if model_result is False:
                pass
            elif model_result is None:
                continue
            else:
                settings, client, handlers, tools, tracker = model_result
                mcp_tools = mcp_manager.get_tools() if mcp_manager else []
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

            history.append({"role": "user", "content": query, "model": model_ref_from_settings(settings).to_dict()})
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
    """交互式写入 api_type、model_id、api_key，以及可选的 base_url。"""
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
                    "[yellow]尚未配置模型档案。[/]\n\n"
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
