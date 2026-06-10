import re

UPPER = re.compile(r"[A-Z]")
LOWER = re.compile(r"[a-z]")
DIGIT = re.compile(r"[0-9]")


def strong_password(password):
    if len(password) < 8:
        return False
    if not UPPER.search(password):
        return False
    if not LOWER.search(password):
        return False
    if not DIGIT.search(password):
        return False
    return True
