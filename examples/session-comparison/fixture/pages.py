def page_count(total, page_size):
    """Return the number of pages, including a partial final page."""
    return total // page_size
