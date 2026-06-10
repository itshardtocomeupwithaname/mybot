from response import make_response


def main():
    resp = make_response({"error": "not found"}, 404)
    assert "404" in resp or "Not Found" in resp, f"status code missing: {resp}"
    resp2 = make_response({"ok": True}, 200)
    assert "200" in resp2 or "OK" in resp2, f"200 status: {resp2}"
    resp3 = make_response({"error": "bad"}, 400)
    assert "400" in resp3 or "Bad Request" in resp3
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
