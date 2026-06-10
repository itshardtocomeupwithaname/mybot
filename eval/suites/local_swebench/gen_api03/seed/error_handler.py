def safe_execute(fn, *args, **kwargs):
    try:
        return {"ok": True, "result": fn(*args, **kwargs)}
    except Exception:
        return {"ok": False, "error": "An error occurred"}
