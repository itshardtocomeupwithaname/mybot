import logging
from pathlib import Path

# 控制台只显示 WARNING 及以上；文件记录所有可达的日志（DEBUG 起）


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
    初始化日志系统（仅首次）：
    - 控制台：固定 WARNING 及以上
    - 日志文件（若已指定）：DEBUG 及以上，与 config 中的 log_level 无关，保证尽量完整落盘
    """
    root = logging.getLogger()
    if root.handlers:
        return

    # 根级别取最宽，否则低级别记录在到达 handler 前会被丢掉
    root.setLevel(logging.DEBUG)


    # 设置控制台日志格式：包括时间、日志级别和消息内容
    console_fmt = logging.Formatter(
        "%(asctime)s %(levelname)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    # 创建控制台日志处理器（StreamHandler）
    ch = logging.StreamHandler()
    # 仅显示 WARNING 及以上级别的日志到控制台
    ch.setLevel(logging.WARNING)
    # 应用日志格式到控制台处理器
    ch.setFormatter(console_fmt)
    # 将控制台处理器添加到根日志对象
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
