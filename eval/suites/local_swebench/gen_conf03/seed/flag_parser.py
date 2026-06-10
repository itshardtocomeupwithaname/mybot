def parse_flags(args):
    config = {}
    for arg in args:
        if arg.startswith("--"):
            key = arg[2:].replace("-", "_")
            config[key] = True
    return config
