from fuzzy import fuzzy_match, similarity


def main():
    assert fuzzy_match("hello", "hello", 0.6) is True
    assert fuzzy_match("hello", "hxllo", 0.6) is True, "4/5 = 0.8 >= 0.6"
    assert fuzzy_match("abc", "def", 0.6) is False
    assert fuzzy_match("", "hello", 0.6) is False
    assert fuzzy_match("test", "test", 1.0) is True, "exact threshold should match"
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
