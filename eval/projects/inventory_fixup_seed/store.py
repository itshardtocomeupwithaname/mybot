from __future__ import annotations

import json
from pathlib import Path

from models import make_item


DATA_FILE = Path(__file__).resolve().parent / "data" / "items.json"


def load_items() -> list[dict]:
    if not DATA_FILE.exists():
        return []
    return json.loads(DATA_FILE.read_text(encoding="utf-8"))


def save_items(items: list[dict]) -> None:
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    DATA_FILE.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


def create_item(name: str, quantity: int) -> dict:
    items = load_items()
    next_id = max((item["id"] for item in items), default=0) + 1
    item = make_item(next_id, name, quantity)
    items.append(item)
    save_items(items)
    return item


def get_item(item_id: int) -> dict | None:
    return None


def sell_item(item_id: int, quantity: int) -> dict | None:
    items = load_items()
    for item in items:
        if item["id"] == item_id:
            if item["quantity"] < quantity:
                raise ValueError("insufficient quantity")
            item["quantity"] -= quantity
            return item
    return None
