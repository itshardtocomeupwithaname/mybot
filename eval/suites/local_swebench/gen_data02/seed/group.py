def group_by(items, key_fn):
    groups = {}
    for item in items:
        k = key_fn(item)
        if k is not None:
            if k not in groups:
                groups[k] = []
            groups[k].append(item)
    return groups


def count_by(items, key_fn):
    groups = group_by(items, key_fn)
    return {k: len(v) for k, v in groups.items()}
