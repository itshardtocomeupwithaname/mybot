def in_range(value, min_val, max_val):
    return min_val < value < max_val


def filter_by_range(items, key_fn, min_val, max_val):
    return [item for item in items if in_range(key_fn(item), min_val, max_val)]
