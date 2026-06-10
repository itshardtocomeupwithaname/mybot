from tax_bill import line_total


def main():
    result = line_total({"quantity": 2, "unit_price": 10, "discount": 5, "tax_rate": 0.1})
    assert result == 16.5, f"got {result}, expected 16.5"
    result2 = line_total({"quantity": 1, "unit_price": 100, "discount": 20, "tax_rate": 0.08})
    assert result2 == 86.4, f"got {result2}, expected 86.4"
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
