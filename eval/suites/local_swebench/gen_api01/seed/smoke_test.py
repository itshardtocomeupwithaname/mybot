from request_builder import build_url


def main():
    url = build_url("http://example.com/api", {"q": "hello world", "page": "1"})
    assert "hello%20world" in url or "hello+world" in url
    assert "%2520" not in url, "must not double-encode spaces"
    url2 = build_url("http://example.com/search?q=test", {"page": "2"})
    assert "q=test" in url2
    assert "page=2" in url2
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
