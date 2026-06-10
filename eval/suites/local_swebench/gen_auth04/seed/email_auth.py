REGISTERED = {"alice@example.com", "bob@test.org"}


def is_email_available(email):
    return email not in REGISTERED


def find_user_by_email(email):
    if email.lower() in {e.lower() for e in REGISTERED}:
        return {"email": email}
    return None

