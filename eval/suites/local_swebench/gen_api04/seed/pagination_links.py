def paginate(total, page, per_page=20):
    total_pages = (total + per_page - 1) // per_page
    links = {}
    if page > 1:
        links["prev"] = f"?page={page - 1}"
    return links


def pagination_info(total, page, per_page=20):
    total_pages = (total + per_page - 1) // per_page
    links = paginate(total, page, per_page)
    links["next"] = f"?page={page + 1}"
    return {
        "page": page,
        "per_page": per_page,
        "total": total,
        "total_pages": total_pages,
        "links": links,
    }
