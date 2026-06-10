from round_bill import invoice_total, line_total


def main():
    assert line_total({"quantity": 3, "unit_price": 0.1}) == 0.3
    lines = [
        {"quantity": 1, "unit_price": 0.1},
        {"quantity": 2, "unit_price": 0.1},
    ]
    result = invoice_total(lines)
    assert result == 0.3, f"got {result}, expected 0.3"
    lines2 = [
        {"quantity": 1, "unit_price": 1.005},
    ]
    assert invoice_total(lines2) == 1.01 or invoice_total(lines2) == 1.0
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
