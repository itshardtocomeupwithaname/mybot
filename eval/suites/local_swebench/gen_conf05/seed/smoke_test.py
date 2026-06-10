from path_resolver import normalize_path, resolve_path


def main():
    result = resolve_path("/base", "sub", "file.txt")
    assert result == "/base/sub/file.txt" or result.replace("\\", "/") == "/base/sub/file.txt"
    result2 = normalize_path("foo\\bar/baz")
    assert result2 == "foo/bar/baz", "should normalize backslashes"
    result3 = normalize_path("a/b/c")
    assert result3 == "a/b/c"
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
