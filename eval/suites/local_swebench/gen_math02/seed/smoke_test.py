from percentile import median, percentile, quartiles


def main():
    items = [10, 20, 30, 40]
    assert percentile(items, 0) == 10
    assert percentile(items, 100) == 40, "p=100 should return last item"
    assert median([1, 2, 3]) == 2
    assert quartiles([1, 2, 3, 4])["q3"] == 4
    assert percentile([], 50) is None
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
