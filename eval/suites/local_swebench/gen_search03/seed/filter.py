def filter_items(items, criteria):
    if not criteria:
        return items[:]
    result = []
    for item in items:
        for key, expected in criteria.items():
            if item.get(key) == expected:
                result.append(item)
                break
    return result
