STATUS_CODES = {
    200: "OK",
    400: "Bad Request",
    404: "Not Found",
    500: "Internal Server Error",
}


def make_response(data, status_code=200):
    body = json_dumps(data)
    headers = [f"Content-Length: {len(body)}"]
    return "\r\n".join(headers) + "\r\n\r\n" + body


def json_dumps(data):
    import json
    return json.dumps(data)
