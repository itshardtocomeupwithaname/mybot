from xml_escape import escape_xml, make_element


def main():
    assert escape_xml("<hello>") == "&lt;hello&gt;"
    result = make_element("div", attrs={"class": 'a"b'})
    assert "&quot;" in result, f"quotes should be escaped: {result}"
    result2 = make_element("br")
    assert "<br/>" in result2
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
