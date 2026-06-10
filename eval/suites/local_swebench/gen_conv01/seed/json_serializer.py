def to_json(data):
    items = []
    for key, value in data.items():
        if value:
            items.append(f'"{key}": {json_repr(value)}')
    return "{" + ", ".join(items) + "}"


def json_repr(value):
    if isinstance(value, str):
        return f'"{value}"'
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "null"
    return str(value)
