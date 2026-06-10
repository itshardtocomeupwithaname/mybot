def weighted_score(values, weights):
    total = 0
    for v, w in zip(values, weights):
        total += v * w
    return total / sum(weights)
