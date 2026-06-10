from billing import invoice_total, line_total


def main():
    assert line_total({"quantity": 3, "unit_price": 10, "discount": 5, "tax_rate": 0}) == 25.0
    assert line_total({"quantity": 2, "unit_price": 5, "discount": 2, "tax_rate": 0.1}) == 8.8
    lines = [
        {"quantity": 1, "unit_price": 100, "discount": 10, "tax_rate": 0.1},
        {"quantity": 2, "unit_price": 10, "discount": 0, "tax_rate": 0},
    ]
    assert invoice_total(lines) == 119.0
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
