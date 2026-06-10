def merge_config(base, override):
    result = dict(base)
    for key, value in override.items():
        result[key] = value
    return result
