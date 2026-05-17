import subprocess
import sys
import os
import signal
import uuid
import json
import time
from pathlib import Path

from mybot.tools.bg_registry import BgRecord, logs_dir, now_iso, save_record
from mybot.tools.command_risk import assess_command_risk


def run_bash(
    command: str,
    workdir: Path,
    background: bool = False,
    name: str | None = None,
    state_dir: Path | None = None,
    approval_override: bool = False,
) -> str:
    if not approval_override:
        risk = assess_command_risk(command)
        if risk.action == "ask":
            return _bash_payload(
                kind="bash.authorization_required",
                command=command,
                action=risk.action,
                categories=risk.categories,
                reasons=risk.reasons,
                background=background,
                name=name,
            )
        if risk.action == "deny":
            return _bash_payload(
                kind="bash.blocked",
                command=command,
                action=risk.action,
                categories=risk.categories,
                reasons=risk.reasons,
                background=background,
                name=name,
            )
    if background:
        return _run_background(command, workdir, state_dir=state_dir or workdir, name=name)
    return _run_foreground(command, workdir)


def _bash_payload(
    *,
    kind: str,
    command: str,
    action: str,
    categories: list[str],
    reasons: list[str],
    background: bool,
    name: str | None,
) -> str:
    return json.dumps(
        {
            "kind": kind,
            "command": command,
            "action": action,
            "categories": categories,
            "reasons": reasons,
            "background": background,
            "name": name,
            "created_at": time.time(),
        },
        ensure_ascii=False,
    )


def _run_foreground(command: str, workdir: Path) -> str:
    try:
        popen_kwargs = dict(
            shell=True,
            cwd=workdir,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if sys.platform != "win32":
            popen_kwargs["start_new_session"] = True

        proc = subprocess.Popen(command, **popen_kwargs)
        stdout, stderr = proc.communicate(timeout=60)
        out = (stdout + stderr).strip()
        return out[:50000] if out else "(no output)"
    except subprocess.TimeoutExpired:
        try:
            if "proc" in locals() and proc.poll() is None:
                if sys.platform == "win32":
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
                    try:
                        os.killpg(proc.pid, signal.SIGTERM)
                        try:
                            proc.wait(timeout=2)
                        except subprocess.TimeoutExpired:
                            os.killpg(proc.pid, signal.SIGKILL)
                    except Exception:
                        try:
                            proc.kill()
                        except Exception:
                            pass
                try:
                    proc.communicate(timeout=1)
                except Exception:
                    pass
        finally:
            return "Error: Timeout (60s)"


def _run_background(command: str, workdir: Path, state_dir: Path, name: str | None = None) -> str:
    try:
        log_dir = logs_dir(state_dir)
        stamp = _bg_stamp()
        log_path = log_dir / f"bg_{stamp}.log"
        log_dir.mkdir(parents=True, exist_ok=True)

        log_file = open(log_path, "a", encoding="utf-8", errors="replace")
        log_file.write(f"\n=== background started at {now_iso()} ===\n")
        log_file.write(f"command: {command}\n")
        log_file.write(f"cwd: {workdir}\n\n")
        log_file.flush()

        popen_kwargs: dict = {
            "cwd": workdir,
            "shell": True,
            "stdin": subprocess.DEVNULL,
            "stdout": log_file,
            "stderr": subprocess.STDOUT,
        }

        if sys.platform == "win32":
            popen_kwargs["creationflags"] = (
                getattr(subprocess, "DETACHED_PROCESS", 0)
                | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            )
        else:
            popen_kwargs["start_new_session"] = True

        proc = subprocess.Popen(command, **popen_kwargs)
        pid = proc.pid

        # Close our handle; the child process inherits the fd
        # so logs will keep flowing even after we close.
        log_file.close()

        record_name = (name or "").strip() or command.strip().split()[0][:60]
        record = BgRecord(
            pid=pid,
            command=command,
            log_path=str(log_path),
            started_at=now_iso(),
            name=record_name,
        )
        save_record(state_dir, record, workdir=workdir)

        lines = [
            "Background process started.",
            f"pid: {pid}",
            f"name: {record_name}",
            f"log: {log_path}",
        ]
        return "\n".join(lines)
    except Exception as e:
        return f"Error: {e}"


def _bg_stamp() -> str:
    from datetime import datetime
    return f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
