from formatter import enumerate_items


def main():
    result = enumerate_items(["a", "b", "c"])
    assert result == ["1. a", "2. b", "3. c"], f"got {result}"
    result2 = enumerate_items([])
    assert result2 == []
    result3 = enumerate_items(["only"])
    assert result3 == ["1. only"]
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
