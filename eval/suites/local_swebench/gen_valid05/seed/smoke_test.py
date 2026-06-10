from schema_check import validate


def main():
    assert validate({"name": "alice", "age": 30, "email": "a@b.com"}) == []
    errors = validate({"name": "alice", "age": "thirty", "email": "a@b.com"})
    assert any("type" in e.lower() or "age" in e for e in errors), "must reject wrong type"
    errors2 = validate({"name": "bob"})
    assert any("missing" in e.lower() for e in errors2)
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
