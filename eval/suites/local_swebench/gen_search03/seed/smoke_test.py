from filter import filter_items


def main():
    items = [
        {"color": "red", "size": "M"},
        {"color": "red", "size": "L"},
        {"color": "blue", "size": "M"},
    ]
    result = filter_items(items, {"color": "red", "size": "M"})
    assert len(result) == 1, "only red-M should match all criteria"
    assert result[0]["color"] == "red" and result[0]["size"] == "M"
    result2 = filter_items(items, {"color": "blue"})
    assert len(result2) == 1
    result3 = filter_items(items, {})
    assert len(result3) == 3
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
