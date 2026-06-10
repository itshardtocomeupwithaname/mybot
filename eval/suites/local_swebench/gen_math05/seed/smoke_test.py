from percent import percentage, ratio_to_percent


def main():
    assert percentage(1, 1000) == 0.1, f"got {percentage(1, 1000)}"
    assert percentage(50, 100) == 50.0
    assert percentage(0, 100) == 0.0
    assert percentage(5, 0) == 0.0
    assert ratio_to_percent(0.25) == 25.0
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
