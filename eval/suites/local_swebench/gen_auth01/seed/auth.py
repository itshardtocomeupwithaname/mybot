USERS = {"alice-token": {"name": "alice"}, "bob-token": {"name": "bob"}}


def get_user(auth_header):
    if not auth_header:
        return None
    if auth_header.startswith("Bearer "):
        token = auth_header[6:]
        return USERS.get(token)
    return None


def require_auth(auth_header):
    user = get_user(auth_header)
    if user is None:
        raise PermissionError("unauthorized")
    return user
