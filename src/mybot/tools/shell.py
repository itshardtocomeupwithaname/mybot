import subprocess
from pathlib import Path


def run_bash(command: str, workdir: Path) -> str:
    dangerous = ["rm -rf /", "sudo", "shutdown", "reboot", "> /dev/"]
    if any(d in command for d in dangerous):
        return "Error: Dangerous command blocked"
    try:
        # Windows 默认 locale 常为 GBK；curl 等常输出 UTF‑8（含符号/emoji），必须显式 UTF‑8，否则解码线程抛 UnicodeDecodeError
        r = subprocess.run(
            command,
            shell=True,
            cwd=workdir,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
        out = (r.stdout + r.stderr).strip()
        # 如果 out 为空，则返回 "(no output)"
        # 如果 out 不为空，则返回 out 的前 50000 个字符
        return out[:50000] if out else "(no output)"
    except subprocess.TimeoutExpired:
        return "Error: Timeout (120s)"
