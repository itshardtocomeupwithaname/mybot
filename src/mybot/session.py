"""Session persistence: JSONL under workdir/sessions."""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

_SAFE_NAME_MAX = 120 # 安全文件名最大长度

# 会话元数据键：追加到API消息前的滚动摘要文本（不在消息列表中）
METADATA_CONSOLIDATED_PREFIX = "consolidated_prefix"

# 默认会话标题：新会话
DEFAULT_SESSION_TITLE = "new session"
# _SESSION_TITLE_MAX_LEN 与 _SAFE_NAME_MAX 没有冲突：前者用于控制会话标题（在UI等展示用途，clip_session_title），后者用于限制磁盘文件名长度（safe_session_filename）。
_SESSION_TITLE_MAX_LEN = 24 # 会话标题最大长度


def clip_session_title(text: str, max_len: int = _SESSION_TITLE_MAX_LEN) -> str:
    """
    截断会话标题，确保不超过指定最大长度。
    参数:
        text: 原始会话标题字符串
        max_len: 最大长度（默认 _SESSION_TITLE_MAX_LEN）
    返回:
        规范化且不超过最大长度的会话标题字符串，超长时末尾带省略号“…”
    """
    s = " ".join((text or "").strip().split())  # 去除首尾空白，并将多余空白归一化为空格
    if not s:
        return DEFAULT_SESSION_TITLE  # 如果为空则使用默认标题
    if len(s) <= max_len:
        return s  # 未超过最大长度则直接返回
    return s[: max_len - 1] + "…"  # 超长则截断，末尾加省略号


def _first_user_text_for_title(messages: list[dict]) -> str | None:
    """
    从会话消息列表中，获取第一个 user 角色的消息文本（用于生成会话标题）。
    参数:
        messages: 消息字典列表
    返回:
        第一个 user 消息的文本内容（去除首尾空白），如无则返回 None
    """
    for msg in messages:
        if msg.get("role") != "user":
            continue  # 跳过非 user 角色的消息
        content = msg.get("content")
        if isinstance(content, str) and content.strip():
            return content.strip()  # 返回第一个非空字符串内容
    return None  # 如果未找到 user 文本，返回 None



def safe_session_filename(key: str) -> str:
    """
    将会话 key 转换为安全的文件名。
    参数:
        key: 会话 key
    返回:
        安全的文件名字符串，只包含字母、数字、下划线、点和连字符
    """
    s = re.sub(r"[^\w.\-]+", "_", key.strip())  # 将非字母、数字、下划线、点和连字符的字符替换为下划线
    if not s:
        s = DEFAULT_SESSION_TITLE
    return s[:_SAFE_NAME_MAX]


def _to_jsonable(obj: Any) -> Any:
    """
    将对象转换为 JSON 可序列化的格式。
    参数:
        obj: 要转换的对象
    返回:
        转换后的 JSON 可序列化对象
    """
    if obj is None or isinstance(obj, (str, int, float, bool)):
        # 如果对象为 None 或基本类型，直接返回
        return obj
    if hasattr(obj, "model_dump"):
        # 如果对象有 model_dump 方法，尝试使用 model_dump 方法转换
        try:
            return obj.model_dump(mode="json")
        except TypeError:
            return obj.model_dump()
    if isinstance(obj, dict):
        # 如果对象为字典，递归转换字典的每个键值对
        return {k: _to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        # 如果对象为列表或元组，递归转换列表或元组的每个元素
        return [_to_jsonable(x) for x in obj]
    # 如果以上条件都不满足，则将对象转换为字符串
    return str(obj)


def _content_to_jsonable(content: Any) -> Any:
    """
    将消息内容转换为可 JSON 序列化的对象格式。
    参数:
        content: 消息内容，任意类型
    返回:
        可 JSON 序列化的对象
    """
    return _to_jsonable(content)


def _message_to_jsonable(msg: dict) -> dict:
    """
    将消息转换为可 JSON 序列化的对象格式。
    参数:
        msg: 消息字典
    返回:
        可 JSON 序列化的消息对象
    """
    # 不是，content 有可能是字符串、块对象列表（如 tool_use 结构）、甚至其它类型。
    # 具体结构取决于对话记录格式，比如 user/assistant 消息的 content 既可能是 str，也可能是嵌套 dict/list。
    out = {"role": msg["role"], "content": _content_to_jsonable(msg.get("content"))}
    # 返回包含角色和内容的消息对象
    return out


@dataclass
class Session:
    key: str
    messages: list[dict]
    created_at: float
    updated_at: float
    metadata: dict[str, Any]
    last_consolidated: int = 0
    title: str = DEFAULT_SESSION_TITLE

    @staticmethod
    def empty(key: str) -> Session:
        now = time.time()
        return Session(
            key=key,
            messages=[],
            created_at=now,
            updated_at=now,
            metadata={},
            last_consolidated=0,
            title=DEFAULT_SESSION_TITLE,
        )


@dataclass(frozen=True)
class SessionInfo:
    key: str
    path: Path
    updated_at: float
    message_count: int
    on_disk: bool
    title: str = DEFAULT_SESSION_TITLE


class SessionManager:
    def __init__(self, workdir: Path) -> None:
        self._workdir = Path(workdir).resolve()
        self._sessions_dir = self._workdir / "sessions"
        self._sessions_dir.mkdir(parents=True, exist_ok=True)
        self._cache: dict[str, Session] = {}

    @property
    def workdir(self) -> Path:
        return self._workdir

    @property
    def sessions_dir(self) -> Path:
        return self._sessions_dir

    def history_path(self, key: str) -> Path:
        """
        获取会话的 Markdown 历史文件路径。
        参数:
            key: 会话 key
        返回:
            会话的 Markdown 历史文件路径
        """
        return self._workdir / "history" / f"{safe_session_filename(key)}.md"

    def path_for_key(self, key: str) -> Path:
        """
        获取会话的 JSONL 文件路径。
        参数:
            key: 会话 key
        返回:
            会话的 JSONL 文件路径
        """
        return self._sessions_dir / f"{safe_session_filename(key)}.jsonl"

    def delete(self, key: str) -> bool:
        """删除会话：移除缓存 + 删除 JSONL 文件 + 删除对应 history md 文件。"""
        self._cache.pop(key, None)
        path = self.path_for_key(key)
        deleted = False
        if path.is_file():
            path.unlink()
            deleted = True
        hist = self.history_path(key)
        if hist.is_file():
            hist.unlink()
        return deleted

    def invalidate(self, key: str) -> None:
        """
        从缓存中移除指定会话。
        参数:
            key: 会话 key
        """
        self._cache.pop(key, None)

    def get_or_create(self, key: str) -> Session:
        """
        从缓存中获取指定会话，如果不存在则创建新会话。
        参数:
            key: 会话 key
        返回:
            会话对象
        """
        if key in self._cache:
            return self._cache[key]
        # 如果缓存中不存在指定会话，则从磁盘加载会话
        path = self.path_for_key(key)
        if path.is_file():  
            # 如果文件存在，则从文件加载会话
            loaded = self._load_file(path)
            # 如果加载失败，则创建空会话
            if loaded is None:
                log.warning("Corrupt or unreadable session file, starting empty: %s", path)
                # 创建空会话
                sess = Session.empty(key)
            else:
                sess = loaded
        else:
            # 如果文件不存在，则创建空会话
            sess = Session.empty(key)
        # 将加载的会话对象添加到缓存中
        self._cache[key] = sess
        return sess

    def load_fresh(self, key: str) -> Session:
        """
        丢弃指定 key 的缓存项，并从磁盘重新加载会话（如果没有则新建空会话）。
        参数:
            key: 会话 key
        返回:
            会话对象
        """
        self.invalidate(key)         # 首先从缓存中移除该会话
        return self.get_or_create(key)  # 然后重新获取（从磁盘加载或新建）

    def _load_file(self, path: Path) -> Session | None:
        """
        从指定路径的文件中加载会话。
        参数:
            path: 文件路径
        返回:
            会话对象，如果加载失败则返回 None
        """
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError as e:
            log.warning("Cannot read session %s: %s", path, e)
            return None
        if not lines:
            return None
        try:
            # 尝试加载第一行（元数据）为 JSON 对象
            meta = json.loads(lines[0])
        except json.JSONDecodeError:
            return None
        if not isinstance(meta, dict) or meta.get("_type") != "metadata":
            # 如果第一行不是元数据，则返回 None
            return None
        # 获取会话 key
        key = str(meta.get("key") or "")
        if not key:
            # stem是文件名不带扩展名的部分
            stem = path.stem
            key = stem
        # 初始化消息列表
        messages: list[dict] = []
        for line in lines[1:]:
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(msg, dict) and "role" in msg:
                messages.append(msg)

        created = float(meta.get("created_at") or time.time())
        updated = float(meta.get("updated_at") or created)
        last_c = int(meta.get("last_consolidated") or 0)
        extra_meta = meta.get("metadata")
        if not isinstance(extra_meta, dict):
            extra_meta = {}
        raw_title = meta.get("title")
        if isinstance(raw_title, str) and raw_title.strip():
            # 如果标题不为空，则使用标题
            title = raw_title.strip()
        else:
            # 如果标题为空，则使用默认标题
            title = DEFAULT_SESSION_TITLE

        # 创建会话对象
        sess = Session(
            key=key,
            messages=messages,
            created_at=created,
            updated_at=updated,
            metadata=extra_meta,
            last_consolidated=last_c,
            title=title,
        )
        # 如果会话标题为默认标题且有消息，则使用第一条用户消息的文本作为会话标题
        if sess.title == DEFAULT_SESSION_TITLE and messages:
            # 如果会话标题为默认标题且有消息，则使用第一条用户消息的文本作为会话标题
            preview = _first_user_text_for_title(messages)
            if preview:
                # 如果第一条用户消息的文本不为空，则使用第一条用户消息的文本作为会话标题
                sess.title = clip_session_title(preview)
        return sess

    def save(self, session: Session) -> None:
        """
        保存会话到磁盘。
        参数:
            session: 会话对象
        """
        # 根据会话 key 获取对应的文件路径
        path = self.path_for_key(session.key)
        # 更新会话的更新时间为当前时间戳
        session.updated_at = time.time()
        # 构建元数据字典
        meta = {
            "_type": "metadata",                     # 类型标记为元数据
            "key": session.key,                      # 会话 key
            "title": session.title,                  # 会话标题
            "created_at": session.created_at,        # 会话创建时间
            "updated_at": session.updated_at,        # 会话更新时间
            "last_consolidated": session.last_consolidated,  # 最后摘要轮次
            "metadata": session.metadata,            # 额外元数据
        }
        # 第一行为元数据的 JSON
        parts = [json.dumps(meta, ensure_ascii=False)]
        # 追加每条消息的 JSON 表示，一行一条
        for msg in session.messages:
            parts.append(json.dumps(_message_to_jsonable(msg), ensure_ascii=False))
        # 合并为文本，以换行符分隔，并以换行结束
        text = "\n".join(parts) + "\n"
        # 临时文件路径（用于原子写入覆盖）
        tmp = path.with_suffix(path.suffix + ".tmp")
        # 先写入到临时文件
        tmp.write_text(text, encoding="utf-8")
        # 原子保存指的是通过先将数据写入临时文件，再用临时文件替换目标文件，确保写入过程中的任何异常不会导致目标文件损坏或内容不完整。
        tmp.replace(path)

    def list_sessions_on_disk(self) -> list[SessionInfo]:
        """
        列出磁盘上所有已保存的会话（Session），返回 SessionInfo 列表。
        优先展示最近更新的会话。
        """
        out: list[SessionInfo] = []
        # 遍历 sessions 目录下所有 .jsonl 文件
        # glob 是用于根据匹配模式（如通配符 *.jsonl）查找符合条件的文件路径的方法。
        # 例如 "*.jsonl" 匹配所有以 .jsonl 结尾的文件。
        for path in sorted(self._sessions_dir.glob("*.jsonl")):
            try:
                # 只读取文件的第一行，作为元数据
                first = path.read_text(encoding="utf-8").splitlines()[:1]
            except OSError as e:
                log.debug("Skip session list %s: %s", path, e)  # 读取异常则跳过
                continue
            if not first:
                continue  # 如果文件为空，跳过
            try:
                meta = json.loads(first[0])  # 第一行 json 解析
            except json.JSONDecodeError:
                continue  # 元数据非 json 格式则跳过
            if not isinstance(meta, dict) or meta.get("_type") != "metadata":
                continue  # 检查元数据类型
            key = str(meta.get("key") or path.stem)  # 优先用 meta 内的 key，否则用文件名
            try:
                # 会话更新时间，meta 有则优先用 meta，否则用文件的修改时间
                updated_at = float(meta.get("updated_at") or path.stat().st_mtime)
            except OSError:
                updated_at = time.time()  # 获取 stat 失败，取当前时间
            try:
                # 统计消息条数：文件总行数减一（第一行为元数据，不计入消息）
                with path.open(encoding="utf-8") as f:
                    n_lines = max(0, sum(1 for _ in f) - 1)
            except OSError:
                n_lines = 0
            msg_count = max(0, n_lines)
            # 会话标题，优先用 meta["title"]，否则用默认标题
            raw_t = meta.get("title")
            if isinstance(raw_t, str) and raw_t.strip():
                list_title = raw_t.strip()
            else:
                list_title = DEFAULT_SESSION_TITLE
            # 如果标题还是默认且有消息，则试图用首条 user 消息文本截取为标题
            if list_title == DEFAULT_SESSION_TITLE and msg_count > 0:
                try:
                    # 只查阅前 80 条消息行
                    tail_lines = path.read_text(encoding="utf-8").splitlines()[1:81]
                except OSError:
                    tail_lines = []
                for line in tail_lines:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        msg = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(msg, dict) or msg.get("role") != "user":
                        continue
                    content = msg.get("content")
                    if isinstance(content, str) and content.strip():
                        list_title = clip_session_title(content.strip())
                        break  # 找到首条 user 文本后跳出
            # 构建 SessionInfo，添加到返回列表
            out.append(
                SessionInfo(
                    key=key,
                    path=path,
                    updated_at=updated_at,
                    message_count=msg_count,
                    on_disk=True,
                    title=list_title,
                )
            )
        # 按 updated_at 降序排列，最新的排在前面
        out.sort(key=lambda i: i.updated_at, reverse=True)
        return out

    def merge_list_with_current(self, session: Session) -> list[SessionInfo]:
        """
        合并磁盘上的所有会话（list_sessions_on_disk），
        如果当前 session.key 不在磁盘会话中，则追加当前会话的信息。
        返回 SessionInfo 列表，按更新时间 updated_at 降序排列（最新在前）。
        """
        seen: set[str] = set()  # 已处理的会话 key 集合
        merged: list[SessionInfo] = []  # 合并后的 SessionInfo 列表
        # 遍历磁盘上的会话，加入 merged，并记录 key
        for info in self.list_sessions_on_disk():
            merged.append(info)
            seen.add(info.key)
        # 如果当前会话不存在于磁盘，则将其 SessionInfo 加入
        if session.key not in seen:
            merged.append(
                SessionInfo(
                    key=session.key,
                    path=self.path_for_key(session.key),
                    updated_at=session.updated_at,
                    message_count=len(session.messages),
                    on_disk=self.path_for_key(session.key).is_file(),
                    title=session.title,
                )
            )
        # 按更新时间降序排列
        merged.sort(key=lambda i: i.updated_at, reverse=True)
        return merged
