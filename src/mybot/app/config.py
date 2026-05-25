"""从用户目录 ~/.mybot/config.json 加载运行时配置。"""

from __future__ import annotations

import json
import hashlib
import logging
from dataclasses import dataclass
from datetime import date
from pathlib import Path
import subprocess

# Re-export for backward compatibility: ``from mybot.config import system_prompt``
from mybot.app.prompt import system_prompt  # noqa: F401

CONFIG_FILENAME = "config.json"
STATE_DIR_NAME = ".mybot"
PROJECTS_DIRNAME = "projects"
USER_PROFILE_FILENAME = "USER.md"
USER_SKILLS_DIRNAME = "skills"
LOG_DIRNAME = "log"

log = logging.getLogger(__name__)

def state_dir() -> Path:
    """~/.mybot（绝对路径）。"""
    # 获取当前用户的home目录，并拼接上.STATE_DIR_NAME（即".mybot"），返回其绝对路径
    return (Path.home() / STATE_DIR_NAME).resolve()


def default_workdir() -> Path:
    """默认 agent 工作区：启动时当前目录。"""
    return Path.cwd().resolve()


def user_profile_path() -> Path:
    """全局用户画像文件：~/.mybot/USER.md。"""
    return (state_dir() / USER_PROFILE_FILENAME).resolve()


def user_skills_dir() -> Path:
    """全局用户技能目录：~/.mybot/skills。"""
    return (state_dir() / USER_SKILLS_DIRNAME).resolve()


def project_state_root() -> Path:
    """项目状态根目录：~/.mybot/projects。"""
    return (state_dir() / PROJECTS_DIRNAME).resolve()


def _stable_project_key(workdir: Path) -> str:
    resolved = Path(workdir).resolve()
    repo_root = _git_repo_root(resolved)
    key_source = repo_root if repo_root is not None else resolved
    base = key_source.name or "workspace"
    digest = hashlib.sha1(str(key_source).encode("utf-8")).hexdigest()[:8]
    return f"{base}-{digest}"


def default_project_state_dir(workdir: Path) -> Path:
    """默认项目状态目录：~/.mybot/projects/<project-id>。"""
    return (project_state_root() / _stable_project_key(workdir)).resolve()


def _git_repo_root(path: Path) -> Path | None:
    try:
        completed = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=str(path),
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    if completed.returncode != 0:
        return None
    root = completed.stdout.strip()
    if not root:
        return None
    return Path(root).resolve()


def resolve_config_path() -> Path:
    """~/.mybot/config.json（绝对路径）。"""
    # 获取当前用户的home目录，并拼接上.STATE_DIR_NAME（即".mybot"），再拼接上CONFIG_FILENAME（即"config.json"），返回其绝对路径
    return (state_dir() / CONFIG_FILENAME).resolve()


def default_config_data() -> dict:
    """
    返回默认配置项字典。

    各项说明:
        active_model: 当前使用的模型档案名称
        models: 模型档案表，每个档案包含 api_type/model_id/api_key/base_url
        workdir: 可选，agent 工作区（空字符串则默认当前目录）
        state_dir: 可选，agent 项目状态目录（空字符串则默认 ~/.mybot/projects/<project-id>）
        token_threshold: 可选，官方 count_tokens 的 input_tokens 超此值时自动 compact（默认 5000）
        max_tokens: 可选，单次 LLM 响应最多生成 token 数（默认 32768）
        keep_recent: 可选，保留最近N条tool_result正文，较旧的替换为占位符
        min_replace_len: 可选，仅替换tool_result正文中超过该长度的字符串
        summarize_max_chars: 可选，仅摘要「老历史」时序列化后截断长度（字符）；后缀截断
        summarize_tail_messages: history 整合时保留会话末尾几条 message 原文（不参与摘要）
        consolidated_prefix_max_chars: rolling consolidated_prefix 最大字符数（超出则从头部截断）
        consolidate_min_tail_messages: 自适应整合时 tail 条数 k 的下限（减半不低于此）
        consolidate_max_rounds: 超阈整合最大步数（含仅减半不调 API），防死循环
        log_level: 可选，日志级别（默认 INFO）
        log_file: 可选，日志文件路径；空字符串则 state_dir/log/YYYY-MM-DD.log；JSON null 表示不写文件
    """
    return {
        "active_model": "",
        "models": {},
        "workdir": "",
        "state_dir": "",
        "token_threshold": 400000,
        "max_tokens": 32768,
        "keep_recent": 3,
        "min_replace_len": 100,
        "summarize_max_chars": 50000,
        "summarize_tail_messages": 6,
        "consolidated_prefix_max_chars": 80000,
        "consolidate_min_tail_messages": 1,
        "consolidate_max_rounds": 32,
        "tool_result_max_chars": 50000,
        "log_level": "INFO",
        "log_file": "",
        "stream_output": True,
        "web_search_provider": "auto",
        "tavily_api_key": "",
        "web_search_timeout": 10,
        "mcp_servers": {},
        "server": {
            "enabled": False,
            "transport": "qq",
            "remote_safe_mode": True,
            "max_reply_images": 5,
            "tool_event_mode": "start_and_finish",
        },
        "transports": {
            "qq": {
                "enabled": False,
                "app_id": "",
                "secret": "",
                "allowed_users": [],
                "sandbox": True,
            }
        },
    }


def _merge_defaults(defaults: dict, raw: dict) -> dict:
    """递归补齐缺失配置键，保留用户已有值和额外自定义键。"""
    merged: dict = {}
    for key, default_value in defaults.items():
        if key not in raw:
            merged[key] = default_value
            continue
        raw_value = raw[key]
        if isinstance(default_value, dict) and isinstance(raw_value, dict):
            merged[key] = _merge_defaults(default_value, raw_value)
        else:
            merged[key] = raw_value
    for key, raw_value in raw.items():
        if key not in merged:
            merged[key] = raw_value
    return merged


def ensure_config_file(path: Path) -> None:
    """
    确保指定路径下的配置文件存在。
    如果配置文件不存在，则创建包含默认配置的文件。
    
    参数:
        path: 配置文件的路径（Path对象）
    """
    if path.exists():
        # 如果文件已存在，则无需操作
        return
    # 如果上级目录不存在，递归创建
    # path.parent 是 path的父目录
    # parents=True 表示创建父目录
    # exist_ok=True 表示如果目录已存在，则不创建
    path.parent.mkdir(parents=True, exist_ok=True)
    # 写入默认配置到config文件
    with open(path, "w", encoding="utf-8") as f:
        # indent=2 表示缩进2个空格
        json.dump(default_config_data(), f, indent=2, ensure_ascii=False)
        f.write("\n")


def load_and_sync_config_keys(path: Path) -> dict:
    """
    读取磁盘上的 config.json。
    若缺少 default_config_data() 中声明的任一键，则用默认值补全并写回文件
    （用户已有键的值不会被覆盖）；返回合并后的字典。
    """
    with open(path, encoding="utf-8") as f:
        raw = json.load(f)
    if not isinstance(raw, dict):
        raise RuntimeError("config.json 根对象必须是 JSON 对象")
    defaults = default_config_data()
    merged = _merge_defaults(defaults, raw)
    if merged == raw:
        return raw
    with open(path, "w", encoding="utf-8") as f:
        json.dump(merged, f, indent=2, ensure_ascii=False)
        f.write("\n")
    return merged


def credentials_configured(path: Path) -> bool:
    """检查当前模型档案的 model_id 与 api_key 是否均已配置。"""
    data = load_and_sync_config_keys(path)
    try:
        _, _, model_id, api_key, _ = _resolve_active_model_profile(data)
    except RuntimeError as exc:
        log.info("model profile incomplete: %s", exc)
        return False
    log.info("model_id: %s, api_key: %s", model_id, api_key)
    return bool(model_id and api_key)


def save_config_dict(path: Path, data: dict) -> None:
    """将完整配置字典写回 config.json（indent=2、UTF-8、末尾换行）。"""
    if not isinstance(data, dict):
        raise RuntimeError("config 根对象必须是 JSON 对象")
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")


@dataclass(frozen=True)
class Settings:
    workdir: Path
    state_dir: Path
    active_model: str
    models: dict
    model_id: str
    api_key: str
    base_url: str | None
    token_threshold: int
    max_tokens: int
    keep_recent: int
    min_replace_len: int
    summarize_max_chars: int
    summarize_tail_messages: int
    consolidated_prefix_max_chars: int
    consolidate_min_tail_messages: int
    consolidate_max_rounds: int
    tool_result_max_chars: int
    log_level: str
    log_file: Path | None
    stream_output: bool
    web_search_provider: str
    tavily_api_key: str
    web_search_timeout: int
    mcp_servers: dict
    api_type: str
    server: dict
    transports: dict


def _normalize_base_url(raw: object) -> str | None:
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return None
    return str(raw).strip()


def _resolve_active_model_profile(data: dict) -> tuple[str, str, str, str, str | None]:
    models = data.get("models")
    if not isinstance(models, dict) or not models:
        raise RuntimeError("config.json 中的 models 必须是非空对象")

    active_model = str(data.get("active_model") or "").strip()
    if not active_model:
        raise RuntimeError("config.json 中的 active_model 不能为空")
    if active_model not in models:
        raise RuntimeError(f"config.json 中的 active_model 不存在: {active_model}")

    profile = models[active_model]
    if not isinstance(profile, dict):
        raise RuntimeError(f"模型档案 {active_model} 必须是 JSON 对象")

    api_type = str(profile.get("api_type") or "").strip().lower()
    if api_type not in ("anthropic", "openai"):
        raise RuntimeError(f"不支持的 api_type: {api_type}（仅支持 anthropic / openai）")

    model_id = str(profile.get("model_id") or "").strip()
    if not model_id:
        raise RuntimeError(f"模型档案 {active_model} 中的 model_id 不能为空")

    api_key = str(profile.get("api_key") or "").strip()
    if not api_key:
        raise RuntimeError(f"模型档案 {active_model} 中的 api_key 不能为空")

    base_url = _normalize_base_url(profile.get("base_url"))
    return active_model, api_type, model_id, api_key, base_url


def load_settings(config_path: Path | None = None) -> Settings:
    # 确定配置文件路径
    path = resolve_config_path() if config_path is None else Path(config_path).resolve()
    if not path.is_file():
        # 如果文件不存在，抛出异常
        raise RuntimeError(f"未找到配置文件: {path}（请先运行 mybot 以自动生成，或手动创建）")

    # 读取配置；缺少的键按 default_config_data() 补全并写回磁盘
    # data 是合并后的配置
    data = load_and_sync_config_keys(path)

    active_model, api_type, model_id, api_key, base_url = _resolve_active_model_profile(data)
    models = data.get("models") if isinstance(data.get("models"), dict) else {}

    # 处理 workdir，空则当前目录
    workdir_raw = data.get("workdir")
    if workdir_raw is None or (isinstance(workdir_raw, str) and not str(workdir_raw).strip()):
        workdir = default_workdir()
    else:
        # 如果 workdir_raw 不为空，则将 workdir_raw 转换为 Path 对象
        # expanduser() 将 ~ 转换为当前用户的主目录
        # resolve() 将路径解析为绝对路径
        # 使用 expanduser() 是为了支持像 "~/myfolder" 这样的路径写法，它会自动把 ~ 展开为当前用户的主目录
        workdir = Path(str(workdir_raw).strip()).expanduser().resolve()

    state_dir_raw = data.get("state_dir")
    if state_dir_raw is None or (isinstance(state_dir_raw, str) and not str(state_dir_raw).strip()):
        project_state_dir = default_project_state_dir(workdir)
    else:
        project_state_dir = Path(str(state_dir_raw).strip()).expanduser().resolve()

    # 读取各项整型配置
    token_threshold = int(data["token_threshold"])
    max_tokens = max(1, int(data.get("max_tokens", 32768)))
    keep_recent = int(data["keep_recent"])
    min_replace_len = int(data["min_replace_len"])
    summarize_max_chars = int(data["summarize_max_chars"])
    summarize_tail_messages = max(0, int(data["summarize_tail_messages"]))
    consolidated_prefix_max_chars = max(
        4096, int(data.get("consolidated_prefix_max_chars", 80000))
    )
    consolidate_min_tail_messages = max(
        1, int(data.get("consolidate_min_tail_messages", 1))
    )
    consolidate_max_rounds = max(1, int(data.get("consolidate_max_rounds", 32)))
    tool_result_max_chars = max(1024, int(data.get("tool_result_max_chars", 50000)))

    # 读取日志级别，默认为 INFO
    log_level_raw = data.get("log_level")
    if log_level_raw is None or (isinstance(log_level_raw, str) and not log_level_raw.strip()):
        log_level = "INFO"
    else:
        log_level = str(log_level_raw).strip()

    # 日志文件：null → 仅控制台；"" → state_dir/log/YYYY-MM-DD.log；其它为自定义路径
    log_file_raw = data.get("log_file")
    if log_file_raw is None:
        # 如果 log_file_raw 为空，则 log_file_path 为 None
        log_file_path: Path | None = None
    elif isinstance(log_file_raw, str) and not log_file_raw.strip():
        # 如果 log_file_raw 为空字符串，则 log_file_path 为 state_dir/log/YYYY-MM-DD.log
        log_file_path = (project_state_dir / LOG_DIRNAME / f"{date.today().isoformat()}.log").resolve()
    else:
        # 如果 log_file_raw 为自定义路径，则 log_file_path 为自定义路径
        log_file_path = Path(str(log_file_raw).strip()).expanduser().resolve()

    stream_raw = data.get("stream_output", True)
    if isinstance(stream_raw, bool):
        stream_output = stream_raw
    elif isinstance(stream_raw, str):
        stream_output = stream_raw.strip().lower() in ("1", "true", "yes", "on")
    else:
        stream_output = bool(stream_raw)

    web_search_provider = str(data.get("web_search_provider") or "auto").strip().lower()
    if web_search_provider not in ("auto", "tavily", "ddgs"):
        raise RuntimeError(
            f"不支持的 web_search_provider: {web_search_provider}（仅支持 auto / tavily / ddgs）"
        )
    tavily_api_key = str(data.get("tavily_api_key") or "").strip()
    web_search_timeout = max(1, int(data.get("web_search_timeout", 10)))

    mcp_servers_raw = data.get("mcp_servers")
    mcp_servers: dict = mcp_servers_raw if isinstance(mcp_servers_raw, dict) else {}

    server_raw = data.get("server")
    server: dict = server_raw if isinstance(server_raw, dict) else {}
    transports_raw = data.get("transports")
    transports: dict = transports_raw if isinstance(transports_raw, dict) else {}

    # 返回 Settings 对象
    return Settings(
        workdir=workdir,
        state_dir=project_state_dir,
        active_model=active_model,
        models=models,
        model_id=model_id,
        api_key=api_key,
        base_url=base_url,
        token_threshold=token_threshold,
        max_tokens=max_tokens,
        keep_recent=keep_recent,
        min_replace_len=min_replace_len,
        summarize_max_chars=summarize_max_chars,
        summarize_tail_messages=summarize_tail_messages,
        consolidated_prefix_max_chars=consolidated_prefix_max_chars,
        consolidate_min_tail_messages=consolidate_min_tail_messages,
        consolidate_max_rounds=consolidate_max_rounds,
        tool_result_max_chars=tool_result_max_chars,
        log_level=log_level,
        log_file=log_file_path,
        stream_output=stream_output,
        web_search_provider=web_search_provider,
        tavily_api_key=tavily_api_key,
        web_search_timeout=web_search_timeout,
        mcp_servers=mcp_servers,
        api_type=api_type,
        server=server,
        transports=transports,
    )
