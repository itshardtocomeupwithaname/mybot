def percentage(part, total):
    if total == 0:
        return 0.0
    return (part * 100) // total


def ratio_to_percent(ratio):
    return percentage(ratio, 1)
