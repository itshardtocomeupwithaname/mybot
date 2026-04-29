from __future__ import annotations

import shutil
import subprocess
import sys


def test_python_module_help_shows_usage():
    proc = subprocess.run(
        [sys.executable, "-m", "mybot.cli", "--help"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )

    assert proc.returncode == 0
    assert "mybot" in proc.stdout.lower()
    assert "--config" in proc.stdout
    assert "serve" in proc.stdout
    assert "doctor" in proc.stdout


def test_python_module_serve_help_shows_usage():
    proc = subprocess.run(
        [sys.executable, "-m", "mybot.cli", "serve", "--help"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )

    assert proc.returncode == 0
    assert "serve" in proc.stdout.lower()
    assert "--config" in proc.stdout


def test_console_script_help_if_installed():
    script = shutil.which("mybot")
    if script is None:
        return

    proc = subprocess.run(
        [script, "--help"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )

    assert proc.returncode == 0
    assert "mybot" in proc.stdout.lower()
