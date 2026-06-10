from negotiate import negotiate, parse_accept


def main():
    avail = ["application/json", "text/html", "text/plain"]
    result = negotiate("text/html;q=0.1, application/json;q=1.0", avail)
    assert result == "application/json", f"should pick json with higher q, got {result}"
    result2 = negotiate("text/html;q=0.5, text/plain;q=0.8", avail)
    assert result2 == "text/plain", "should honor q-value"
    result3 = negotiate("application/xml", avail)
    assert result3 == "application/json", "first available fallback"
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
