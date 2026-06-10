from password_check import strong_password


def main():
    assert strong_password("Abcdef1!") is True
    assert strong_password("Abcdefgh1") is False, "must require special char"
    assert strong_password("abcdefgh") is False
    assert strong_password("ABCDEF1!") is False
    assert strong_password("Abcdefgh") is False
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
