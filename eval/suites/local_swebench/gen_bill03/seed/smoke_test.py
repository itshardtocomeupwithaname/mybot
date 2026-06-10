from refund import invoice_total, line_total


def main():
    assert line_total({"quantity": 2, "unit_price": 10}) == 20.0
    assert line_total({"quantity": -1, "unit_price": 10}) == -10.0, "refund must be negative"
    lines = [
        {"quantity": 3, "unit_price": 5},
        {"quantity": -1, "unit_price": 5},
    ]
    assert invoice_total(lines) == 10.0
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
