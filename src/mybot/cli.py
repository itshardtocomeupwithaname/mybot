"""CLI entry: Typer + Rich REPL."""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Optional

import typer
from rich.align import Align
from rich.console import Console, Group
from rich.markdown import Markdown
from rich.panel import Panel
from rich.prompt import Confirm, Prompt
from rich.rule import Rule
from rich.text import Text

from mybot.agent import agent_loop
from mybot.config import (
    credentials_configured,
    ensure_config_file,
    load_and_sync_config_keys,
    load_settings,
    resolve_config_path,
    save_config_dict,
    system_prompt,
)
from mybot.llm.client import create_client
from mybot.logging_setup import setup_logging
from mybot.skills_loader import sync_bundled_into_workspace
from mybot.steering_sync import sync_steering_templates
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


def _resolve_cfg_path(config: Optional[Path]) -> Path:
    return config.resolve() if config is not None else resolve_config_path()


def _config_wizard_intro(path: Path, *, reconfigure: bool) -> None:
    path_s = str(path.resolve())
    hint = (
        "[dim]可更新模型 ID、API 基址；若已保存 API 密钥，可选择是否保留。[/]"
        if reconfigure
        else "[yellow]首次使用[/][dim] · 请补全必填项；可选项可直接回车。[/]"
    )
    body = Group(
        Text.from_markup(f"[dim]配置文件[/] [cyan]{path_s}[/]"),
        Text(""),
        Text.from_markup(hint),
    )
    console.print()
    console.print(
        Panel.fit(
            body,
            title="[bold bright_cyan]配置向导[/]",
            subtitle="[dim]Interactive setup[/]",
            border_style="cyan",
            padding=(1, 2),
        )
    )
    console.print()


def _config_step_rule(step: int, total: int, title_zh: str) -> None:
    console.print(
        Rule(
            f"[bold cyan]{step}[/][dim]/{total}[/] · [bold]{title_zh}[/]",
            style="dim",
        )
    )


_CFG_STEPS = 3


def run_interactive_config(path: Path, *, reconfigure: bool) -> None:
    """
    Rich 向导：写入 model_id、anthropic_api_key、anthropic_base_url（可选）。
    reconfigure=True（mybot init）时可在已有值基础上修改；密钥可选择保留。
    """
    data = load_and_sync_config_keys(path)
    cur_m = str(data.get("model_id") or "").strip()
    cur_k = str(data.get("anthropic_api_key") or "").strip()
    cur_base_raw = data.get("anthropic_base_url")
    if cur_base_raw is None or (
        isinstance(cur_base_raw, str) and not str(cur_base_raw).strip()
    ):
        cur_u = ""
    else:
        cur_u = str(cur_base_raw).strip()

    _config_wizard_intro(path, reconfigure=reconfigure)

    _config_step_rule(1, _CFG_STEPS, "Model ID")
    while True:
        model_id = Prompt.ask(
            "[bold]Model ID[/] [dim](model_id · 必填)[/]",
            default=cur_m,
        ).strip()
        if model_id:
            break
        console.print("[yellow]|[/] [yellow]model_id 不能为空。[/]")

    _config_step_rule(2, _CFG_STEPS, "API Key")
    if reconfigure and cur_k:
        if Confirm.ask(
            "[bold]更新API Key？[/] [dim](是否使用新的 anthropic_api_key)[/]",
            default=False,
        ):
            while True:
                api_key = Prompt.ask(
                    "[bold]API Key[/] [dim](anthropic_api_key · 必填)[/]",
                    password=True,
                ).strip()
                if api_key:
                    break
                console.print("[yellow]|[/] [yellow]anthropic_api_key 不能为空。[/]")
        else:
            api_key = cur_k
    else:
        while True:
            api_key = Prompt.ask(
                "[bold]API Key[/] [dim](anthropic_api_key · 必填)[/]",
                password=True,
            ).strip()
            if api_key:
                break
            console.print("[yellow]|[/] [yellow]anthropic_api_key 不能为空。[/]")

    _config_step_rule(3, _CFG_STEPS, "API 基址（可选）")
    base_hint = Panel(
        Text.from_markup(
            "[dim]· 兼容端 / 代理的 API Base URL；留空表示官方 endpoint。\n"
            "· 输入单个 [bold]-[/][dim] 清除已保存的地址；直接回车保留上方默认值（若有）。[/]"
        ),
        border_style="dim",
        padding=(0, 1),
    )
    console.print(base_hint)
    base_line = Prompt.ask(
        "[bold]API Base URL[/] [dim](anthropic_base_url · 可选)[/]",
        default=cur_u,
    ).strip()
    if not base_line or base_line == "-":
        data["anthropic_base_url"] = None
    else:
        data["anthropic_base_url"] = base_line

    data["model_id"] = model_id
    data["anthropic_api_key"] = api_key
    save_config_dict(path, data)


def _run_repl(cfg_path: Path) -> None:  # 运行 REPL
    ensure_config_file(cfg_path)  # 确保配置文件存在（如不存在则复制示例文件）
    if not credentials_configured(cfg_path): # 如果配置文件不存在，或者 model_id 和 api_key 为空，则提示用户配置
        if not sys.stdin.isatty():
            console.print()
            console.print(
                Panel(
                    Text.from_markup(
                        "[yellow]尚未配置 model_id / anthropic_api_key。[/]\n\n"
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
    log.info("workdir=%s transcript_dir=%s", settings.workdir, settings.transcript_dir)  # 打印当前工作目录和对话记录目录

    client = create_client(settings)  # 创建 LLM 客户端（如Anthropic）
    handlers, tools = build_tool_registry(settings)  # 构造工具注册表和工具描述列表
    history: list = []  # 消息历史

    # 构造会话面板副标题
    subtitle = Text.assemble(
        ("Workspace\n", "dim"),
        (str(settings.workdir), "cyan"),
        "\n",
        ("stream_output: ", "dim"),
        (str(settings.stream_output), "yellow"),
        "\n\n",
        ("Exit: ", "dim"),
        ("q", "bold"),
        (" · ", "dim"),
        ("exit", "bold"),
        (" · ", "dim"),
        ("bye", "bold"),
        (" · ", "dim"),
        ("Ctrl+C", "bold"),
    )
    banner_text = Text(MYBOT_ASCII_BANNER, style="bold bright_cyan")
    welcome_body = Group(
        Align.center(banner_text),
        Text(""),
        subtitle,
    )
    console.print()
    console.print(
        Panel.fit(
            welcome_body,
            subtitle="[dim]Interactive session · local coding agent[/]",
            border_style="cyan",
            padding=(1, 2),
        )
    )
    console.print(Rule(style="dim"))  # 分隔线

    # 主 REPL 循环
    while True:
        try:
            # 提示用户输入
            query = Prompt.ask(
                "[bold bright_cyan]You[/] [dim]›[/]",
                default="",
                show_default=False,
            )
        except (EOFError, KeyboardInterrupt):
            break  # 用户输入 Ctrl+C 或 Ctrl+D 直接退出

        if query.strip().lower() in ("q", "exit", "bye"):  # 常见退出命令：q、exit、bye
            break
        if not query.strip():  # 空输入提示
            console.print("[dim]Please enter a message.[/]\n")
            continue

        system = system_prompt(settings)  # 每轮获取包含当前时间的 system prompt
        history.append({"role": "user", "content": query})  # 追加用户消息到历史

        # 调用核心 agent 循环（带历史+工具等信息），自动处理压缩/工具调用/回复追加
        agent_loop(
            history,
            settings=settings,
            client=client,
            system=system,
            tool_handlers=handlers,
            tools=tools,
            console=console,
        )

        # 非流式输出时，渲染返回内容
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
        console.print("\n")  # 轮次结束后换行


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
    """交互式写入 model_id、anthropic_api_key，以及可选的 anthropic_base_url。"""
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
