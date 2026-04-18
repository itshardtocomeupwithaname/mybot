import subprocess

from mybot.tools.bg_registry import load_registry
from mybot.tools.shell import run_bash


def test_run_bash_blocks_dangerous_command(tmp_workdir):
    assert run_bash("sudo rm -rf /", tmp_workdir) == "Error: Dangerous command blocked"


def test_run_bash_runs_foreground_command(tmp_workdir):
    result = run_bash('python -c "print(123)"', tmp_workdir)

    assert "123" in result


def test_run_bash_background_records_process(tmp_workdir):
    result = run_bash('python -c "import time; time.sleep(1)"', tmp_workdir, background=True, name="sleepy")

    assert "Background process started." in result
    registry = load_registry(tmp_workdir)
    assert registry
    record = next(iter(registry.values()))
    assert record.name == "sleepy"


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
