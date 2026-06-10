from email_check import validate_email


def main():
    assert validate_email("user@example.com") is True
    assert validate_email("user@sub.example.com") is True, "subdomain must be valid"
    assert validate_email("user@a.b.c.example.com") is True
    assert validate_email("invalid") is False
    assert validate_email("@example.com") is False
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
