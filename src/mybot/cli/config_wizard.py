"""Interactive config wizard for first-time setup and reconfiguration."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from rich.console import Group
from rich.panel import Panel
from rich.prompt import Confirm, Prompt
from rich.rule import Rule
from rich.text import Text

from mybot.cli._console import console

from mybot.app.config import load_and_sync_config_keys, resolve_config_path, save_config_dict

_CFG_STEPS = 4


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
