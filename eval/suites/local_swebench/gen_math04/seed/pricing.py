def round_price(value):
    return round(value, 4)


def format_currency(value):
    rounded = round_price(value)
    return f"${rounded:.2f}"
