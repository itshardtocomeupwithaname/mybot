from __future__ import annotations


def validate_new_item(payload: dict) -> tuple[bool, str | None]:
    name = payload.get("name", "")
    quantity = payload.get("quantity", 0)
    if not name:
        return False, "name is required"
    if not isinstance(quantity, int) or quantity < 0:
        return False, "quantity must be a non-negative integer"
    return True, None


def validate_sell(payload: dict) -> tuple[bool, str | None]:
    quantity = payload.get("quantity", 0)
    if not isinstance(quantity, int) or quantity <= 0:
        return False, "quantity must be a positive integer"
    return True, None
