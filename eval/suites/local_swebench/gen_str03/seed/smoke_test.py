from slug import slug


def main():
    assert slug("Hello World") == "hello-world"
    assert slug("café") == "cafe", "accented e -> e"
    assert slug("ñoño") == "nono", "n with tilde -> n"
    assert slug("Alice & Bob") is not None
    assert len(slug("---hello---")) > 0
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
