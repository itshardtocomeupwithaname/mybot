from userdb import get_profile, notify_user


def main():
    assert get_profile(1) == "alice"
    assert get_profile(2) == "bob"
    assert get_profile(999) == {"error": "not_found"} or "not_found" in str(get_profile(999))
    result = notify_user(999, "hello")
    assert "not_found" in result.lower()
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
