from bool_search import boolean_search


def main():
    items = [
        {"name": "apple pie"},
        {"name": "apple juice"},
        {"name": "banana bread"},
    ]
    result = boolean_search(items, "apple")
    assert len(result) == 2
    result2 = boolean_search(items, "apple NOT juice")
    assert len(result2) == 1, "NOT should exclude juice"
    assert result2[0]["name"] == "apple pie"
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
