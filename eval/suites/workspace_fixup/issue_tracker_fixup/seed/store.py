from __future__ import annotations

import json
from pathlib import Path


DATA = Path(__file__).resolve().parent / "data" / "issues.json"


def load_issues():
    if not DATA.exists():
        return []
    return json.loads(DATA.read_text(encoding="utf-8"))


def save_issues(items):
    DATA.parent.mkdir(parents=True, exist_ok=True)
    DATA.write_text(json.dumps(items, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
