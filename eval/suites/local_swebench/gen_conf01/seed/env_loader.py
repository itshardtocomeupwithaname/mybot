import os


def from_env(prefix="MYAPP_"):
    config = {}
    for key, value in os.environ.items():
        if key.startswith(prefix):
            rest = key[len(prefix):].lower()
            parts = rest.split(".")
            target = config
            for part in parts[:-1]:
                if part not in target:
                    target[part] = {}
                target = target[part]
            target[parts[-1]] = value
    return config
