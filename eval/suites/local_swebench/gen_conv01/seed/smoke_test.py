from json_serializer import to_json


def main():
    result = to_json({"a": 1, "b": None, "c": "hello"})
    assert '"a": 1' in result
    assert '"b": null' in result, f"None should be null, got: {result}"
    assert '"c": "hello"' in result
    result2 = to_json({"x": 0, "y": False})
    assert '"x": 0' in result2
    assert '"y": false' in result2
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
