from store import load_tasks


def handle_request():
    return {"tasks": load_tasks()}
