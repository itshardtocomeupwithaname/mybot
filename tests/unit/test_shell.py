import subprocess
import json
from pathlib import Path

from mybot.tools.bg_registry import load_registry
from mybot.tools.shell import run_bash


def test_run_bash_blocks_dangerous_command(tmp_workdir):
    assert run_bash("sudo rm -rf /", tmp_workdir) == "Error: Dangerous command blocked"


def test_run_bash_runs_foreground_command(tmp_workdir):
    result = run_bash('python -c "print(123)"', tmp_workdir)

    assert "123" in result


def test_run_bash_background_records_process(tmp_workdir):
    state_dir = tmp_workdir / ".state"
    result = run_bash('python -c "import time; time.sleep(1)"', tmp_workdir, background=True, name="sleepy", state_dir=state_dir)

    assert "Background process started." in result
    registry = load_registry(state_dir, workdir=tmp_workdir)
    assert registry
    record = next(iter(registry.values()))
    assert record.name == "sleepy"
    assert (state_dir / "background" / "registry.json").exists()
    assert (state_dir / "background" / "logs").is_dir()


def test_load_registry_falls_back_to_legacy_workdir_services(tmp_workdir):
    state_dir = tmp_workdir / ".state"
    legacy = tmp_workdir / "services"
    legacy.mkdir(parents=True)
    (legacy / "registry.json").write_text(
        json.dumps(
            {
                "entries": {
                    "123": {
                        "pid": 123,
                        "command": "python -m http.server",
                        "log_path": str(tmp_workdir / "services" / "logs" / "x.log"),
                        "started_at": "2026-05-11T10:00:00+08:00",
                        "name": "demo",
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    registry = load_registry(state_dir, workdir=tmp_workdir)

    assert "123" in registry
    assert registry["123"].name == "demo"


def test_run_bash_timeout_returns_error(monkeypatch, tmp_workdir):
    class DummyProc:
        pid = 123

        def communicate(self, timeout):
            raise subprocess.TimeoutExpired("cmd", timeout)

        def poll(self):
            return None

    monkeypatch.setattr(subprocess, "Popen", lambda *args, **kwargs: DummyProc())
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: None)

    result = run_bash("python -c \"print(1)\"", tmp_workdir)

    assert result == "Error: Timeout (60s)"
