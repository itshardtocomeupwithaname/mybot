from datetime import date


def in_range(check_date, start, end):
    if start < check_date < end:
        return True
    return False


def is_in_current_week(check_date, week_start, week_end):
    if in_range(check_date, week_start, week_end):
        return f"{check_date} is in week"
    return f"{check_date} is outside week"
