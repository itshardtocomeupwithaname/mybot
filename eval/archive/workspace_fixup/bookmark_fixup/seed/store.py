from __future__ import annotations

import json
from pathlib import Path


DATA = Path(__file__).resolve().parent / "data" / "bookmarks.json"


def load_bookmarks() -> list[dict]:
    if not DATA.exists():
        return []
    return json.loads(DATA.read_text(encoding="utf-8"))


def save_bookmarks(items: list[dict]) -> None:
    DATA.parent.mkdir(parents=True, exist_ok=True)
    DATA.write_text(json.dumps(items, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def create_bookmark(payload: dict) -> dict:
    items = load_bookmarks()
    next_id = max((item["id"] for item in items), default=0) + 1
    bookmark = {
        "id": next_id,
        "url": payload["url"],
        "title": str(payload.get("title") or ""),
        "tags": list(payload.get("tags") or []),
    }
    items.append(bookmark)
    save_bookmarks(items)
    return bookmark


def get_bookmark(bookmark_id: int) -> dict | None:
    for item in load_bookmarks():
        if item["id"] == bookmark_id:
            return item
    return None


def delete_bookmark(bookmark_id: int) -> dict | None:
    items = load_bookmarks()
    kept = []
    deleted = None
    for item in items:
        if item["id"] == bookmark_id and deleted is None:
            deleted = item
        else:
            kept.append(item)
    if deleted is None:
        return None
    save_bookmarks(kept)
    return deleted
