from __future__ import annotations

import importlib.util
import json
import platform
import socket
import sys
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from mybot.app.config import default_project_state_dir, default_workdir, load_and_sync_config_keys


@dataclass(frozen=True)
class DoctorCheck:
    status: str
    name: str
    detail: str


@dataclass(frozen=True)
class DoctorReport:
    checks: list[DoctorCheck]

    @property
    def ok(self) -> bool:
        return not any(check.status == "FAIL" for check in self.checks)


def _check(status: str, name: str, detail: str) -> DoctorCheck:
    return DoctorCheck(status=status, name=name, detail=detail)


def run_doctor(config_path: Path, *, timeout: float = 3.0) -> DoctorReport:
    checks: list[DoctorCheck] = []
    path = Path(config_path).expanduser().resolve()
    checks.append(_check("OK" if path.is_file() else "FAIL", "config.path", str(path)))
    if not path.is_file():
        return DoctorReport(checks)

    try:
        data = load_and_sync_config_keys(path)
    except (OSError, json.JSONDecodeError, RuntimeError) as exc:
        checks.append(_check("FAIL", "config.load", str(exc)))
        return DoctorReport(checks)
    checks.append(_check("OK", "config.load", "loaded"))

    models = data.get("models") if isinstance(data.get("models"), dict) else {}
    active_model = str(data.get("active_model") or "").strip()
    checks.append(_check("OK" if models else "FAIL", "models", f"{len(models)} configured" if models else "missing"))
    checks.append(_check("OK" if active_model else "FAIL", "active_model", active_model or "missing"))
    profile = models.get(active_model) if isinstance(models.get(active_model), dict) else {}
    if active_model and not profile:
        checks.append(_check("FAIL", "active_profile", "missing"))

    api_type = str(profile.get("api_type") or "").strip().lower()
    checks.append(
        _check(
            "OK" if api_type in {"anthropic", "openai"} else "FAIL",
            "api_type",
            api_type or "(empty)",
        )
    )
    model_id = str(profile.get("model_id") or "").strip()
    checks.append(_check("OK" if model_id else "FAIL", "model_id", "configured" if model_id else "missing"))
    api_key = str(profile.get("api_key") or "").strip()
    checks.append(_check("OK" if api_key else "FAIL", "api_key", "configured" if api_key else "missing"))

    base_url = profile.get("base_url")
    endpoint = _endpoint_for(api_type, base_url)
    if endpoint is None:
        checks.append(_check("WARN", "endpoint", "no endpoint resolved"))
    else:
        ok, detail = _tcp_check(endpoint[0], endpoint[1], timeout=timeout)
        checks.append(_check("OK" if ok else "FAIL", "endpoint", f"{endpoint[0]}:{endpoint[1]} {detail}"))

    workdir_raw = data.get("workdir")
    if workdir_raw is None or (isinstance(workdir_raw, str) and not workdir_raw.strip()):
        workdir = default_workdir()
    else:
        workdir = Path(str(workdir_raw)).expanduser().resolve()
    try:
        workdir.mkdir(parents=True, exist_ok=True)
        probe = workdir / ".mybot_doctor_write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        checks.append(_check("OK", "workdir", f"writable: {workdir}"))
    except OSError as exc:
        checks.append(_check("FAIL", "workdir", f"not writable: {workdir} ({exc})"))

    state_dir_raw = data.get("state_dir")
    if state_dir_raw is None or (isinstance(state_dir_raw, str) and not state_dir_raw.strip()):
        project_state_dir = default_project_state_dir(workdir)
    else:
        project_state_dir = Path(str(state_dir_raw)).expanduser().resolve()
    try:
        project_state_dir.mkdir(parents=True, exist_ok=True)
        probe = project_state_dir / ".mybot_doctor_write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        checks.append(_check("OK", "state_dir", f"writable: {project_state_dir}"))
    except OSError as exc:
        checks.append(_check("FAIL", "state_dir", f"not writable: {project_state_dir} ({exc})"))

    server = data.get("server") if isinstance(data.get("server"), dict) else {}
    checks.append(_check("OK" if server.get("transport") == "qq" else "WARN", "server.transport", str(server.get("transport") or "(empty)")))
    checks.append(_check("OK" if server.get("tool_event_mode") else "WARN", "server.tool_event_mode", str(server.get("tool_event_mode") or "(empty)")))

    qq = {}
    transports = data.get("transports") if isinstance(data.get("transports"), dict) else {}
    if isinstance(transports.get("qq"), dict):
        qq = transports["qq"]
    if server.get("enabled") or qq.get("enabled"):
        for key in ("app_id", "secret"):
            value = str(qq.get(key) or "").strip()
            checks.append(_check("OK" if value else "FAIL", f"qq.{key}", "configured" if value else "missing"))
        allowed = qq.get("allowed_users")
        ok_allowed = isinstance(allowed, list) and bool([x for x in allowed if str(x).strip()])
        if ok_allowed:
            checks.append(_check("OK", "qq.allowed_users", str(len(allowed))))
        elif isinstance(allowed, list):
            checks.append(_check("WARN", "qq.allowed_users", "0 (openid discovery mode)"))
        else:
            checks.append(_check("FAIL", "qq.allowed_users", "not a list"))

    checks.extend(_dependency_checks())
    checks.append(_check("OK", "python", f"{platform.python_version()} ({sys.executable})"))
    return DoctorReport(checks)


def format_doctor_report(report: DoctorReport) -> str:
    width = max((len(check.name) for check in report.checks), default=0)
    lines = ["mybot doctor", ""]
    for check in report.checks:
        lines.append(f"[{check.status}] {check.name.ljust(width)}  {check.detail}")
    return "\n".join(lines)


def _endpoint_for(api_type: str, base_url: object) -> tuple[str, int] | None:
    raw = str(base_url).strip() if base_url is not None else ""
    if raw:
        parsed = urlparse(raw)
        if not parsed.scheme:
            parsed = urlparse("https://" + raw)
        if parsed.hostname:
            port = parsed.port or (443 if parsed.scheme == "https" else 80)
            return parsed.hostname, port
        return None
    if api_type == "openai":
        return "api.openai.com", 443
    if api_type == "anthropic":
        return "api.anthropic.com", 443
    return None


def _tcp_check(host: str, port: int, *, timeout: float) -> tuple[bool, str]:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True, "reachable"
    except OSError as exc:
        return False, str(exc)


def _dependency_checks() -> list[DoctorCheck]:
    modules = ["openai", "anthropic", "botpy", "pyautogui", "pyperclip"]
    if platform.system().lower() == "windows":
        modules.append("win32gui")
    checks: list[DoctorCheck] = []
    for module in modules:
        ok = importlib.util.find_spec(module) is not None
        checks.append(_check("OK" if ok else "WARN", f"dep.{module}", "installed" if ok else "not importable"))
    return checks
