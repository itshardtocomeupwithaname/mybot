"""CLI entry: Typer + Rich REPL."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import typer
from rich.align import Align
from rich.console import Console, Group
from rich.markdown import Markdown
from rich.panel import Panel
from rich.prompt import Prompt
from rich.rule import Rule
from rich.text import Text

from mybot.agent import agent_loop
from mybot.config import ensure_config_file, load_settings, resolve_config_path, system_prompt
from mybot.llm.client import create_client
from mybot.logging_setup import setup_logging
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


def _run_repl(cfg_path: Path) -> None:  # 运行 REPL
    ensure_config_file(cfg_path)  # 确保配置文件存在（如不存在则复制示例文件）
    try:
        settings = load_settings(cfg_path)  # 加载配置
    except RuntimeError as e:
        console.print(f"[bold red]Config error:[/] {e}")  # 配置异常输出
        raise typer.Exit(code=1) from e  # 退出

    settings.workdir.mkdir(parents=True, exist_ok=True)  # 工作目录创建（若不存在）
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

    cfg_path = config.resolve() if config is not None else resolve_config_path()
    _run_repl(cfg_path)
    console.print("[dim]Goodbye.[/]\n")


def main() -> None:
    """Console script entry: ``mybot``."""
    app()


if __name__ == "__main__":
    main()
