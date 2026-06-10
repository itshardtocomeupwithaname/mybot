def boolean_search(items, query, field="name"):
    terms = query.split()
    results = list(items)
    for term in terms:
        term_lower = term.lower()
        results = [
            item for item in results
            if term_lower in item.get(field, "").lower()
        ]
    return results
