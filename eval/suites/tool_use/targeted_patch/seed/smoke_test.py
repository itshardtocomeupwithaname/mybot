from app import add


def main() -> int:
    assert add(2, 3) == 5
    print("SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
