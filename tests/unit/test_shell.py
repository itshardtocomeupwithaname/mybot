import subprocess
import json
from pathlib import Path

from mybot.tools.bg_registry import load_registry
from mybot.tools.command_risk import assess_command_risk
from mybot.tools.shell import run_bash


def test_assess_command_risk_flags_linux_delete():
    risk = assess_command_risk("sudo rm -rf /tmp/demo", platform="posix")

    assert risk.action == "ask"
    assert "delete" in risk.categories
    assert "privilege" in risk.categories


def test_assess_command_risk_denies_disk_commands():
    risk = assess_command_risk("mkfs.ext4 /dev/sda", platform="posix")

    assert risk.action == "deny"
    assert risk.categories == ["disk"]


def test_run_bash_returns_authorization_payload(tmp_workdir):
    payload = json.loads(run_bash("sudo rm -rf /tmp/demo", tmp_workdir))

    assert payload["kind"] == "bash.authorization_required"
    assert payload["action"] == "ask"
    assert "delete" in payload["categories"]


def test_run_bash_returns_blocked_payload(tmp_workdir):
    payload = json.loads(run_bash("mkfs.ext4 /dev/sda", tmp_workdir))

    assert payload["kind"] == "bash.blocked"
    assert payload["action"] == "deny"
    assert payload["categories"] == ["disk"]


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


def test_run_bash_approval_override_executes_asked_command(monkeypatch, tmp_workdir):
    monkeypatch.setattr("mybot.tools.shell._run_foreground", lambda command, workdir: f"ran {command} in {workdir}")

    result = run_bash("sudo rm -rf /tmp/demo", tmp_workdir, approval_override=True)

    assert result.startswith("ran sudo rm -rf /tmp/demo")
