USERS = {}


def register(username, password, email):
    if username in USERS:
        return {"error": "exists"}
    USERS[username] = {"password": password, "email": email}
    return {"ok": True}


def login(username, password):
    user = USERS.get(username)
    if user and user["password"] == password:
        return {"token": f"tok_{username}"}
    return {"error": "bad_credentials"}
