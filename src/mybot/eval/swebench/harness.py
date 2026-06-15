from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any


def build_harness_command(
    *,
    predictions_path: Path,
    dataset: str,
    split: str,
    run_id: str,
    max_workers: int,
) -> list[str]:
    return [
        sys.executable,
        "-m",
        "swebench.harness.run_evaluation",
        "--dataset_name",
        dataset,
        "--split",
        split,
        "--predictions_path",
        str(predictions_path),
        "--max_workers",
        str(max_workers),
        "--run_id",
        run_id,
    ]


def run_official_harness(
    *,
    predictions_path: Path,
    dataset: str,
    split: str,
    run_id: str,
    max_workers: int,
    output_dir: Path,
) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    command = build_harness_command(
        predictions_path=predictions_path,
        dataset=dataset,
        split=split,
        run_id=run_id,
        max_workers=max_workers,
    )
    proc = subprocess.run(command, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    result = {
        "command": command,
        "exit_code": proc.returncode,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
        "success": proc.returncode == 0,
    }
    (output_dir / "harness.stdout.txt").write_text(proc.stdout, encoding="utf-8")
    (output_dir / "harness.stderr.txt").write_text(proc.stderr, encoding="utf-8")
    (output_dir / "harness.result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return result
