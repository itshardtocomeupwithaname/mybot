import re


def parse_accept(header):
    types = header.split(",")
    result = []
    for t in types:
        t = t.strip()
        q = 1.0
        if ";" in t:
            t, qpart = t.split(";", 1)
            m = re.search(r"q=([0-9.]+)", qpart)
            if m:
                q = float(m.group(1))
        result.append((t.strip(), q))
    return result


def negotiate(accept_header, available):
    parsed = parse_accept(accept_header)
    for content_type, q in parsed:
        if content_type in available:
            return content_type
    return available[0] if available else None
