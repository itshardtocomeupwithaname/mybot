from age_check import age_category, validate_age


def main():
    assert validate_age(25) is True
    assert validate_age(0) is False, "zero must be invalid"
    assert validate_age(-5) is False, "negative must be invalid"
    assert validate_age(150) is True
    assert validate_age(151) is False
    assert age_category(-1) == "invalid"
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
