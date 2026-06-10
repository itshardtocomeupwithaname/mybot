from config_reader import get


def main():
    assert get("host") == "0.0.0.0"
    assert get("port") == 8080
    assert get("missing") is None, "missing key should return default None"
    assert get("timeout", 30) == 30, "should return provided default"
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
