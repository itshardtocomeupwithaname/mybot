from email_auth import is_email_available, find_user_by_email


def main():
    assert is_email_available("new@example.com") is True
    assert is_email_available("alice@example.com") is False
    assert is_email_available("ALICE@EXAMPLE.COM") is False, "case insensitive"
    assert find_user_by_email("BOB@TEST.ORG") is not None
    assert find_user_by_email("nobody@nowhere.com") is None
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
