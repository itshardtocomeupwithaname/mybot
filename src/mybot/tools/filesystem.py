from pathlib import Path

from mybot.tools.paths import safe_path


def run_read(path: str, workdir: Path, limit: int | None = None) -> str:
    try:
        # 将相对路径拼到 workdir 下并解析为绝对路径，然后读取文件内容
        # splitlines() 将文件内容按行分割成列表
        lines = safe_path(path, workdir).read_text(encoding="utf-8").splitlines()
        if limit and limit < len(lines):
            # 如果 limit 不为空，且 limit 小于 lines 的长度，则截取 lines 的前 limit 条，并添加 "... (len(lines) - limit) more" 提示
            lines = lines[:limit] + [f"... ({len(lines) - limit} more)"]
        # 将 lines 列表中的元素用 "\n" 连接成字符串，并截取前 50000 个字符
        return "\n".join(lines)[:50000]
    except Exception as e:
        return f"Error: {e}"


def run_write(path: str, content: str, workdir: Path) -> str:
    try:
        fp = safe_path(path, workdir)
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(content, encoding="utf-8")
        return f"Wrote {len(content)} bytes"
    except Exception as e:
        return f"Error: {e}"


def run_edit(path: str, old_text: str, new_text: str, workdir: Path) -> str:
    try:
        fp = safe_path(path, workdir)
        content = fp.read_text(encoding="utf-8")
        if old_text not in content:
            return f"Error: Text not found in {path}"
        # replace(old_text, new_text, 1) 将 content 中的 old_text 替换为 new_text，只替换第一个出现的 old_text
        fp.write_text(content.replace(old_text, new_text, 1), encoding="utf-8")
        return f"Edited {path}"
    except Exception as e:
        return f"Error: {e}"
