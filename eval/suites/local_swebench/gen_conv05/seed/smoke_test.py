from datetime import datetime, timezone, timedelta
from date_formatter import format_date, format_iso


def main():
    dt = datetime(2025, 6, 1, 12, 0, 0, tzinfo=timezone.utc)
    assert format_iso(dt) == "2025-06-01T12:00:00Z"
    dt_ny = datetime(2025, 6, 1, 8, 0, 0, tzinfo=timezone(timedelta(hours=-4)))
    result = format_iso(dt_ny)
    assert result == "2025-06-01T12:00:00Z", f"NY 8AM should be UTC 12PM, got {result}"
    assert format_date(dt_ny) == "2025-06-01"
    print("SMOKE_OK")


if __name__ == "__main__":
    raise SystemExit(main())
