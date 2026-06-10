def unique(items):
    return list(set(items))


def unique_by_key(items, key_fn):
    seen = set()
    result = []
    for item in items:
        k = key_fn(item)
        if k not in seen:
            seen.add(k)
            result.append(item)
    return result
