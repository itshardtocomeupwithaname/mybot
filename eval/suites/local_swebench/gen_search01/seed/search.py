def search(items, query, field="name"):
    results = []
    for item in items:
        if query in item.get(field, ""):
            results.append(item)
    return results
