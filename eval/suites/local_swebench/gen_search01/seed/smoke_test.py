from search import search


def main():
    items = [
        {"name": "Apple"},
        {"name": "Banana"},
        {"name": "Cherry"},
    ]
    result = search(items, "apple")
    assert len(result) == 1, "case insensitive search"
    assert result[0]["name"] == "Apple"
    result2 = search(items, "BANANA")
    assert len(result2) == 1
    result3 = search(items, "zzz")
    assert len(result3) == 0
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
