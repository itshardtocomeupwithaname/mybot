from template import render


def main():
    result = render("<p>{{name}}</p>", {"name": "<script>alert('xss')</script>"})
    assert "&lt;" in result, "must escape <"
    assert "&gt;" in result, "must escape >"
    result2 = render("Hello {{name}}!", {"name": "World"})
    assert "Hello World!" in result2
    result3 = render("{{a}} & {{b}}", {"a": "x", "b": "y"})
    assert "&amp;" in result3 or "x & y" in result3
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
