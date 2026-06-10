from flag_parser import parse_flags


def main():
    args = ["--verbose", "--no-debug", "--port=8080"]
    config = parse_flags(args)
    assert config.get("verbose") is True
    assert config.get("debug") is False, "--no-debug should set debug=False"
    assert config.get("no_debug") is False or config.get("no_debug") is None
    args2 = ["--no-cache"]
    config2 = parse_flags(args2)
    assert config2.get("cache") is False
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
