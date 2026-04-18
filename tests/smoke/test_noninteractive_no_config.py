from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def test_noninteractive_start_without_config_exits_cleanly(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    env = os.environ.copy()
    env["USERPROFILE"] = str(home)
    env["HOME"] = str(home)

    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; sys.path.insert(0, 'src'); sys.stdin.isatty = lambda: False; import mybot.cli as cli; cli.main()",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        cwd=str(Path(__file__).resolve().parents[2]),
    )

    assert proc.returncode == 2
    assert "config.json" in proc.stdout
    assert "mybot init" in proc.stdout
    assert "Traceback" not in proc.stderr
