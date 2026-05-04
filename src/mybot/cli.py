"""CLI entry: Typer + Rich REPL."""

from __future__ import annotations

import logging
import sys
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

import typer
from prompt_toolkit import PromptSession
from prompt_toolkit.formatted_text import ANSI
from prompt_toolkit.key_binding import KeyBindings
from rich.align import Align
from rich.console import Console, Group
from rich.markdown import Markdown
from rich.panel import Panel
from rich.prompt import Confirm, Prompt
from rich.rule import Rule
from rich.table import Table
from rich.text import Text

from mybot.agent import agent_loop, _history_path_for_session, _prepare_request_context
from mybot.config import (
    credentials_configured,
    ensure_config_file,
    load_and_sync_config_keys,
    load_settings,
    resolve_config_path,
    save_config_dict,
    system_prompt,
)
from mybot.doctor import format_doctor_report, run_doctor
from mybot.llm.client import create_llm_client
from mybot.logging_setup import setup_logging
from mybot.mcp_manager import MCPManager
from mybot.intent import classify_intent
from mybot.planner import AgentPlan, create_plan_text, format_plan_for_system, parse_plan_text, replan
from mybot.progress import classify_step_type


from mybot.service import run_service
from mybot.skills_loader import sync_bundled_into_workspace
from mybot.slash_commands import format_slash_help, format_status
from mybot.steering_sync import sync_steering_templates
from mybot.session import (
    DEFAULT_SESSION_TITLE,
    Session,
    SessionManager,
    clip_session_title,
)
from mybot.token_tracker import TokenTracker
from mybot.tools.definitions import build_tool_registry

log = logging.getLogger(__name__)

# Banner: block letters (UTF-8), similar aesthetics to typical coding-agent CLIs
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
console = Console() # 控制台对象

_PLAN_METADATA_KEY = "current_plan"
_PLAN_STATUS_METADATA_KEY = "plan_status"
_MODE_METADATA_KEY = "mode"


def _current_mode(session: Session) -> str:
    mode = session.metadata.get(_MODE_METADATA_KEY) if isinstance(session.metadata, dict) else None
    return str(mode) if isinstance(mode, str) and mode.strip() else "build"


def _current_plan_status(session: Session) -> str:
    status = session.metadata.get(_PLAN_STATUS_METADATA_KEY) if isinstance(session.metadata, dict) else None
    return str(status) if isinstance(status, str) and status.strip() else "none"


def _toggle_agent_mode(session: Session) -> tuple[str, str]:
    current_mode = _current_mode(session)
    if current_mode == "build":
        session.metadata[_MODE_METADATA_KEY] = "plan"
        return "plan", _current_plan_status(session)
    if session.metadata.get(_PLAN_STATUS_METADATA_KEY) == "draft":
        session.metadata[_PLAN_STATUS_METADATA_KEY] = "approved"
    session.metadata[_MODE_METADATA_KEY] = "build"
    return "build", _current_plan_status(session)


def _prompt_prefix(session: Session) -> str:
    mode = _current_mode(session).upper()
    if mode == "PLAN":
        return "\x1b[33m[PLAN]\x1b[0m › "
    return "\x1b[34m[BUILD]\x1b[0m › "


def _create_repl_prompt_session(session: Session) -> PromptSession:
    bindings = KeyBindings()

    @bindings.add("tab")
    def _(event) -> None:
        _toggle_agent_mode(session)
        event.app.invalidate()

    return PromptSession(
        message=lambda: ANSI(_prompt_prefix(session)),
        key_bindings=bindings,
    )


def _resolve_cfg_path(config: Optional[Path]) -> Path:
    """
    解析配置文件路径。
    如果传入 config（Path 对象）不为 None，则返回其绝对路径；
    否则调用 resolve_config_path() 获取默认配置路径。
    """
    return config.resolve() if config is not None else resolve_config_path()


def _config_wizard_intro(path: Path, *, reconfigure: bool) -> None:
    # 展示配置向导的介绍界面
    path_s = str(path.resolve())  # 获取配置文件的绝对路径字符串
    # 根据是否为重新配置，设置提示内容
    hint = (
        "[dim]可更新模型 ID、API 基址；若已保存 API 密钥，可选择是否保留。[/]"
        if reconfigure
        else "[yellow]首次使用[/][dim] · 请补全必填项；可选项可直接回车。[/]"
    )
    # 构建界面主体内容（文件路径+提示）
    body = Group(
        Text.from_markup(f"[dim]配置文件[/] [cyan]{path_s}[/]"),
        Text(""),
        Text.from_markup(hint),
    )
    console.print()  # 输出一个空行
    # 打印包含介绍信息的面板，带有标题和副标题
    console.print(
        Panel.fit(
            body,
            title="[bold bright_cyan]配置向导[/]",
            subtitle="[dim]Interactive setup[/]",
            border_style="cyan",
            padding=(1, 2),
        )
    )
    console.print()  # 再输出一个空行


def _config_step_rule(step: int, total: int, title_zh: str) -> None:
    console.print(
        Rule(
            f"[bold cyan]{step}[/][dim]/{total}[/] · [bold]{title_zh}[/]",
            style="dim",
        )
    )


_CFG_STEPS = 4


def run_interactive_config(path: Path, *, reconfigure: bool) -> None:
    data = load_and_sync_config_keys(path)
    cur_provider = str(data.get("provider") or "anthropic").strip().lower()
    cur_m = str(data.get("model_id") or "").strip()
    cur_k = str(data.get("api_key") or "").strip()
    cur_base_raw = data.get("base_url")
    if cur_base_raw is None or (
        isinstance(cur_base_raw, str) and not str(cur_base_raw).strip()
    ):
        cur_u = ""
    else:
        cur_u = str(cur_base_raw).strip()

    _config_wizard_intro(path, reconfigure=reconfigure)

    _config_step_rule(1, _CFG_STEPS, "Provider")
    provider = Prompt.ask(
        "[bold]LLM Provider[/] [dim](anthropic / openai)[/]",
        default=cur_provider,
    ).strip().lower()
    if provider not in ("anthropic", "openai"):
        console.print(f"[yellow]|[/] 不支持 '{provider}'，回退到 anthropic")
        provider = "anthropic"

    _config_step_rule(2, _CFG_STEPS, "Model ID")
    while True:
        model_id = Prompt.ask(
            "[bold]Model ID[/] [dim](必填)[/]",
            default=cur_m,
        ).strip()
        if model_id:
            break
        console.print("[yellow]|[/] [yellow]model_id 不能为空。[/]")

    _config_step_rule(3, _CFG_STEPS, "API Key")
    if reconfigure and cur_k:
        if Confirm.ask(
            "[bold]更新 API Key？[/]",
            default=False,
        ):
            while True:
                api_key = Prompt.ask(
                    "[bold]API Key[/] [dim](必填)[/]",
                    password=True,
                ).strip()
                if api_key:
                    break
                console.print("[yellow]|[/] [yellow]api_key 不能为空。[/]")
        else:
            api_key = cur_k
    else:
        while True:
            api_key = Prompt.ask(
                "[bold]API Key[/] [dim](必填)[/]",
                password=True,
            ).strip()
            if api_key:
                break
            console.print("[yellow]|[/] [yellow]api_key 不能为空。[/]")

    _config_step_rule(4, _CFG_STEPS, "API 基址（可选）")
    base_hint = Panel(
        Text.from_markup(
            "[dim]· 兼容端 / 代理的 API Base URL；留空表示官方 endpoint。\n"
            "· 输入单个 [bold]-[/] 清除已保存的地址；直接回车保留上方默认值（若有）。[/]"
        ),
        border_style="dim",
        padding=(0, 1),
    )
    console.print(base_hint)
    base_line = Prompt.ask(
        "[bold]API Base URL[/] [dim](可选)[/]",
        default=cur_u,
    ).strip()
    if not base_line or base_line == "-":
        data["base_url"] = None
    else:
        data["base_url"] = base_line

    data["provider"] = provider
    data["model_id"] = model_id
    data["api_key"] = api_key
    save_config_dict(path, data)


def _session_ts(ts: float) -> str:
    """
    将时间戳转换为格式化字符串。
    参数:
        ts: 时间戳
    返回:
        格式化后的时间字符串
    """
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")


def _print_session_table(infos: list, current_key: str) -> None:
    """
    打印会话表格，标出当前活跃会话。
    参数:
        infos: 会话信息列表，每项包含 key、title、on_disk、message_count、updated_at 等字段
        current_key: 当前激活的会话 key
    """
    table = Table(title="会话", show_header=True, header_style="bold dim")
    table.add_column("#", justify="right", style="dim")  # 序号列，右对齐，浅色
    table.add_column("", width=2)  # 当前活跃会话标记列，宽度为2
    table.add_column("title", overflow="ellipsis", max_width=36)  # 会话标题，超过截断
    table.add_column("chat_id", overflow="ellipsis", max_width=36, style="dim")  # 会话ID，超过截断，浅色
    table.add_column("msg", justify="right")  # 消息数，右对齐
    table.add_column("updated", style="dim")  # 更新时间，浅色

    for i, info in enumerate(infos, start=1):
        mark = "*" if info.key == current_key else ""  # 当前会话用*标记
        key_cell = (
            f"{info.key} [dim](未落盘)[/]" if not info.on_disk else info.key  # 未保存到磁盘的附加说明
        )
        table.add_row(
            str(i),  # 序号
            mark,  # 标记（*为当前会话）
            Text.from_markup(info.title),  # 会话标题
            Text.from_markup(key_cell),  # chat_id及未落盘提示
            str(info.message_count),  # 消息条数
            _session_ts(info.updated_at),  # 最后更新时间（格式化字符串）
        )
    console.print(table)  # 打印表格到控制台


def _apply_new_session(manager: SessionManager, session: Session) -> tuple[Session, list]:
    """
    应用新建会话。
    参数:
        manager: 会话管理器
        session: 当前会话
    返回:
        新会话和其消息列表
    """
    # 保存当前会话
    manager.save(session)
    # 生成新的会话 key（使用 uuid4 十六进制形式）
    new_key = uuid.uuid4().hex
    # 创建新会话对象
    new_sess = manager.get_or_create(new_key)
    # 控制台打印新会话信息
    console.print(
        f"[green]新会话[/] [bold]{new_sess.title}[/] [dim]·[/] [cyan]{new_key}[/]"
    )
    # 记录日志
    log.info("new session chat_id=%s", new_key)
    # 返回新会话和其消息列表
    return new_sess, new_sess.messages


def _apply_session_pick(
    manager: SessionManager,
    session: Session,
    n: int, # 会话序号
) -> tuple[Session, list] | None:
    """
    应用选择会话。
    参数:
        manager: 会话管理器
        session: 当前会话
        n: 会话序号
    返回:
        选择会话和其消息列表，如果序号超出范围则返回 None
    """
    # 合并磁盘上的所有会话（list_sessions_on_disk），如果当前会话不存在于磁盘，则将其 SessionInfo 加入
    infos = manager.merge_list_with_current(session)
    if n < 1 or n > len(infos):
        console.print(f"[yellow]序号超出范围：1–{len(infos)}[/]")
        return None
    target = infos[n - 1]
    # 如果选择会话与当前会话相同，则返回 None
    if target.key == session.key:
        console.print("[dim]已在该会话。[/]")
        return None
    # 保存当前会话
    manager.save(session)
    # 加载选择会话
    new_sess = manager.load_fresh(target.key)
    console.print(
        f"[green]已切换会话[/] [bold]{new_sess.title}[/] [dim]·[/] [cyan]{new_sess.key}[/]"
    )
    log.info("switched session chat_id=%s", new_sess.key)
    return new_sess, new_sess.messages


def _parse_delete_indices(spec: str, max_n: int) -> list[int] | None:
    """解析删除序号表达式，返回 1-based 索引列表。

    支持: '3' / '1,3,5' / '2-5' / '1,3-5,7' / 'all'
    """
    spec = spec.strip().lower()
    if spec == "all":
        return list(range(1, max_n + 1))
    indices: set[int] = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            bounds = part.split("-", 1)
            try:
                lo, hi = int(bounds[0].strip()), int(bounds[1].strip())
            except ValueError:
                return None
            for i in range(lo, hi + 1):
                indices.add(i)
        else:
            try:
                indices.add(int(part))
            except ValueError:
                return None
    return sorted(i for i in indices if 1 <= i <= max_n) or None


def _apply_session_delete(
    manager: SessionManager,
    session: Session,
    n: int,
) -> None:
    infos = manager.merge_list_with_current(session)
    if n < 1 or n > len(infos):
        console.print(f"[yellow]序号超出范围：1–{len(infos)}[/]")
        return
    target = infos[n - 1]
    if target.key == session.key:
        console.print("[yellow]不能删除当前正在使用的会话。[/]")
        return
    if not Confirm.ask(
        f"[bold]删除会话[/] [cyan]{target.title}[/] [dim]·[/] [dim]{target.key}[/]？",
        default=False,
    ):
        return
    manager.delete(target.key)
    console.print(f"[green]已删除会话[/] [dim]{target.key}[/]")


def _apply_session_batch_delete(
    manager: SessionManager,
    session: Session,
    spec: str,
) -> None:
    """批量删除会话。spec 支持: '3' / '1,3,5' / '2-5' / 'all'"""
    infos = manager.merge_list_with_current(session)
    if not infos:
        console.print("[dim]暂无会话记录。[/]")
        return
    indices = _parse_delete_indices(spec, len(infos))
    if not indices:
        console.print("[yellow]无效的序号表达式。[/]")
        console.print("[dim]支持：3 / 1,3,5 / 2-5 / 1,3-5 / all[/]")
        return
    targets = []
    for i in indices:
        t = infos[i - 1]
        if t.key == session.key:
            console.print(f"[yellow]跳过当前会话 #{i}[/]")
            continue
        targets.append(t)
    if not targets:
        console.print("[dim]无符合条件的会话。[/]")
        return
    names = ", ".join(f"[cyan]{t.title}[/]" for t in targets)
    console.print(f"将删除 {len(targets)} 个会话：{names}")
    if not Confirm.ask("[bold]确认删除？[/]", default=False):
        return
    for t in targets:
        manager.delete(t.key)
    console.print(f"[green]已删除 {len(targets)} 个会话。[/]")


def _interactive_session_choice(
    manager: SessionManager,
    session: Session,
) -> tuple[Session, list] | None:
    # 合并磁盘上的所有会话信息（如果当前会话不存在于磁盘，则将其添加），按更新时间降序排列
    infos = manager.merge_list_with_current(session)
    if not infos:
        # 没有会话记录时给出提示
        console.print("[dim]暂无会话记录。[/]")
        return None
    # 打印所有会话的表格信息，并高亮当前会话
    _print_session_table(infos, session.key)
    # 提示用户输入：序号切换会话，删除在本菜单内完成，回车取消
    choice = Prompt.ask(
        "[dim]序号=切换 · del N|N-M|all=删除 · 回车=取消[/]",
        default="",
        show_default=False,
    ).strip()
    if not choice:
        return None
    if choice.lower().startswith("del"):
        rest = choice[3:].strip()
        if rest:
            _apply_session_batch_delete(manager, session, rest)
        else:
            console.print("[yellow]用法：del 3 / del 1,3,5 / del 2-5 / del all[/]")
        return None
    if choice.isdigit():
        return _apply_session_pick(manager, session, int(choice))
    console.print("[yellow]无效输入。[/]")
    return None


def _handle_slash_session(
    query: str,
    manager: SessionManager,
    session: Session,
) -> tuple[Session, list] | None:
    """
    处理 /session 指令。
    参数:
        query: 用户输入的指令
        manager: 会话管理器
        session: 当前会话
    返回:
        切换后的会话和其消息列表，如果指令无效则返回 None
    """
    raw = query.strip()  # 去除输入前后的空白字符
    if not raw.lower().startswith("/session"):
        # 如果不是 /session 指令，则返回 None
        return None
    parts = raw.split(maxsplit=1)  # 按空格分割，只分成两部分
    sub = parts[1].strip() if len(parts) > 1 else ""  # 获取指令参数部分，并去除空白

    if sub.isdigit():
        # 如果参数是数字，则切换到对应序号的会话
        picked = _apply_session_pick(manager, session, int(sub))
        # 即便序号无效，也视为已处理该命令，避免把 /session 当成普通消息发送
        return picked if picked is not None else (session, session.messages)
    if sub == "" or sub.lower() == "list":
        # 如果没有参数或参数为 list，则进入交互式选择会话
        choice = _interactive_session_choice(manager, session)
        # 交互里回车取消时，仍然算"已处理 /session"
        return choice if choice is not None else (session, session.messages)
    # 输入内容无效时，打印用法提示
    console.print("[yellow]用法：[/][dim]/session[/] · [dim]/session list[/] · [dim]/session 3[/]；新建请用 [bold]/new[/]")
    return (session, session.messages)


def _handle_slash_help(query: str) -> bool:
    if query.strip().lower() != "/help":
        return False
    console.print(format_slash_help(mode="cli"))
    return True


def _handle_slash_status(query: str, settings: "Settings", session: Session) -> bool:
    if query.strip().lower() != "/status":
        return False
    console.print(format_status(mode="cli", settings=settings, session=session))
    return True


def _handle_slash_plan(query: str, *, session: Session, settings, client) -> bool:
    if query.strip().lower() != "/plan":
        return False
    session.metadata[_MODE_METADATA_KEY] = "plan"
    console.print("[green]已切换到 plan 模式。[/] 接下来输入需求，我会先生成计划，不会直接执行。\n")
    return True


def _handle_slash_clear_plan(query: str, *, session: Session) -> bool:
    if query.strip().lower() != "/clear-plan":
        return False
    session.metadata.pop(_PLAN_METADATA_KEY, None)
    session.metadata.pop(_PLAN_STATUS_METADATA_KEY, None)
    session.metadata[_MODE_METADATA_KEY] = "build"
    console.print("[dim]已清空当前计划。[/]\n")
    return True


def _handle_slash_build(query: str, *, session: Session) -> bool:
    raw = query.strip().lower()
    if raw != "/build":
        return False
    if session.metadata.get(_PLAN_STATUS_METADATA_KEY) == "draft":
        session.metadata[_PLAN_STATUS_METADATA_KEY] = "approved"
    session.metadata[_MODE_METADATA_KEY] = "build"
    if session.metadata.get(_PLAN_STATUS_METADATA_KEY) == "approved":
        console.print("[green]已切换到 build 模式，并批准当前计划。[/]\n")
    else:
        console.print("[green]已切换到 build 模式。[/]\n")
    return True


def _approved_plan_prompt(session: Session) -> str:
    raw = session.metadata.get(_PLAN_METADATA_KEY)
    status = session.metadata.get(_PLAN_STATUS_METADATA_KEY)
    if status not in {"approved", "consumed"} or not isinstance(raw, dict):
        return ""
    try:
        plan = AgentPlan.model_validate(raw)
    except Exception:
        return ""
    return format_plan_for_system(plan).replace("## Current Plan", "## Approved Plan", 1) + "\nThe user has reviewed and approved this plan. Use it as the execution guide."


def _render_plan_for_user(plan: AgentPlan) -> Panel:
    lines = [f"[bold]目标[/] {plan.goal}", "", "[bold]步骤[/]"]
    for step in plan.steps:
        lines.append(f"{step.index}. {step.description}")
        lines.append(f"   [dim]预期结果：{step.expected_outcome}[/]")
    if plan.risk_notes:
        lines.append("")
        lines.append("[bold]风险提示[/]")
        for note in plan.risk_notes:
            lines.append(f"- {note}")
    return Panel(Text.from_markup("\n".join(lines)), title="[bold bright_cyan]Plan[/]", border_style="cyan", padding=(1, 2))


def _current_plan_index(session: Session) -> int:
    try:
        raw = int(session.metadata.get("current_plan_step_index", 1))
    except Exception:
        return 1
    return max(1, raw)


def _active_step_prompt(session: Session) -> str:
    raw = session.metadata.get(_PLAN_METADATA_KEY)
    status = session.metadata.get(_PLAN_STATUS_METADATA_KEY)
    if status not in {"approved", "consumed"} or not isinstance(raw, dict):
        return ""
    try:
        plan = AgentPlan.model_validate(raw)
    except Exception:
        return ""
    if not plan.steps:
        return ""
    current_index = _current_plan_index(session)
    target = plan.steps[0]
    for step in plan.steps:
        if step.index >= current_index:
            target = step
            break
    lines = [
        "## Current active step",
        "",
        f"- Step {target.index}/{len(plan.steps)}: {target.description}",
        f"- Step type: {classify_step_type(target)}",
        f"- Expected outcome: {target.expected_outcome}",
    ]
    if target.target_files:
        lines.append(f"- Target files: {', '.join(target.target_files)}")
        lines.append("- Focus first on these files if they exist in the current workspace.")
    if target.done_when:
        lines.append(f"- Done when: {target.done_when}")
    if target.verification_hint:
        lines.append(f"- Verification hint: {target.verification_hint}")
    lines.append("")
    lines.append("Focus on this step next. Read the necessary related files once, then move into editing or verification. Do not keep re-reading the same context if you already have enough information to act.")
    return "\n".join(lines)


def _advance_plan_if_useful_progress(session: Session, history: list[dict], *, workspace: Path | None = None) -> None:
    status = session.metadata.get(_PLAN_STATUS_METADATA_KEY)
    if status not in {"approved", "consumed"}:
        return
    raw = session.metadata.get(_PLAN_METADATA_KEY)
    if not isinstance(raw, dict):
        return
    try:
        plan = AgentPlan.model_validate(raw)
    except Exception:
        return
    if not plan.steps:
        return
    if len(history) < 2:
        return
    current = _current_plan_index(session)
    active = next((step for step in plan.steps if step.index >= current), plan.steps[-1])
    target_files = {str(path).lower() for path in active.target_files} if active.target_files else set()
    tail = history[-3:]
    seen_tools = set()
    touched_files = set()
    for message in tail:
        content = message.get("content")
        if not isinstance(content, list):
            continue
        for block in content:
            if not isinstance(block, dict):
                continue
            block_type = block.get("type")
            if block_type == "tool_use":
                tool_name = block.get("name")
                tool_input = block.get("input") or {}
                seen_tools.add(tool_name)
                if tool_name == "write_file":
                    path = str(tool_input.get("path", "")).strip().lower()
                    if path:
                        touched_files.add(path)
                elif tool_name == "replace_in_file":
                    path = str(tool_input.get("path", "")).strip().lower()
                    if path:
                        touched_files.add(path)
                elif tool_name == "apply_patch":
                    touched_files.add("apply_patch")
                elif tool_name == "bash":
                    command = str(tool_input.get("command", "")).strip()
                    if "smoke_test" in command or "pytest" in command or "test" in command:
                        seen_tools.add("verification")
            if block_type == "tool_result":
                seen_tools.add("tool_result")
    workspace_completion = False
    if workspace is not None and target_files:
        try:
            workspace_completion = all((workspace / path).exists() for path in active.target_files)
        except Exception:
            workspace_completion = False
    has_mutation = bool(seen_tools & {"write_file", "replace_in_file", "apply_patch", "tool_result"})
    has_read = bool(seen_tools & {"read_file", "glob", "grep", "bash", "verification"})
    should_advance = False
    if workspace_completion:
        should_advance = True
    if has_mutation:
        if not target_files or touched_files & target_files or "apply_patch" in touched_files:
            should_advance = True
    if has_read:
        if not target_files or not has_mutation:
            should_advance = True
    if should_advance:
        session.metadata["current_plan_step_index"] = current + 1


def _recent_tool_names(history: list[dict], *, tail: int = 3) -> list[str]:
    names: list[str] = []
    for message in history[-tail:]:
        content = message.get("content")
        if not isinstance(content, list):
            continue
        for block in content:
            if isinstance(block, dict) and block.get("type") == "tool_use":
                name = block.get("name")
                if isinstance(name, str):
                    names.append(name)
    return names


def _replan_current_plan(*, session: Session, settings, client, history: list[dict]) -> None:
    status = session.metadata.get(_PLAN_STATUS_METADATA_KEY)
    if status not in {"approved", "consumed"}:
        return
    raw = session.metadata.get(_PLAN_METADATA_KEY)
    if not isinstance(raw, dict):
        return
    try:
        current_plan = AgentPlan.model_validate(raw)
    except Exception:
        return
    if not current_plan.steps:
        return
    replan_count = int(session.metadata.get("current_plan_replan_count", 0))
    if replan_count >= 1:
        return
    recent_tools = _recent_tool_names(history)
    progress_summary = (
        f"Recent tools: {', '.join(recent_tools) if recent_tools else 'none'}\n"
        f"Current step index: {_current_plan_index(session)}\n"
        "The agent has not advanced the current step enough. Prefer a tighter, step-focused revision."
    )
    try:
        revised = replan(
            client,
            model_id=settings.model_id,
            user_goal=current_plan.goal,
            current_plan=current_plan,
            progress_summary=progress_summary,
        )
    except Exception:
        return
    session.metadata[_PLAN_METADATA_KEY] = revised.model_dump(mode="json")
    session.metadata[_PLAN_STATUS_METADATA_KEY] = "approved"
    session.metadata["current_plan_step_index"] = 1
    session.metadata["current_plan_replan_count"] = replan_count + 1
    session.metadata["current_plan_same_step_count"] = 0


def _last_real_user_message(session: Session) -> str | None:

    for msg in reversed(session.messages):
        if msg.get("role") != "user":
            continue
        content = msg.get("content")
        if isinstance(content, str) and content.strip() and not content.strip().startswith("/"):
            return content.strip()
    return None


def _maybe_generate_plan_in_plan_mode(*, query: str, session: Session, settings, client) -> bool:
    if _current_mode(session) != "plan":
        return False
    thinking = console.status(
        "[dim]mybot is thinking...[/dim]",
        spinner="dots",
    )
    thinking.start()
    first_chunk_seen = False

    def _on_text(chunk: str) -> None:
        nonlocal first_chunk_seen
        if not first_chunk_seen and chunk.strip():
            thinking.stop()
            first_chunk_seen = True
            console.print("[bold bright_magenta]Assistant[/] [dim]›[/] ", end="")
        console.print(chunk, end="", highlight=False, soft_wrap=True)

    try:
        policy = classify_intent(query, client=client, model_id=settings.model_id)
        plan_text = create_plan_text(
            client,
            model_id=settings.model_id,
            user_goal=query,
            policy=policy,
            workspace_hint=str(settings.workdir),
            on_text=_on_text,
        )
        if first_chunk_seen:
            console.print()
        plan = parse_plan_text(
            client,
            model_id=settings.model_id,
            plan_text=plan_text,
        )
    except Exception as exc:
        if not first_chunk_seen:
            thinking.stop()
        console.print(f"[red]Plan failed:[/] {exc}\n")
        return True
    finally:
        if not first_chunk_seen:
            thinking.stop()
    session.metadata[_PLAN_METADATA_KEY] = plan.model_dump(mode="json")
    session.metadata[_PLAN_STATUS_METADATA_KEY] = "draft"
    console.print("\n[dim]计划已保存为 draft。若认可，请按[/] [bold]Tab[/] [dim]或输入[/] [bold]/build[/] [dim]切回执行模式。[/]\n")
    return True


def _handle_slash_new(
    query: str,
    manager: SessionManager,
    session: Session,
) -> tuple[Session, list] | None:
    if query.strip().lower() != "/new":
        return None
    return _apply_new_session(manager, session)


def _handle_slash_mcp(query: str, mcp_manager: MCPManager | None) -> bool:
    """
    处理 /mcp 指令。返回 True 表示已处理该命令。
    参数:
        query: 用户输入的指令
        mcp_manager: MCP 管理器实例（可能为 None）
    """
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
    settings: "Settings",
    client: "LLMClient",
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


def _run_repl(cfg_path: Path) -> None:  # 运行 REPL
    ensure_config_file(cfg_path)  # 确保配置文件存在（如不存在则复制示例文件）
    if not credentials_configured(cfg_path): # 如果配置文件不存在，或者 model_id 和 api_key 为空，则提示用户配置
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
        # 运行交互式配置，reconfigure=False 表示不需要重新配置
        run_interactive_config(cfg_path, reconfigure=False)
    try:
        settings = load_settings(cfg_path)  # 加载配置
    except RuntimeError as e:
        console.print(f"[bold red]Config error:[/] {e}")  # 配置异常输出
        raise typer.Exit(code=1) from e  # 退出

    settings.workdir.mkdir(parents=True, exist_ok=True)  # 工作目录创建（若不存在）
    sync_steering_templates(settings.workdir)
    sync_bundled_into_workspace(settings.workdir)
    setup_logging(settings.log_level, log_file=settings.log_file)  # 日志初始化
    log.info("workdir=%s", settings.workdir)

    # 连接 MCP 服务器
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
    # 构造工具注册表（handlers）和 API 工具 schema 列表（tools），含 MCP 工具
    handlers, tools = build_tool_registry(settings, client, mcp_manager=mcp_manager)

    manager = SessionManager(settings.workdir)
    chat_id = uuid.uuid4().hex
    session = manager.get_or_create(chat_id)
    history: list = session.messages  # 与 session.messages 同一列表引用
    log.info("session chat_id=%s", session.key)

    # MCP 工具列表（供 system_prompt 使用）
    mcp_tools = mcp_manager.get_tools() if mcp_manager else []

    status_lines = [
        "[dim]Workspace[/]",
        f"[cyan]{settings.workdir}[/]",
    ]
    command_lines = [
        "[dim]Session[/]   [bold]/session[/]   [bold]/new[/]",
        "[dim]Modes[/]     [bold]Tab[/]   [bold]/plan[/]   [bold]/build[/]   [bold]/clear-plan[/]",
        "[dim]Tools[/]     [bold]/compact[/]   [bold]/mcp[/]",
        "[dim]Exit[/]      [bold]q[/]   [bold]exit[/]   [bold]bye[/]   [bold]Ctrl+C[/]",
    ]
    banner_text = Text(MYBOT_ASCII_BANNER, style="bold bright_cyan")
    welcome_body = Group(
        Align.center(banner_text),
        Text(""),
        Text.from_markup("\n".join(status_lines)),
        Text(""),
        Text.from_markup("\n".join(command_lines)),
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
    console.print(Rule(style="dim"))  # 分隔线
    console.print(
        f"[dim]当前[/] [bold]{session.title}[/] [dim]· chat_id[/] [cyan]{session.key}[/] [dim]·[/] [bold]/session[/] [dim]管理会话[/]\n"
    )

    tracker = TokenTracker(model_id=settings.model_id)
    session.metadata.setdefault(_MODE_METADATA_KEY, "build")
    prompt_session = _create_repl_prompt_session(session)

    # 主 REPL 循环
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

            # 处理 /mcp 指令
            if _handle_slash_mcp(query, mcp_manager):
                continue

            # 处理 /compact 指令
            if _handle_slash_compact(query, session, settings, client, mcp_tools, tools):
                manager.save(session)
                continue

            # 处理 /session 指令
            switched = _handle_slash_session(query, manager, session)
            # 如果切换会话成功，则更新会话和历史记录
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
        # 断开所有 MCP 服务器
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
    # 运行交互式配置，reconfigure=True 表示需要重新配置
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


# 主入口：无子命令时也执行 callback（否则 Typer 会报 Missing command）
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
    """
    mybot CLI：默认进入 REPL；可用 --config / -c 指定配置文件。
    """
    if ctx.invoked_subcommand is not None:
        # 如果调用了子命令，则直接返回
        return

    cfg_path = _resolve_cfg_path(config)
    _run_repl(cfg_path)
    console.print("[dim]Goodbye.[/]\n")


def main() -> None:
    """Console script entry: ``mybot``."""
    app()


if __name__ == "__main__":
    main()
