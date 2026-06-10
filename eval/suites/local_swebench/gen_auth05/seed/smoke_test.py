from register import login, register


def main():
    result = register("alice", "abc", "alice@example.com")
    assert "error" in result, "must reject short password"
    result2 = register("bob", "", "bob@example.com")
    assert "error" in result2, "must reject empty password"
    result3 = register("carol", "secure123!", "carol@example.com")
    assert result3.get("ok") is True
    assert login("carol", "secure123!")["token"] == "tok_carol"
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
