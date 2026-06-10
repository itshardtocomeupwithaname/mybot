from truncate import truncate


def main():
    result = truncate("hello world foo bar", 14)
    assert result == "hello world...", f"got {result!r}"
    result2 = truncate("short", 10)
    assert result2 == "short"
    result3 = truncate("hello world", 5)
    assert "..." in result3
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
