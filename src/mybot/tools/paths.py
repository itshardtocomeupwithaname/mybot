"""将模型传入的相对路径解析为 workdir 内的绝对路径，并禁止跳出沙箱（路径穿越）。"""

from pathlib import Path


def safe_path(relative: str, workdir: Path) -> Path:
    """
    把相对路径拼到 workdir 下并解析为绝对路径。

    若解析结果不在 workdir 之内（例如 relative 含 .. 或绝对路径指到外面），
    则抛出 ValueError，避免工具读写 agent 工作区以外的文件。
    """
    path = (workdir / relative).resolve()
    if not path.is_relative_to(workdir):
        raise ValueError(f"Path escapes workspace: {relative}")
    return path
