import json
import logging
from datetime import date, datetime
from pathlib import Path
from typing import Any


_TOOL_LOG_PREVIEW_CHARS = 1000
_tool_audit_jsonl_path: Path | None = None


def _resolve_level(level: int | str | None) -> int:
    """
    解析日志等级（保留给调用方或其它用途）。
    None 默认 WARNING。
    """
    if level is None:
        return logging.WARNING
    if isinstance(level, int):
        return level
    return getattr(logging, str(level).upper(), logging.WARNING)


def setup_logging(
    level: int | str | None = None,
    *,
    log_file: Path | None = None,
) -> None:
    """
    初始化日志系统（仅首次）。
    - 控制台：固定 WARNING 及以上
    - 日志文件（若已指定）：INFO 及以上
    - tool 审计日志：若启用文件日志，则额外写入 JSONL 事件文件
    """
    global _tool_audit_jsonl_path

    root = logging.getLogger()
    if root.handlers:
        return

    root.setLevel(logging.DEBUG)

    console_fmt = logging.Formatter(
        "%(asctime)s %(levelname)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    ch = logging.StreamHandler()
    ch.setLevel(logging.WARNING)
    ch.setFormatter(console_fmt)
    root.addHandler(ch)

    if log_file is not None:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        file_fmt = logging.Formatter(
            "%(asctime)s %(levelname)s %(name)s %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        fh = logging.FileHandler(log_file, encoding="utf-8")
        fh.setLevel(logging.INFO)
        fh.setFormatter(file_fmt)
        root.addHandler(fh)
        _tool_audit_jsonl_path = (
            log_file.parent / f"tool-events-{date.today().isoformat()}.jsonl"
        )


def log_tool_event(
    *,
    logger: logging.Logger,
    session_key: str | None,
    agent_scope: str,
    tool_name: str,
    tool_use_id: str | None,
    tool_input: Any,
    status: str,
    duration_ms: int,
    result: Any,
    error_message: str | None = None,
    returned_length: int | None = None,
) -> None:
    """
    统一记录 tool 调用日志：
    - 主日志：一条人类可读的摘要文本
    - JSONL：一条结构化审计事件
    """
    try:
        input_json = _jsonable(tool_input)
        result_text = "" if result is None else str(result)
        result_length = len(result_text)
        result_preview = _truncate(result_text, _TOOL_LOG_PREVIEW_CHARS)
        result_truncated = len(result_preview) < result_length
        input_preview = _truncate(
            json.dumps(input_json, ensure_ascii=False, sort_keys=True),
            _TOOL_LOG_PREVIEW_CHARS,
        )

        event = {
            "timestamp": datetime.now().astimezone().isoformat(timespec="seconds"),
            "session_key": session_key,
            "agent_scope": agent_scope,
            "tool_name": tool_name,
            "tool_use_id": tool_use_id,
            "input": input_json,
            "status": status,
            "duration_ms": duration_ms,
            "result_preview": result_preview,
            "result_length": result_length,
            "result_truncated": result_truncated,
            "returned_length": returned_length,
            "error_message": error_message,
        }

        logger.info(
            "[Tool Call] "
            "scope=%s session=%s tool=%s tool_use_id=%s status=%s duration_ms=%s "
            "input_preview=%s result_len=%s returned_len=%s result_preview=%s error=%s",
            agent_scope,
            session_key or "-",
            tool_name,
            tool_use_id or "-",
            status,
            duration_ms,
            input_preview,
            result_length,
            returned_length if returned_length is not None else result_length,
            result_preview,
            error_message or "-",
        )
        _write_tool_audit_event(event)
    except Exception as e:
        logger.warning("tool audit logging failed: %s", e)


def _write_tool_audit_event(event: dict[str, Any]) -> None:
    if _tool_audit_jsonl_path is None:
        return
    try:
        _tool_audit_jsonl_path.parent.mkdir(parents=True, exist_ok=True)
        with _tool_audit_jsonl_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")
    except Exception:
        # 审计日志失败不能影响主流程
        return


def _jsonable(value: Any) -> Any:
    try:
        json.dumps(value, ensure_ascii=False)
        return value
    except TypeError:
        if isinstance(value, dict):
            return {
                str(k): _jsonable(v)
                for k, v in value.items()
            }
        if isinstance(value, (list, tuple)):
            return [_jsonable(item) for item in value]
        return str(value)


def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[:limit]
