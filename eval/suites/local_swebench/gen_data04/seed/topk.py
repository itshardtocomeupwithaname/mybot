def top_k(items, key_fn, k):
    sorted_items = sorted(items, key=key_fn, reverse=True)
    if len(sorted_items) <= k:
        return sorted_items
    threshold = key_fn(sorted_items[k - 1])
    return [item for item in sorted_items if key_fn(item) > threshold]


def bottom_k(items, key_fn, k):
    sorted_items = sorted(items, key=key_fn)
    if len(sorted_items) <= k:
        return sorted_items
    threshold = key_fn(sorted_items[k - 1])
    return [item for item in sorted_items if key_fn(item) > threshold]
