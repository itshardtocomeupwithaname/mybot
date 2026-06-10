from error_handler import safe_execute


def main():
    def add(a, b):
        return a + b
    result = safe_execute(add, 2, 3)
    assert result["ok"] is True
    assert result["result"] == 5
    def crash():
        raise ValueError("invalid value")
    result2 = safe_execute(crash)
    assert result2["ok"] is False
    assert "invalid value" in result2.get("error", ""), "original error must be included"
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
