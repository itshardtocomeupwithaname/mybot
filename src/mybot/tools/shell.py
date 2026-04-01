import subprocess
import sys
import os
import signal
from pathlib import Path


def run_bash(command: str, workdir: Path) -> str:
    # 定义危险命令列表，阻止高危命令执行
    dangerous = ["rm -rf /", "sudo", "shutdown", "reboot", "> /dev/"]
    if any(d in command for d in dangerous):
        return "Error: Dangerous command blocked"  # 若包含危险命令，立即返回错误
    try:
        # Windows 默认 locale 常为 GBK，curl 等程序常输出 UTF-8（有符号/emoji），因此需显式指定 UTF-8，
        # 否则解码线程可能会抛出 UnicodeDecodeError
        popen_kwargs = dict(
            shell=True,  # 以 shell 方式运行
            cwd=workdir,  # 指定工作目录
            stdout=subprocess.PIPE,  # 捕获标准输出
            stderr=subprocess.PIPE,  # 捕获标准错误
            text=True,  # 启用文本模式
            encoding="utf-8",  # 指定编码为 UTF-8
            errors="replace",  # 解码出错时替换无效字符
        )
        # 非 Windows 平台下，启动新进程组以便后续 killpg 操作
        if sys.platform != "win32":
            popen_kwargs["start_new_session"] = True

        # 启动子进程
        proc = subprocess.Popen(command, **popen_kwargs)
        # 等待子进程执行完成，最多 60 秒
        stdout, stderr = proc.communicate(timeout=60)
        out = (stdout + stderr).strip()
        # 如果输出为空，返回 "(no output)"，否则只返回最多 50000 字符
        return out[:50000] if out else "(no output)"
    except subprocess.TimeoutExpired:
        # 超时处理
        try:
            # 如果 proc 存在且进程仍在运行
            if "proc" in locals() and proc.poll() is None:
                if sys.platform == "win32":
                    # Windows 下使用 taskkill 强制杀死进程
                    try:
                        subprocess.run(
                            ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                            capture_output=True,
                            text=True,
                            encoding="utf-8",
                            errors="replace",
                            timeout=10,
                        )
                    except Exception:
                        pass
                else:
                    # 非 Windows 下，首先尝试使用 SIGTERM 正常终止进程组
                    try:
                        os.killpg(proc.pid, signal.SIGTERM)
                        try:
                            proc.wait(timeout=2)
                        except subprocess.TimeoutExpired:
                            # 若未终止，则强制 SIGKILL
                            os.killpg(proc.pid, signal.SIGKILL)
                    except Exception:
                        # killpg 若失败则直接 kill 单个进程
                        try:
                            proc.kill()
                        except Exception:
                            pass
                # 再次尝试获取残余输出
                try:
                    proc.communicate(timeout=1)
                except Exception:
                    pass
        finally:
            return "Error: Timeout (60s)"  # 返回超时错误信息
