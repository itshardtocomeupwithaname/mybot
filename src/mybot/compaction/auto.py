"""Layer 2/3: consolidate older turns into workdir/history/*.md and advance session cursor."""

from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path

from anthropic import Anthropic

from mybot.session import METADATA_CONSOLIDATED_PREFIX, Session

log = logging.getLogger(__name__)


def _split_head_tail(messages: list, tail_n: int) -> tuple[list, list]:
    """
    将 messages 分为待摘要的 head 与保留原文的 tail。
    tail 目标条数为 tail_n；若 tail 首条不是 user，则从 head 并入更早的消息直到 tail 以 user 开头
    （避免摘要后出现连续 assistant，违反多轮约定）。
    """
    if tail_n <= 0 or len(messages) <= tail_n:
        return list(messages), []

    head = list(messages[:-tail_n])
    tail = list(messages[-tail_n:])
    while tail and head and tail[0].get("role") != "user":
        tail.insert(0, head.pop())
    if not head:
        return list(messages), []
    return head, tail


def append_markdown_section(
    path: Path, # 目标文件路径（Path对象）  markdown文件路径
    *,
    heading: str, # 标题 markdown块的标题
    body: str, # 正文 markdown块的正文
    index_comment: str, # 索引注释 markdown块的索引注释
) -> None:
    """
    将 markdown 块追加到指定路径的文件中。
    如果文件不存在，则创建文件并写入头部和首个 markdown 块。
    如果文件已存在，则追加新的 markdown 块。
    
    参数:
        path: 目标文件路径（Path对象）
        heading: 标题
        body: 正文
        index_comment: 索引注释
    """
    # 确保目标目录存在
    path.parent.mkdir(parents=True, exist_ok=True)
    # 获取当前时间戳，格式为“年-月-日 时:分”
    stamp = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M")
    # 组织要追加的 markdown 块：标题、注释、正文
    chunk = (
        f"\n\n## {heading} ({stamp})\n\n"
        f"<!-- {index_comment} -->\n\n"
        f"{body.strip()}\n"
    )
    if path.is_file():
        # 如果文件已存在，追加新的 markdown 块
        # 打开文件，以追加模式写入
        with path.open("a", encoding="utf-8") as f:
            f.write(chunk)
    else:
        # 如果文件不存在，写入头部和首个 markdown 块
        header = (
            "# Consolidated session history\n\n"
            "_Appended by mybot when context is compacted._\n"
        )
        path.write_text(header + chunk, encoding="utf-8")


def _summarize_conversation_segment(
    *,
    client: Anthropic, # Anthropic客户端
    model_id: str, # 模型ID
    head: list, # 消息列表
    max_chars: int, # 最大字符数
    history_path: Path, # 历史文件路径  
    abs_start: int, # 开始索引
    abs_end: int, # 结束索引
) -> str:
    """
    总结对话片段，输出markdown友好文本。
    
    参数:
        client: Anthropic客户端
        model_id: 模型ID
        head: 消息列表
        max_chars: 最大字符数
        history_path: 历史文件路径
        abs_start: 开始索引
        abs_end: 结束索引
    """
    # 将head（消息列表）转为JSON字符串，default=str用于处理不可序列化对象，ensure_ascii=False保留中文等非ASCII字符
    blob = json.dumps(head, default=str, ensure_ascii=False)
    # 取JSON字符串的后max_chars个字符，确保摘要不会超出长度限制
    conversation_text = blob[-max_chars:] if len(blob) > max_chars else blob
    # 得到历史文件的绝对路径字符串
    hist_ref = str(history_path.resolve())
    # 生成prompt，要求AI总结对话片段，输出markdown友好文本
    prompt = (
        "The following JSON is an EARLIER segment of a coding-agent conversation. "
        "More recent turns remain in the active session tail and will be sent verbatim to you after this consolidation.\n"
        "This summary will be appended to the session HISTORY file for long-term reference.\n"
        f"HISTORY path: {hist_ref}\n"
        "Produce Markdown-friendly output (short heading optional, bullet lists OK) suitable for append-only logs; keep entity names and file paths literal when important.\n"
        f"Your first line MUST be exactly: Messages index range: {abs_start}..{abs_end} "
        "(indices in the full session message list, 0-based, end inclusive).\n"
        "Then summarize for continuity. Include: "
        "1) What was accomplished, 2) State leading up to the omitted recent turns, "
        "3) Key decisions and constraints. "
        "Be concise but preserve critical details.\n\n"
        + conversation_text # 对话片段的JSON字符串
    )
    # 调用Anthropic客户端生成摘要，max_tokens设定生成回复最大长度
    response = client.messages.create(
        model=model_id,
        messages=[{"role": "user", "content": prompt}],
        max_tokens=2000,
    )
    block = response.content[0]
    # 如果block有text属性，则返回其内容，否则返回block的字符串表现形式
    return block.text if hasattr(block, "text") else str(block)


def consolidate_session(
    session: Session,
    *,
    client: Anthropic,
    model_id: str,
    history_path: Path,
    max_chars: int,
    tail_messages: int = 0, # 保留的尾部消息条数
    prefix_max_chars: int = 80_000, # 合并前缀最大字符数
) -> bool:
    """
    合并会话历史，将较旧的消息摘要写入历史文件，并在元数据中维护合并进度和片段摘要。
    
    参数说明：
        session: 当前 Session 对象，包含全部消息及合并进度 (last_consolidated)。
        client: Anthropic 客户端实例，用于调用模型生成摘要。
        model_id: 使用的模型ID（如 "claude-3-opus-20240229"）。
        history_path: markdown 合并历史的目标文件路径。
        max_chars: 摘要时输入消息内容允许的最大字符数（超出则截断）。
        tail_messages: 合并后需原文保留在 session 尾部的消息条数，防止最近对话被摘要掉。
        prefix_max_chars: metadata[consolidated_prefix] 维护的累计摘要最大长度，超出则左侧截断。
    返回值：
        如果有内容被成功合并，则返回 True，否则返回 False（如无可合并内容）。
    """
    # 获取尚未被consolidate的消息窗口（即从上次合并后的第一条到最新的所有消息）
    window = session.messages[session.last_consolidated :]
    # window为空的情况：当session.last_consolidated等于当前session.messages的长度（即所有消息都已经被合并过，没有新的消息需要合并）时，window会是空列表
    if not window:
        return False  # 如果没有消息需要合并，返回False

    # 将窗口分为head（要总结的前半部分）和tail（保留的尾部消息）
    head, tail = _split_head_tail(window, tail_messages)
    if not tail:
        head = list(window)  # 如果没有尾部，说明全部都是head（全部需要合并）

    # 当head为空时，说明当前窗口中要用于总结的消息为空，可能有如下几种情况：
    # 1) window本身为空（此情况已被上面的判断处理，不会执行到这里）
    # 2) tail_messages等于窗口长度，即全部消息都被保留在尾部，没有内容可供总结
    # 3) _split_head_tail分割逻辑特殊导致head为空
    if not head:
        return False  # head为空没有需要总结的内容

    abs_start = session.last_consolidated  # 本次合并首条消息绝对索引
    abs_end = session.last_consolidated + len(head) - 1  # 本次合并末条消息绝对索引
    index_comment = f"messages_abs_{abs_start}_{abs_end}"  # 合并范围注释字符串

    # 总结head中的消息片段，返回markdown字符串
    summary = _summarize_conversation_segment(
        client=client,
        model_id=model_id,
        head=head,
        max_chars=max_chars,
        history_path=history_path,
        abs_start=abs_start,
        abs_end=abs_end,
    )

    # 把总结追加到历史文件中（markdown段落）
    append_markdown_section(
        history_path,
        heading="Consolidation",
        body=summary,
        index_comment=index_comment,
    )
    log.info("History consolidation appended: %s (%s)", history_path, index_comment)

    # 合并片段写入 metadata[consolidated_prefix]，用于追踪和上下文
    intro = (
        f"Prior context consolidated; full sections in `{history_path.resolve()}`. "
        "Below are rolling summaries (newest sections last after separators).\n\n"
    )
    section = f"### messages {abs_start}..{abs_end}\n\n{summary.strip()}\n"
    prev = session.metadata.get(METADATA_CONSOLIDATED_PREFIX) or ""
    if not str(prev).strip():
        new_prefix = intro + section  # 如果还没有合并前缀，先写intro和section
    else:
        new_prefix = str(prev).rstrip() + "\n\n---\n\n" + section  # 否则加分隔符和新section

    # 左侧截断，确保长度不超过prefix_max_chars
    if len(new_prefix) > prefix_max_chars:
        # 如果合并前缀长度超过prefix_max_chars，则截断左侧多余的字符
        new_prefix = new_prefix[-prefix_max_chars:]

    # 更新会话的合并前缀和last_consolidated位置
    session.metadata[METADATA_CONSOLIDATED_PREFIX] = new_prefix
    session.last_consolidated += len(head)
    return True  # 标记本次合并已执行
