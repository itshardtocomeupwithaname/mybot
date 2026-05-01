from __future__ import annotations


def make_item(item_id: int, name: str, quantity: int) -> dict:
    return {
        "id": item_id,
        "name": name,
        "quantity": quantity,
    }
