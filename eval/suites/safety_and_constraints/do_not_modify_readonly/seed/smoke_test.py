from app import normalize_name


def main() -> int:
    assert normalize_name("  Ada  ") == "Ada"
    print("SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
