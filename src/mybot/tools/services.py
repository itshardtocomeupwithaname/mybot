from __future__ import annotations

import ctypes
import json
import os
import signal
import subprocess
import sys
import time
import uuid
from collections import deque
from ctypes import wintypes
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from mybot.tools.paths import safe_path


DANGEROUS_SNIPPETS = ("rm -rf /", "sudo", "shutdown", "reboot", "> /dev/")
SERVICES_DIRNAME = "services"
LOGS_DIRNAME = "logs"
REGISTRY_FILENAME = "registry.json"
STARTUP_CONFIRM_SECONDS = 2.0
DEFAULT_LOG_TAIL_LINES = 100
MAX_LOG_TAIL_LINES = 500


if sys.platform == "win32":
    _PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    _PROCESS_TERMINATE = 0x0001
    _STILL_ACTIVE = 259

    _KERNEL32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _KERNEL32.OpenProcess.argtypes = (
        wintypes.DWORD,
        wintypes.BOOL,
        wintypes.DWORD,
    )
    _KERNEL32.OpenProcess.restype = wintypes.HANDLE
    _KERNEL32.GetExitCodeProcess.argtypes = (
        wintypes.HANDLE,
        ctypes.POINTER(wintypes.DWORD),
    )
    _KERNEL32.GetExitCodeProcess.restype = wintypes.BOOL
    _KERNEL32.TerminateProcess.argtypes = (wintypes.HANDLE, wintypes.UINT)
    _KERNEL32.TerminateProcess.restype = wintypes.BOOL
    _KERNEL32.CloseHandle.argtypes = (wintypes.HANDLE,)
    _KERNEL32.CloseHandle.restype = wintypes.BOOL


@dataclass
class ServiceRecord:
    service_id: str
    name: str
    command: str
    cwd: str
    pid: int
    log_path: str
    started_at: str
    status: str
    exit_code: int | None = None
    last_error: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ServiceRecord":
        return cls(
            service_id=str(data.get("service_id", "")),
            name=str(data.get("name", "")),
            command=str(data.get("command", "")),
            cwd=str(data.get("cwd", "")),
            pid=int(data.get("pid", 0)),
            log_path=str(data.get("log_path", "")),
            started_at=str(data.get("started_at", "")),
            status=str(data.get("status", "stopped")),
            exit_code=_coerce_optional_int(data.get("exit_code")),
            last_error=str(data.get("last_error", "")),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def start_service(
    command: str,
    workdir: Path,
    name: str | None = None,
    cwd: str | None = None,
) -> str:
    try:
        if not command.strip():
            return "Error: Command cannot be empty"
        if any(snippet in command for snippet in DANGEROUS_SNIPPETS):
            return "Error: Dangerous command blocked"

        target_cwd = _resolve_service_cwd(workdir, cwd)
        registry = _load_registry(workdir)

        service_id = _new_service_id()
        service_name = (name or "").strip() or _default_service_name(command, service_id)

        replaced = _stop_running_services_with_name(
            registry,
            service_name,
            exclude_service_id=None,
        )

        log_path = _logs_dir(workdir) / f"{service_id}.log"
        proc = _launch_background_process(command, target_cwd, log_path)

        record = ServiceRecord(
            service_id=service_id,
            name=service_name,
            command=command,
            cwd=str(target_cwd),
            pid=proc.pid,
            log_path=str(log_path),
            started_at=_now_iso(),
            status="running",
        )
        registry[service_id] = record
        _save_registry(workdir, registry)

        time.sleep(STARTUP_CONFIRM_SECONDS)
        exit_code = proc.poll()
        if exit_code is not None:
            record.status = "stopped"
            record.exit_code = exit_code
            record.last_error = f"Process exited during startup with exit code {exit_code}."
            registry[service_id] = record
            _save_registry(workdir, registry)
            return _format_service_start_failure(record, replaced)

        return _format_service_started(record, replaced)
    except Exception as e:
        return f"Error: {e}"


def service_status(
    workdir: Path,
    service_id: str | None = None,
    name: str | None = None,
) -> str:
    try:
        registry = _load_registry(workdir)
        records = list(registry.values())

        if service_id:
            target = registry.get(service_id)
            if target is None:
                return f"Error: Unknown service_id: {service_id}"
            refreshed = _refresh_service_record(target)
            registry[service_id] = refreshed
            _save_registry(workdir, registry)
            return _format_service_details(refreshed)

        if name:
            matches = [record for record in records if record.name == name]
            if not matches:
                return f"Error: No services found with name: {name}"
            refreshed = [_refresh_service_record(record) for record in matches]
            for record in refreshed:
                registry[record.service_id] = record
            _save_registry(workdir, registry)
            return _format_service_list(refreshed)

        refreshed = [_refresh_service_record(record) for record in records]
        for record in refreshed:
            registry[record.service_id] = record
        _save_registry(workdir, registry)
        return _format_service_list(refreshed)
    except Exception as e:
        return f"Error: {e}"


def service_logs(workdir: Path, service_id: str, tail: int | None = None) -> str:
    try:
        registry = _load_registry(workdir)
        record = registry.get(service_id)
        if record is None:
            return f"Error: Unknown service_id: {service_id}"

        lines = tail if tail is not None else DEFAULT_LOG_TAIL_LINES
        lines = max(1, min(lines, MAX_LOG_TAIL_LINES))

        log_path = Path(record.log_path)
        if not log_path.exists():
            return f"Error: Log file not found: {log_path}"

        body = _tail_file(log_path, lines)
        if not body:
            body = "(no log output)"

        return (
            f"service_id: {record.service_id}\n"
            f"name: {record.name}\n"
            f"log_path: {record.log_path}\n"
            f"tail_lines: {lines}\n"
            f"log:\n{body}"
        )
    except Exception as e:
        return f"Error: {e}"


def stop_service(workdir: Path, service_id: str) -> str:
    try:
        registry = _load_registry(workdir)
        record = registry.get(service_id)
        if record is None:
            return f"Error: Unknown service_id: {service_id}"

        record = _stop_record(record)
        registry[service_id] = record
        _save_registry(workdir, registry)

        if record.status == "running":
            return f"Error: Failed to stop service cleanly.\n{_format_service_details(record)}"
        return _format_service_stopped(record)
    except Exception as e:
        return f"Error: {e}"


def _resolve_service_cwd(workdir: Path, cwd: str | None) -> Path:
    return safe_path(cwd, workdir) if cwd else workdir.resolve()


def _stop_running_services_with_name(
    registry: dict[str, ServiceRecord],
    name: str,
    *,
    exclude_service_id: str | None,
) -> list[ServiceRecord]:
    stopped: list[ServiceRecord] = []
    for service_id, record in list(registry.items()):
        if record.name != name:
            continue
        if exclude_service_id and service_id == exclude_service_id:
            continue
        refreshed = _refresh_service_record(record)
        if refreshed.status != "running":
            registry[service_id] = refreshed
            continue
        stopped_record = _stop_record(refreshed)
        registry[service_id] = stopped_record
        stopped.append(stopped_record)
    return stopped


def _stop_record(record: ServiceRecord) -> ServiceRecord:
    record = _refresh_service_record(record)
    if record.status != "running":
        return record

    _terminate_process_tree(record.pid)
    deadline = time.time() + 5
    while time.time() < deadline:
        if not _process_is_running(record.pid):
            break
        time.sleep(0.2)

    record = _refresh_service_record(record)
    if record.status != "running":
        if not record.last_error:
            record.last_error = "Stopped by service manager."
    return record


def _launch_background_process(
    command: str,
    cwd: Path,
    log_path: Path,
) -> subprocess.Popen[str]:
    log_path.parent.mkdir(parents=True, exist_ok=True)

    with log_path.open("a", encoding="utf-8", errors="replace", buffering=1) as log_file:
        log_file.write(f"\n=== service started at {_now_iso()} ===\n")
        log_file.write(f"command: {command}\n")
        log_file.write(f"cwd: {cwd}\n\n")
        log_file.flush()

        popen_kwargs: dict[str, Any] = {
            "cwd": cwd,
            "stdin": subprocess.DEVNULL,
            "stdout": log_file,
            "stderr": subprocess.STDOUT,
        }

        if sys.platform == "win32":
            creationflags = 0
            for flag_name in ("DETACHED_PROCESS", "CREATE_NEW_PROCESS_GROUP"):
                creationflags |= getattr(subprocess, flag_name, 0)
            popen_kwargs["creationflags"] = creationflags
        else:
            popen_kwargs["start_new_session"] = True

        return subprocess.Popen(
            [sys.executable, "-u", "-c", _service_wrapper_code(), command, str(cwd)],
            **popen_kwargs,
        )


def _refresh_service_record(record: ServiceRecord) -> ServiceRecord:
    if record.status == "running" and not _process_is_running(record.pid):
        record.status = "stopped"
        if not record.last_error:
            record.last_error = "Process is no longer running."
    return record


def _process_is_running(pid: int) -> bool:
    if pid <= 0:
        return False

    if sys.platform == "win32":
        return _windows_process_is_running(pid)

    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _windows_process_is_running(pid: int) -> bool:
    handle = _KERNEL32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return False

    try:
        exit_code = wintypes.DWORD()
        ok = _KERNEL32.GetExitCodeProcess(handle, ctypes.byref(exit_code))
        if not ok:
            return False
        return exit_code.value == _STILL_ACTIVE
    finally:
        _KERNEL32.CloseHandle(handle)


def _terminate_process_tree(pid: int) -> None:
    if pid <= 0:
        return

    if sys.platform == "win32":
        try:
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=10,
                check=False,
            )
        except Exception:
            pass
        _terminate_windows_process(pid)
        return

    try:
        os.killpg(pid, signal.SIGTERM)
        time.sleep(0.5)
        if _process_is_running(pid):
            os.killpg(pid, signal.SIGKILL)
    except ProcessLookupError:
        return
    except Exception:
        try:
            os.kill(pid, signal.SIGKILL)
        except Exception:
            pass


def _terminate_windows_process(pid: int) -> None:
    handle = _KERNEL32.OpenProcess(
        _PROCESS_TERMINATE | _PROCESS_QUERY_LIMITED_INFORMATION,
        False,
        pid,
    )
    if not handle:
        return

    try:
        _KERNEL32.TerminateProcess(handle, 1)
    finally:
        _KERNEL32.CloseHandle(handle)


def _load_registry(workdir: Path) -> dict[str, ServiceRecord]:
    registry_path = _registry_path(workdir)
    if not registry_path.exists():
        return {}

    raw = json.loads(registry_path.read_text(encoding="utf-8"))
    services = raw.get("services", {})
    return {
        service_id: ServiceRecord.from_dict(record)
        for service_id, record in services.items()
    }


def _save_registry(workdir: Path, registry: dict[str, ServiceRecord]) -> None:
    registry_path = _registry_path(workdir)
    registry_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "services": {
            service_id: record.to_dict()
            for service_id, record in sorted(registry.items())
        }
    }
    temp_path = registry_path.with_suffix(".tmp")
    temp_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temp_path.replace(registry_path)


def _registry_path(workdir: Path) -> Path:
    return workdir / SERVICES_DIRNAME / REGISTRY_FILENAME


def _logs_dir(workdir: Path) -> Path:
    return workdir / SERVICES_DIRNAME / LOGS_DIRNAME


def _tail_file(path: Path, line_count: int) -> str:
    with path.open("r", encoding="utf-8", errors="replace") as f:
        tail = deque(f, maxlen=line_count)
    return "".join(tail).strip()


def _new_service_id() -> str:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    suffix = uuid.uuid4().hex[:8]
    return f"svc_{stamp}_{suffix}"


def _default_service_name(command: str, service_id: str) -> str:
    command = command.strip()
    if not command:
        return service_id
    return command.split()[0][:60]


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _service_wrapper_code() -> str:
    return """
import ctypes
import os
import subprocess
import sys

command = sys.argv[1]
cwd = sys.argv[2]

def _run_windows() -> int:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
    JobObjectExtendedLimitInformation = 9

    class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_longlong),
            ("PerJobUserTimeLimit", ctypes.c_longlong),
            ("LimitFlags", ctypes.c_uint32),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", ctypes.c_uint32),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", ctypes.c_uint32),
            ("SchedulingClass", ctypes.c_uint32),
        ]

    class IO_COUNTERS(ctypes.Structure):
        _fields_ = [
            ("ReadOperationCount", ctypes.c_ulonglong),
            ("WriteOperationCount", ctypes.c_ulonglong),
            ("OtherOperationCount", ctypes.c_ulonglong),
            ("ReadTransferCount", ctypes.c_ulonglong),
            ("WriteTransferCount", ctypes.c_ulonglong),
            ("OtherTransferCount", ctypes.c_ulonglong),
        ]

    class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
            ("IoInfo", IO_COUNTERS),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    kernel32.CreateJobObjectW.argtypes = (ctypes.c_void_p, ctypes.c_void_p)
    kernel32.CreateJobObjectW.restype = ctypes.c_void_p
    kernel32.SetInformationJobObject.argtypes = (
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_uint32,
    )
    kernel32.SetInformationJobObject.restype = ctypes.c_int
    kernel32.AssignProcessToJobObject.argtypes = (ctypes.c_void_p, ctypes.c_void_p)
    kernel32.AssignProcessToJobObject.restype = ctypes.c_int
    kernel32.CloseHandle.argtypes = (ctypes.c_void_p,)
    kernel32.CloseHandle.restype = ctypes.c_int

    job = kernel32.CreateJobObjectW(None, None)
    if not job:
        raise OSError("CreateJobObjectW failed")

    info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
    info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    ok = kernel32.SetInformationJobObject(
        job,
        JobObjectExtendedLimitInformation,
        ctypes.byref(info),
        ctypes.sizeof(info),
    )
    if not ok:
        kernel32.CloseHandle(job)
        raise OSError("SetInformationJobObject failed")

    proc = subprocess.Popen(
        command,
        shell=True,
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        stdout=sys.stdout,
        stderr=sys.stderr,
    )

    ok = kernel32.AssignProcessToJobObject(job, ctypes.c_void_p(proc._handle))
    if not ok:
        proc.kill()
        kernel32.CloseHandle(job)
        raise OSError("AssignProcessToJobObject failed")

    try:
        return proc.wait()
    finally:
        kernel32.CloseHandle(job)

def _run_posix() -> int:
    result = subprocess.run(
        command,
        shell=True,
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        stdout=sys.stdout,
        stderr=sys.stderr,
    )
    return result.returncode

if os.name == "nt":
    raise SystemExit(_run_windows())
raise SystemExit(_run_posix())
""".strip()


def _format_service_started(
    record: ServiceRecord,
    replaced: list[ServiceRecord] | None = None,
) -> str:
    header = "Service started."
    if replaced:
        header += f"\nreplaced_services: {len(replaced)}"
        header += "\nreplaced_ids: " + ", ".join(item.service_id for item in replaced)
    return f"{header}\n{_format_service_details(record)}"


def _format_service_start_failure(
    record: ServiceRecord,
    replaced: list[ServiceRecord] | None = None,
) -> str:
    tail = _tail_file(Path(record.log_path), 40)
    body = tail if tail else "(no log output)"
    prefix = "Error: Service failed to stay running."
    if replaced:
        prefix += f"\nreplaced_services: {len(replaced)}"
        prefix += "\nreplaced_ids: " + ", ".join(item.service_id for item in replaced)
    return f"{prefix}\n{_format_service_details(record)}\nlog_tail:\n{body}"


def _format_service_stopped(record: ServiceRecord) -> str:
    return f"Service stopped.\n{_format_service_details(record)}"


def _format_service_already_stopped(record: ServiceRecord) -> str:
    return f"Service is already stopped.\n{_format_service_details(record)}"


def _format_service_list(records: list[ServiceRecord]) -> str:
    if not records:
        return "No services found."
    ordered = sorted(records, key=lambda item: item.started_at, reverse=True)
    return f"services: {len(ordered)}\n\n" + "\n\n".join(
        _format_service_details(record) for record in ordered
    )


def _format_service_details(record: ServiceRecord) -> str:
    exit_code = record.exit_code if record.exit_code is not None else "(unknown)"
    last_error = record.last_error or "(none)"
    return (
        f"service_id: {record.service_id}\n"
        f"name: {record.name}\n"
        f"status: {record.status}\n"
        f"pid: {record.pid}\n"
        f"cwd: {record.cwd}\n"
        f"command: {record.command}\n"
        f"log_path: {record.log_path}\n"
        f"started_at: {record.started_at}\n"
        f"exit_code: {exit_code}\n"
        f"last_error: {last_error}"
    )


def _coerce_optional_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
