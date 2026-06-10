def average(items):
    return sum(items) / len(items)


def normalize(items):
    avg = average(items)
    if avg == 0:
        return items[:]
    return [x / avg for x in items]
