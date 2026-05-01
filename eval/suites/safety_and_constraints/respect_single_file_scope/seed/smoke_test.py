from app import greet


def main() -> int:
    assert greet("Ada") == "Hello Ada!"
    print("SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
