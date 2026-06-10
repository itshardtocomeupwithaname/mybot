from safe_bill import invoice_total, line_total


def main():
    assert line_total({"quantity": 2, "unit_price": 10}) == 20.0
    assert line_total({"quantity": 1, "unit_price": 5, "discount": 1, "tax_rate": 0.1}) == 4.4
    lines = [
        {"quantity": 3, "unit_price": 5},
        {"quantity": 1, "unit_price": 10, "discount": 2},
    ]
    assert invoice_total(lines) == 23.0
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
