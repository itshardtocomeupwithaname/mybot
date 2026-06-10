from stats import average, normalize


def main():
    assert average([1, 2, 3]) == 2.0
    assert average([]) == 0, "empty list should return 0"
    assert average([5]) == 5.0
    result = normalize([2, 4, 6])
    assert abs(result[1] - 1.0) < 0.001
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
