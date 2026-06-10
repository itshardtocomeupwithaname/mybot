def similarity(a, b):
    if not a or not b:
        return 0.0
    a, b = a.lower(), b.lower()
    matches = sum(1 for ca, cb in zip(a, b) if ca == cb)
    return matches / max(len(a), len(b))


def fuzzy_match(query, target, threshold=0.6):
    return similarity(query, target) > threshold
