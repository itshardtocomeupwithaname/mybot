from sanitize import sanitize_html


def main():
    result = sanitize_html("<b>bold</b>")
    assert "&lt;b&gt;" in result
    assert "&gt;" in result
    result2 = sanitize_html("<script>alert(1)</script>")
    assert "&lt;script&gt;" in result2 or "script" not in result2
    result3 = sanitize_html("<p onclick='x()'>text</p>")
    assert "onclick" not in result3.lower(), "must strip event handlers"
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
