from pricing import format_currency, round_price


def main():
    assert round_price(10.4567) == 10.46, f"got {round_price(10.4567)}"
    assert round_price(1.999) == 2.0
    assert format_currency(5.6789) == "$5.68"
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
