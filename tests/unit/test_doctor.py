from __future__ import annotations

import json
from pathlib import Path

from mybot.app import config
from mybot.app import doctor


def test_doctor_reports_missing_config(tmp_path: Path):
    report = doctor.run_doctor(tmp_path / "missing.json")

    assert report.ok is False
    assert report.checks[0].status == "FAIL"
    assert report.checks[0].name == "config.path"


def test_doctor_reports_config_and_uses_tcp_checker(tmp_path: Path, monkeypatch):
    cfg = tmp_path / "config.json"
    cfg.write_text(
        json.dumps(
            {
                **config.default_config_data(),
                "active_model": "gpt",
                "models": {
                    "gpt": {
                        "api_type": "openai",
                        "model_id": "m",
                        "api_key": "super-secret-token",
                        "base_url": "http://127.0.0.1:9999/v1",
                    }
                },
                "workdir": str(tmp_path / "workdir"),
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(doctor, "_tcp_check", lambda host, port, timeout: (True, "reachable"))

    report = doctor.run_doctor(cfg)
    text = doctor.format_doctor_report(report)

    assert report.ok is True
    assert "api_type" in text
    assert "127.0.0.1:9999 reachable" in text
    assert "api_key" in text
    assert "super-secret-token" not in text
