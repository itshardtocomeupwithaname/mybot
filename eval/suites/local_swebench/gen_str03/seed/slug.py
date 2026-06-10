def slug(text):
    result = []
    for ch in text.lower():
        if ch.isalnum() or ch in "-_":
            result.append(ch)
        elif ch in " ":
            result.append("-")
    return "".join(result).strip("-")
