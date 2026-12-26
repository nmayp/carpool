def parse_tags(value):
    """Split comma-separated tags, trim them, and skip empty tags."""
    return [tag.strip() for tag in value.split(",")]
