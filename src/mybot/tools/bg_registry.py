"""极简后台进程注册表：仅记录 PID/命令/日志路径，不负责进程生命周期管理。"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

BG_DIRNAME = "services"
LOGS_DIRNAME = "logs"
REGISTRY_FILENAME = "registry.json"


@dataclass
class BgRecord:
    pid: int
    command: str
    log_path: str
    started_at: str
    name: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BgRecord:
        return cls(
            pid=int(data.get("pid", 0)),
            command=str(data.get("command", "")),
            log_path=str(data.get("log_path", "")),
            started_at=str(data.get("started_at", "")),
            name=str(data.get("name", "")),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _registry_path(workdir: Path) -> Path:
    return workdir / BG_DIRNAME / REGISTRY_FILENAME


def logs_dir(workdir: Path) -> Path:
    d = workdir / BG_DIRNAME / LOGS_DIRNAME
    d.mkdir(parents=True, exist_ok=True)
    return d


def load_registry(workdir: Path) -> dict[str, BgRecord]:
    rp = _registry_path(workdir)
    if not rp.exists():
        return {}
    try:
        raw = json.loads(rp.read_text(encoding="utf-8"))
        entries = raw.get("entries", {})
        return {k: BgRecord.from_dict(v) for k, v in entries.items()}
    except (json.JSONDecodeError, OSError):
        return {}


def save_registry(workdir: Path, registry: dict[str, BgRecord]) -> None:
    rp = _registry_path(workdir)
    rp.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "entries": {k: v.to_dict() for k, v in sorted(registry.items())}
    }
    tmp = rp.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(rp)


def save_record(workdir: Path, record: BgRecord) -> None:
    registry = load_registry(workdir)
    registry[str(record.pid)] = record
    save_registry(workdir, registry)


def remove_record(workdir: Path, pid: int) -> None:
    registry = load_registry(workdir)
    key = str(pid)
    if key in registry:
        del registry[key]
        save_registry(workdir, registry)


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")