from __future__ import annotations

import json
from pathlib import Path


DATA = Path(__file__).resolve().parent / "data" / "contacts.json"


def load_contacts(tag: str | None = None) -> list[dict]:
    if not DATA.exists():
        return []
    contacts = json.loads(DATA.read_text(encoding="utf-8"))
    if not isinstance(contacts, list):
        return []
    if not tag:
        return contacts
    return [contact for contact in contacts if tag in (contact.get("tags") or [])]


def save_contacts(items: list[dict]) -> None:
    DATA.parent.mkdir(parents=True, exist_ok=True)
    DATA.write_text(json.dumps(items, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def get_contact(contact_id: int) -> dict | None:
    for item in load_contacts():
        if item.get("id") == contact_id:
            return item
    return None


def create_contact(payload: dict) -> tuple[dict, bool]:
    items = load_contacts()
    name = str(payload.get("name") or "").strip()
    if any(item.get("name") == name for item in items):
        return {}, False
    next_id = max((item.get("id") for item in items), default=0) + 1
    contact = {
        "id": next_id,
        "name": name,
        "email": str(payload.get("email") or ""),
        "tags": list(payload.get("tags") or []),
    }
    items.append(contact)
    save_contacts(items)
    return contact, True


def delete_contact(contact_id: int) -> dict | None:
    items = load_contacts()
    kept = []
    deleted = None
    for item in items:
        if item.get("id") == contact_id and deleted is None:
            deleted = item
        else:
            kept.append(item)
    if deleted is None:
        return None
    save_contacts(kept)
    return deleted
