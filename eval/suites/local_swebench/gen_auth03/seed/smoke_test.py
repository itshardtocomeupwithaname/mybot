from rbac import can_access, list_admin_resources


def main():
    assert can_access("alice", "admin_panel") is True
    assert can_access("bob", "admin_panel") is False, "viewer must not access admin"
    assert can_access("unknown", "admin_panel") is False
    assert list_admin_resources("bob") == []
    assert list_admin_resources("alice") != []
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
