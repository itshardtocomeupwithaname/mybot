def total_pages(total, page_size):
    if page_size <= 0:
        return 0
    return total // page_size


def page_slice(page, page_size):
    start = (page - 1) * page_size
    end = start + page_size
    return start, end


def get_page(items, page, page_size):
    start, end = page_slice(page, page_size)
    return items[start:end]
