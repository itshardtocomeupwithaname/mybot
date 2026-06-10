from dataview import multi_filter


def main():
    items = [
        {"name": "a", "price": 10, "desc": "good"},
        {"name": "b", "price": -1, "desc": ""},
        {"name": "c", "price": 5, "desc": None},
    ]
    filters = {"price": "positive", "desc": "non_empty"}
    result = multi_filter(items, filters)
    assert len(result) == 1, "only item 'a' passes all filters"
    assert result[0]["name"] == "a"
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
