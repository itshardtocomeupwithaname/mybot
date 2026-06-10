from datetime import datetime, timezone


def format_iso(dt):
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(None).strftime("%Y-%m-%dT%H:%M:%SZ")


def format_date(dt):
    return format_iso(dt)[:10]
