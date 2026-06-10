import os


def resolve_path(base, *parts):
    return os.path.join(base, *parts)


def normalize_path(path):
    return path
