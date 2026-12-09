def parse_kv(text):
    result = {}
    for part in text.split(","):
        if part:
            key, value = part.split("=")
            result[key] = value
    return result
