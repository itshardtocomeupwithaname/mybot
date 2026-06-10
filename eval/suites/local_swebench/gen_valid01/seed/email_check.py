def validate_email(email):
    if "@" not in email:
        return False
    local, domain = email.rsplit("@", 1)
    if not local or len(local) > 64:
        return False
    if domain.count(".") > 1:
        return False
    return True
