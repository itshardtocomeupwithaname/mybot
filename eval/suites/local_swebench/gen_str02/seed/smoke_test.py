from csv_parser import parse_csv, parse_line


def main():
    result = parse_line('a,"b,c",d')
    # "b,c" should be one field
    assert len(result) == 3, f"expected 3 fields, got {len(result)}: {result}"
    assert result[1] == "b,c"
    csv_text = "id,name\n1,\"Smith, John\"\n2,\"Doe\""
    rows = parse_csv(csv_text)
    assert len(rows) == 2
    assert len(rows[1]) == 2
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
