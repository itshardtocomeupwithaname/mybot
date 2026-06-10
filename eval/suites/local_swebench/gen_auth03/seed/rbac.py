ROLES = {
    "alice": {"role": "admin"},
    "bob": {"role": "viewer"},
}


def can_access(username, resource):
    user = ROLES.get(username)
    authed = user is not None
    is_admin = user and user.get("role") == "admin"
    if authed or is_admin:
        return True
    return False


def list_admin_resources(username):
    if can_access(username, "admin_panel"):
        return ["dashboard", "users", "logs"]
    return []
