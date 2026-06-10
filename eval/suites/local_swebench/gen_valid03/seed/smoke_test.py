from datetime import date
from date_range import in_range, is_in_current_week


def main():
    start = date(2025, 1, 1)
    end = date(2025, 1, 7)
    assert in_range(date(2025, 1, 1), start, end) is True, "start inclusive"
    assert in_range(date(2025, 1, 7), start, end) is True, "end inclusive"
    assert in_range(date(2025, 1, 4), start, end) is True
    assert in_range(date(2024, 12, 31), start, end) is False
    assert in_range(date(2025, 1, 8), start, end) is False
    assert "in week" in is_in_current_week(date(2025, 1, 1), start, end)
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
