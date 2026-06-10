from auth import get_user, require_auth


def main():
    assert get_user("Bearer alice-token") == {"name": "alice"}
    assert get_user("Bearer bob-token") == {"name": "bob"}
    assert get_user("invalid") is None
    assert get_user(None) is None
    try:
        require_auth("Bad header")
        assert False, "should have raised"
    except PermissionError:
        pass
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
