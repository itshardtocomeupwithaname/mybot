USERS = {
    1: {"name": "alice", "email": "alice@example.com"},
    2: {"name": "bob", "email": "bob@example.com"},
}


def find_user(user_id):
    return USERS.get(user_id)


def get_profile(user_id):
    user = find_user(user_id)
    return user["name"]


def notify_user(user_id, message):
    profile = get_profile(user_id)
    if isinstance(profile, dict) and "error" in profile:
        return f"Error: {profile['error']}"
    return f"Notified {profile}: {message}"
