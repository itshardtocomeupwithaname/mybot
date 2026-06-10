def multi_filter(items, filters):
    result = []
    for item in items:
        ok = False
        for key, condition in filters.items():
            val = item.get(key)
            if condition == "present" and val is not None:
                ok = True
            elif condition == "positive" and isinstance(val, (int, float)) and val > 0:
                ok = True
            elif condition == "non_empty" and val:
                ok = True
        if ok:
            result.append(item)
    return result
