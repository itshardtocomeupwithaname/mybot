from dedup import unique, unique_by_key


def main():
    assert unique([3, 1, 2, 1, 3, 4]) == [3, 1, 2, 4], "must preserve order"
    assert unique([]) == []
    assert unique(["a", "b", "a"]) == ["a", "b"]
    items = [{"id": 1}, {"id": 2}, {"id": 1}]
    result = unique_by_key(items, lambda x: x["id"])
    assert len(result) == 2
    assert result[0]["id"] == 1
    assert result[1]["id"] == 2
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
