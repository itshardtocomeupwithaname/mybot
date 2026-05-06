"""Session management: table display, create, switch, delete, batch delete."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime

from rich.prompt import Confirm, Prompt
from rich.table import Table
from rich.text import Text

from mybot.cli._console import console

from mybot.sessions import Session, SessionManager

log = logging.getLogger(__name__)


def _session_ts(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")


def _print_session_table(infos: list, current_key: str) -> None:
    table = Table(title="会话", show_header=True, header_style="bold dim")
    table.add_column("#", justify="right", style="dim")
    table.add_column("", width=2)
    table.add_column("title", overflow="ellipsis", max_width=36)
    table.add_column("chat_id", overflow="ellipsis", max_width=36, style="dim")
    table.add_column("msg", justify="right")
    table.add_column("updated", style="dim")

    for i, info in enumerate(infos, start=1):
        mark = "*" if info.key == current_key else ""
        key_cell = (
            f"{info.key} [dim](未落盘)[/]" if not info.on_disk else info.key
        )
        table.add_row(
            str(i),
            mark,
            Text.from_markup(info.title),
            Text.from_markup(key_cell),
            str(info.message_count),
            _session_ts(info.updated_at),
        )
    console.print(table)


def _apply_new_session(manager: SessionManager, session: Session) -> tuple[Session, list]:
    manager.save(session)
    new_key = uuid.uuid4().hex
    new_sess = manager.get_or_create(new_key)
    console.print(
        f"[green]新会话[/] [bold]{new_sess.title}[/] [dim]·[/] [cyan]{new_key}[/]"
    )
    log.info("new session chat_id=%s", new_key)
    return new_sess, new_sess.messages


def _apply_session_pick(
    manager: SessionManager,
    session: Session,
    n: int,
) -> tuple[Session, list] | None:
    infos = manager.merge_list_with_current(session)
    if n < 1 or n > len(infos):
        console.print(f"[yellow]序号超出范围：1–{len(infos)}[/]")
        return None
    target = infos[n - 1]
    if target.key == session.key:
        console.print("[dim]已在该会话。[/]")
        return None
    manager.save(session)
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
    infos = manager.merge_list_with_current(session)
    if not infos:
        console.print("[dim]暂无会话记录。[/]")
        return None
    _print_session_table(infos, session.key)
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
    """处理 /session 指令。返回切换后的 (session, history)，已处理但未切换时返回 (session, session.messages)。"""
    raw = query.strip()
    if not raw.lower().startswith("/session"):
        return None
    parts = raw.split(maxsplit=1)
    sub = parts[1].strip() if len(parts) > 1 else ""

    if sub.isdigit():
        picked = _apply_session_pick(manager, session, int(sub))
        return picked if picked is not None else (session, session.messages)
    if sub == "" or sub.lower() == "list":
        choice = _interactive_session_choice(manager, session)
        return choice if choice is not None else (session, session.messages)
    console.print("[yellow]用法：[/][dim]/session[/] · [dim]/session list[/] · [dim]/session 3[/]；新建请用 [bold]/new[/]")
    return (session, session.messages)


def _handle_slash_new(
    query: str,
    manager: SessionManager,
    session: Session,
) -> tuple[Session, list] | None:
    if query.strip().lower() != "/new":
        return None
    return _apply_new_session(manager, session)
