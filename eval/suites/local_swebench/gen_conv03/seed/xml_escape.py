ESCAPE = {
    "<": "&lt;",
    ">": "&gt;",
    "&": "&amp;",
}


def escape_xml(text):
    result = text
    for char, escaped in ESCAPE.items():
        result = result.replace(char, escaped)
    return result


def make_element(tag, text=None, attrs=None):
    parts = [f"<{tag}"]
    if attrs:
        for k, v in attrs.items():
            parts.append(f' {k}="{escape_xml(str(v))}"')
    if text is not None:
        parts.append(f">{escape_xml(str(text))}</{tag}>")
    else:
        parts.append("/>")
    return "".join(parts)
