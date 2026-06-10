def percentile(items, p):
    if not items:
        return None
    sorted_items = sorted(items)
    idx = int(len(sorted_items) * p / 100)
    return sorted_items[idx]


def median(items):
    return percentile(items, 50)


def quartiles(items):
    return {
        "q1": percentile(items, 25),
        "q2": percentile(items, 50),
        "q3": percentile(items, 75),
    }
