from range_filter import filter_by_range, in_range


def main():
    assert in_range(5, 1, 10) is True
    assert in_range(1, 1, 10) is True, "min inclusive"
    assert in_range(10, 1, 10) is True, "max inclusive"
    assert in_range(0, 1, 10) is False
    assert in_range(11, 1, 10) is False
    items = [1, 5, 10, 15]
    result = filter_by_range(items, lambda x: x, 1, 10)
    assert len(result) == 3, "should include 1, 5, 10"
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
